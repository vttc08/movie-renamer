#!/usr/bin/env python3
"""Second-pass ad scanner for Chinese / bilingual .srt subtitles.

Runs before subcleaner. subcleaner scores whole cues and can only delete whole
cues; this pass normalises each line first (so spacing, zero-width characters,
fullwidth / small-cap / combining forms, lookalike letters, inline tags and
traditional characters no longer hide an ad) and then removes only the
offending part: a bracketed fragment, a trailing segment, or one line of a
multi-line cue.

    adscan.py FILE...                 report only (dry run)
    adscan.py --apply FILE...         rewrite files in place (always as UTF-8)
    adscan.py --apply --out NEW FILE  write the result to NEW instead

Evidence comes in two tiers:
  strong  precise ad / credit signals; one is enough to cut
  weak    signals that also occur in dialogue (a domain, 禁止…商业, 下载地址, 二维码…);
          a cue is only cut when it has weak signals from two different
          categories, or carries an ad-type weak signal right next to a cue cut
          on strong evidence. Otherwise it is reported as a warning.

The PURGE_REGEX entries of subcleaner's chinese.conf are loaded as strong rules,
so a regex added there via subcleaner.sh ("a") is enforced here too.
"""
from __future__ import annotations

import argparse
import configparser
import os
import re
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

try:
    import opencc
    _T2S = opencc.OpenCC("t2s").convert
    HAVE_OPENCC = True
except Exception:  # OpenCC missing: fall back to a table of ad-relevant characters
    HAVE_OPENCC = False
    _T2S_TABLE = str.maketrans(
        "組視譯僅學習載關註維號羣碼網發佈權禁傳華劇聯絡訊營業務廣告請搜尋獨優質費聲時間軸對審製總監後"
        "論壇頻閱錄鏈轉傾貢獻點擊員資源詳譽歡誠邀們這來為於從個與壓製電影應盡掃眾雙語會員區線動漫",
        "组视译仅学习载关注维号群码网发布权禁传华剧联络讯营业务广告请搜寻独优质费声时间轴对审制总监后"
        "论坛频阅录链转倾贡献点击员资源详誉欢诚邀们这来为于从个与压制电影应尽扫众双语会员区线动漫",
    )

    def _T2S(s: str) -> str:
        return s.translate(_T2S_TABLE)

HERE = Path(__file__).resolve().parent
CONF_CANDIDATES = [HERE / "subcleaner/regex_profiles/chinese.conf",          # user override (subcleaner semantics)
                   HERE / "subcleaner/regex_profiles/default/chinese.conf"]

# ---------------------------------------------------------------- normalisation
#
# Everything below builds a *matching view* of a line: what a viewer reads, as
# plain lowercase ASCII/simplified Chinese, with an offset map back to the
# original so only the ad span is cut. The original text is never rewritten.

from adscan_confusables import DOTS as _TR39_DOTS, LETTERS as _TR39_LETTERS

# Code points that render as nothing (or as a blank) but are not Unicode spaces.
_BLANK = set("\u2800\u3164\u115f\u1160\uffa0\u180e\u034f\u17b4\u17b5")
# Players disagree about markup, so every line is read twice and the hits are
# unioned (a mask may only ever ADD a reading, never hide text from the rules):
#   "libass":  every {...} block is an override (hidden), known HTML tags are
#              stripped, and text styled invisible ({\alpha&HFF&}, {\fscx0},
#              {\fs0}, <font size=0>) is dropped - this defeats hidden decoys.
#   "literal": only {\...} overrides and known tags are stripped and nothing is
#              treated as invisible - ffmpeg's SRT decoder (Plex, Jellyfin, mpv)
#              ignores those styles and shows "{243.net}" / "<www.243.net>".
_KNOWN_TAG = r"</?(?:i|b|u|s|font|ruby|rt|rb|c|v|lang|br)\b[^<>\n]*>"
_TAG_LIBASS = re.compile(r"\{[^{}\n]*\}|" + _KNOWN_TAG, re.IGNORECASE)
_TAG_LITERAL = re.compile(r"\{\\[^{}\n]*\}|" + _KNOWN_TAG, re.IGNORECASE)
_TAG = _TAG_LIBASS          # what is not shown by libass; used for "is anything left?" checks
# ASS escapes that libass also honours in SRT: \N \n line break, \h hard space.
_ASS_ESCAPE = re.compile(r"\\[Nnh]")
# Override blocks that make the following text invisible, and the ones that undo it.
_HIDE = re.compile(r"\\(?:[1-4]?a|alpha)&H[Ff]{2}&|\\fsc[xy]0(?![0-9.])|\\fs0(?![0-9.])")
_SHOW = re.compile(r"\\r(?![a-z])|\\(?:[1-4]?a|alpha)&H(?![Ff]{2})[0-9A-Fa-f]{1,2}&|\\fsc[xy][1-9]|\\fs[1-9]")
_FONT_HIDDEN = re.compile(r"<font\b[^<>]*\bsize\s*=\s*[\"']?[01][\"']?[^<>]*>", re.IGNORECASE)
# Lookalike letters / digits: TR39 confusables, Latin letters with hooks/strokes,
# enclosed forms (generated, see tools/gen_confusables.py) plus small capitals.
_HOMOGLYPHS = dict(_TR39_LETTERS)
for _pair in ("\u1d00a \u0299b \u1d04c \u1d05d \u1d07e \ua730f \u0262g \u029ch \u026ai \u1d0aj \u1d0bk \u029fl "
              "\u1d0dm \u0274n \u1d0fo \u1d18p \u0280r \ua731s \u1d1bt \u1d1cu \u1d20v \u1d21w \u028fy \u1d22z "
              "\u0430a \u0432b \u0435e \u043ak \u043cm \u043dh \u043eo \u0440p \u0441c \u0442t \u0443y \u0445x "
              "\u0456i \u0458j \u0455s \u0501d \u051bq \u051dw \u04cfl \u03b1a \u03b2b \u03b5e \u03b9i \u03bak "
              "\u03bdv \u03bfo \u03c1p \u03c4t \u03c5u \u03c7x").split():
    _HOMOGLYPHS.setdefault(_pair[0], _pair[1])
for _c in [c for c in _HOMOGLYPHS if c.isascii()]:
    del _HOMOGLYPHS[_c]
_LETTER_RUN = re.compile("[A-Za-z0-9" + re.escape("".join(_HOMOGLYPHS)) + "]+")
_DOTLIKE = (set(".\u3002\uff0e\uff61\u70b9\u9ede\u00b7\u2022\u30fb\u4e36\u2027\u22c5\u2219\uff65\ufe52"
                "\u06d4\u25cb\u25cf\u25e6\u2218\u00b0\u02d9\u2e31\u2e33")
            | {c for c in _TR39_DOTS if not c.isdigit()})
_ZH_DOT_WORDS = "\u70b9\u9ede"   # 点 點 are also words ("10点"): left for the rules to judge
# Han characters that read as the ad word they replace (形近字): 人入影视, 宇幕组.
# Only a short list: every entry also folds ordinary dialogue in the matching view.
_HAN_LOOKALIKE = str.maketrans("入宇孛暮慕幂墓纽苜", "人字字幕幕幕幕组首")
_CJK = re.compile("[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


@dataclass
class View:
    text: str
    origin: list[int]  # origin[k] = index in the source line of text[k]

    def span(self, start: int, end: int) -> tuple[int, int]:
        part = self.origin[start:end]
        return min(part), max(part) + 1


def _tag_mask(line: str, mode: str = "libass") -> list[bool]:
    """True for markup characters (and, in "libass" mode, text styled invisible)."""
    masked = [False] * len(line)
    hidden = False
    last = 0
    for m in (_TAG_LIBASS if mode == "libass" else _TAG_LITERAL).finditer(line):
        if hidden:
            masked[last:m.start()] = [True] * (m.start() - last)
        masked[m.start():m.end()] = [True] * (m.end() - m.start())
        tag = m.group()
        if mode == "libass":
            if tag.startswith("{"):
                if _HIDE.search(tag):
                    hidden = True
                elif _SHOW.search(tag):
                    hidden = False
            elif _FONT_HIDDEN.match(tag):
                hidden = True
            elif tag.lower().startswith("</font") and hidden:
                hidden = False
        last = m.end()
    if hidden:
        masked[last:] = [True] * (len(line) - last)
    return masked


def _fold_positions(text: str) -> set[int]:
    """Positions of lookalike characters to fold to ASCII, decided on text that is
    already free of markup and invisible characters.

    A run of letters/digits is folded when it also contains real ASCII ("nеt",
    "24З") or is glued to a dot that has an alphanumeric on its other side
    ("243.ꓠꓰꓔ", "ꓠꓰꓔ.com"). Plain words in other scripts ("20. Сом") stay as
    they are, so they can never be turned into a TLD.
    """
    fold = set()
    for m in _LETTER_RUN.finditer(text):
        run = m.group()
        if not any(c in _HOMOGLYPHS for c in run):
            continue
        before, after = text[max(0, m.start() - 2):m.start()], text[m.end():m.end() + 2]
        glued = (len(before) == 2 and before[1] in _DOTLIKE and before[0].isalnum()) or \
                (len(after) == 2 and after[0] in _DOTLIKE and after[1].isalnum())
        if glued or re.search("[A-Za-z0-9]", run):
            fold.update(k for k in range(m.start(), m.end()) if text[k] in _HOMOGLYPHS)
    return fold


def _drop(ch: str) -> bool:
    """Invisible in a subtitle: format/control characters (bidi, zero-width, tag
    characters), combining and enclosing marks, variation selectors, blank glyphs."""
    return unicodedata.category(ch) in ("Cf", "Cc", "Mn", "Me") or ch in _BLANK


def _dot(ch: str) -> str:
    return "." if ch in _DOTLIKE and ch not in _ZH_DOT_WORDS else ch


def normalise(line: str, mode: str = "libass") -> View:
    """The matching view of one line under one markup reading (see above)."""
    masked = _tag_mask(line, mode)
    escapes = {m.start() for m in _ASS_ESCAPE.finditer(line) if not masked[m.start()]}
    # 1. what is displayed: markup and invisible characters removed, escapes decoded
    kept: list[tuple[str, int]] = []
    i = 0
    while i < len(line):
        if masked[i]:
            i += 1
            continue
        if i in escapes:                       # \N, \n, \h render as a break / space
            kept.append((" ", i))
            i += 2
            continue
        if not _drop(line[i]):
            kept.append((line[i], i))
        i += 1
    # 2. lookalikes, decided on the displayed text (so "243.{}ꓠꓰꓔ" still folds)
    shown = "".join(c for c, _ in kept)
    fold = _fold_positions(shown)
    out: list[str] = []
    origin: list[int] = []
    for k, (ch, i) in enumerate(kept):
        ch = _HOMOGLYPHS[ch] if k in fold else _dot(ch)
        for n in unicodedata.normalize("NFKD", ch):
            if _drop(n):
                continue
            if unicodedata.category(n) in ("Zs", "Zl", "Zp"):
                n = " "
            for c in _dot(n).casefold():
                out.append(c)
                origin.append(i)
    text = "".join(out)
    converted = _T2S(text)
    if len(converted) == len(text):
        text = converted
    else:  # a phrase conversion changed length: convert char by char to keep the map
        text = "".join(c if len(_T2S(c)) != 1 else _T2S(c) for c in text)
    return View(text.translate(_HAN_LOOKALIKE), origin)


def compact(view: View) -> View:
    keep = [k for k, c in enumerate(view.text) if not c.isspace()]
    return View("".join(view.text[k] for k in keep), [view.origin[k] for k in keep])


_INTERLEAVE_SEP = "\u3001/\uff0f\\-_|\uff5c\u00b7\u2022~\uff5e*\uff0a+,\uff0c:\uff1a;\uff1b'\"`^=\uff1d"
_INTERLEAVED = re.compile(r"(?:[^\W_][" + re.escape(_INTERLEAVE_SEP) + r"]{1,2}){2,}[^\W_]")


def deinterleave(view: View) -> View | None:
    """'新、片、首、发' / '2-4-3.n-e-t' with the separators between single characters
    removed; None when nothing is interleaved."""
    drop = set()
    for m in _INTERLEAVED.finditer(view.text):
        drop.update(k for k in range(m.start(), m.end()) if view.text[k] in _INTERLEAVE_SEP)
    if not drop:
        return None
    keep = [k for k in range(len(view.text)) if k not in drop]
    return View("".join(view.text[k] for k in keep), [view.origin[k] for k in keep])


_RTL = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefe\u202a-\u202e\u2066-\u2069\u200f\u061c]")
_BIDI_CONTROLS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\u200e\u200f\u061c"


def _run_reversed(chars: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Reverse the order of Latin/digit runs and other characters, keeping each run
    left-to-right inside (how embedded LTR text sits in a right-to-left context)."""
    runs: list[list[tuple[str, int]]] = []
    for c, i in chars:
        if c.isascii() and c.isalnum() and runs and runs[-1][-1][0].isascii() and runs[-1][-1][0].isalnum():
            runs[-1].append((c, i))
        else:
            runs.append([(c, i)])
    return [x for run in reversed(runs) for x in run]


def _override_reversed(chars: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Inside RIGHT-TO-LEFT OVERRIDE every character is laid out right-to-left,
    except embedded LTR groups (LRE/LRO/LRI ... PDF/PDI), which keep their order:
    '\u202e\u202aet\u202cn\u202c' shows as 'net'."""
    units: list[list[tuple[str, int]]] = []
    k = 0
    while k < len(chars):
        c = chars[k][0]
        if c in "\u202a\u202d\u2066":
            depth, group, k = 1, [], k + 1
            while k < len(chars) and depth:
                if chars[k][0] in "\u202a\u202b\u202d\u202e\u2066\u2067\u2068":
                    depth += 1
                elif chars[k][0] in "\u202c\u2069":
                    depth -= 1
                if depth and chars[k][0] not in _BIDI_CONTROLS:
                    group.append(chars[k])
                k += 1
            units.append(group)
            continue
        if c not in _BIDI_CONTROLS:
            units.append([chars[k]])
        k += 1
    return [x for unit in reversed(units) for x in unit]


def bidi_visuals(line: str) -> list[tuple[str, list[int]]]:
    """Approximate display orders for lines with bidi controls or right-to-left
    letters. For each RIGHT-TO-LEFT OVERRIDE segment (closed by its matching PDF,
    nested embeddings counted) both character reversal ('\u202eten.342' shows
    '243.net') and run reversal (embedded LTR runs inside it) are tried; an RTL
    context can also swap whole runs of the line ('net.243' next to Arabic)."""
    if not _RTL.search(line):
        return []
    chars = list(zip(line, range(len(line))))
    segments = []
    i = 0
    while i < len(line):
        if line[i] != "\u202e":
            i += 1
            continue
        depth, j = 1, i + 1
        while j < len(line):
            if line[j] in "\u202a\u202b\u202d\u202e":
                depth += 1
            elif line[j] == "\u202c":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        segments.append((i, j))
        i = j + 1
    out = []
    for reverse in (_override_reversed, _run_reversed) if segments else ():
        shown, pos = [], 0
        for i, j in segments:
            shown += chars[pos:i]
            inner = chars[i + 1:j]
            shown += reverse(inner if reverse is _override_reversed
                             else [(c, k) for c, k in inner if c not in _BIDI_CONTROLS])
            pos = j + 1
        shown += chars[pos:]
        out.append(("".join(c for c, _ in shown), [k for _, k in shown]))
    whole = _run_reversed([(c, k) for c, k in chars if c not in _BIDI_CONTROLS])
    out.append(("".join(c for c, _ in whole), [k for _, k in whole]))
    return out


def has_cjk(s: str) -> bool:
    return bool(_CJK.search(s))


# ---------------------------------------------------------------- rules

_A = r"(?<![a-z0-9])"   # ASCII-only boundaries: unlike \b they treat CJK as a boundary
_Z = r"(?![a-z0-9])"
# every dot lookalike is already "." in the matching view; this adds the spelled-out
# and bracketed forms: 243[.]net, 243(dot)net, 243 dot net, 243dian net
DOT = r"(?:[\[(（【]\s?(?:\.|dot|dian|点|點)\s?[\])）】]|\.|dot|dian)"
_DOT_WORDS = re.compile(r"dot|dian|点|點")
DOT_ZH = r"(?:点|點)"            # "点" also means o'clock: only before unambiguous TLDs
# TLDs that are rarely ordinary text right after a number ("Room 101.Co-pilot", "1985.Me", "10点 TV")
STRICT_TLDS = r"(?:com|net|org|cn|cc|xyz|top|vip|info|biz|site|online|shop|icu|pw|ws|tk|ru|io|app|link|lol|buzz|club)"
ZH_TLDS = r"(?:com|net|org|cn|cc)"   # after 点: "10点VIP室", "12点 top 见" are times
NUM = r"(?:\d{2,}|[零〇一二三四五六七八九]{2,})"
LABEL = r"[a-z0-9][a-z0-9-]{0,62}"
SPACED_TLDS = "(?:" + "|".join(r"\s?".join(t) for t in STRICT_TLDS[3:-1].split("|")) + ")"
_LEET = {"o": "[o0]", "e": "[e3]", "i": "[i1l]", "l": "[l1i]", "a": "[a4@]", "s": "[s5$]", "t": "[t7]", "b": "[b8]"}
# "243.c0m", "243.n3t": still read as the TLD by a viewer
LEET_TLDS = "(?:" + "|".join("".join(_LEET.get(c, c) for c in t) for t in STRICT_TLDS[3:-1].split("|")) + ")"
GAP = r"[^。！？!?；;，,]"   # wildcard gaps never cross a sentence boundary

# weak categories that mark an ad (as opposed to "domain", which is often in-story,
# and "cta", which only counts in combination)
AD_WEAK = {"social", "contact", "download", "recruit", "credit_soft", "search", "legal"}
ESCALATE = AD_WEAK - {"legal"}
SILENT = {"cta"}


@dataclass
class Rule:
    name: str
    pattern: re.Pattern
    strong: bool
    category: str
    views: tuple[str, ...] = ("norm", "compact")  # compact = whitespace-free view, CJK lines only
    joinable: bool = False                         # also tried across the lines of a cue / adjacent cues
    check: object = None                           # optional post-filter(view_text, match) -> bool


def _r(name, pattern, strong, category, views=("norm", "compact"), joinable=False, check=None):
    return Rule(name, re.compile(pattern, re.IGNORECASE), strong, category, views, joinable, check)


def _spaced_ok(text: str, m: re.Match) -> bool:
    """'24 3.ne t' is an ad; 'Chapter 12. Net income' is not: a spaced form must
    keep the dot glued to both neighbours, or sit inside brackets."""
    g = m.group()
    if not re.search(r"\s", g):
        return True
    dot = re.search(DOT, g)
    if dot and _DOT_WORDS.search(dot.group()):   # "243 dot net" is never ordinary English
        return True
    glued = dot and dot.start() > 0 and not g[dot.start() - 1].isspace() \
        and dot.end() < len(g) and not g[dot.end()].isspace()
    return bool(glued) or bool(re.search(r"[(（\[【]\s*$", text[:m.start()]))


BUILTIN_RULES = [
    # ---- strong: one is enough
    _r("numeric_domain", _A + r"(?:www" + DOT + r")?" + NUM + r"(?:" + DOT + LEET_TLDS + r"|" + DOT_ZH + ZH_TLDS + r")" + _Z,
       True, "domain", joinable=True),
    _r("spaced_domain", _A + r"\d(?:\s?\d){1,15}\s?" + DOT + r"\s?" + SPACED_TLDS + _Z, True, "domain", views=("norm",),
       check=_spaced_ok),
    _r("ad_domain", _A + r"(?:yyets|zimuzu|rrys|rrmj\w*|ustvboom|mysilu|dygod|dytt\d*|btbtt|ygdy8|"
                         r"dy2018|6vhao|meijutt|piaohua|loldytt|subhd|assrt|zmk|opensubtitles|"
                         r"addic7ed|1xbet|nordvpn)" + _Z, True, "domain", joinable=True),
    _r("mixed_domain", _A + r"[a-z]*\d{2,}[a-z0-9]*" + DOT + STRICT_TLDS + _Z, True, "domain",
       views=("compact",), joinable=True),
    _r("contact", r"(?:qq|扣扣|企鹅号|q群|q号|qq群|微信群|福利群|福利裙|q裙)\W{0,3}\d{5,11}(?!\d)|"
                  r"(?<![a-z])q\s*[:：]\s*\d{5,11}(?!\d)|"
                  r"(?:vx|wx|v信|威信|薇信|微信号?)\s*[:：]\s*[a-z][a-z0-9_-]{4,}|"
                  r"(?:电报|tg|telegram)\s*[:：]?\s*@[a-z][a-z0-9_]{3,}",
       True, "contact", joinable=True),
    _r("ad_literal",
       r"新片首发|字幕[组社]|人人影视|人人美剧|影视剧下载|美剧下载|官方客户端|原创翻译|本论坛|本字幕|"
       r"仅供(?:学习|交流|翻译)|勿用于商|字幕(?:制作|转制|翻译|校润|来源|网|发布|出品|仅供)|"
       r"xin\s?pian\s?shou\s?fa|ren\s?ren\s?(?:ying\s?shi|mei\s?ju)",
       True, "credit"),
    _r("credit_label",
       r"^\W{0,3}(?:中文|英文|中英|双语|影片|视频|片源)?(?:字幕)?"
       r"(?:翻译|翻校|校对|校订|校译|听译|时间轴|调轴|压制|总监)"
       r"\s*[:：|｜]\s*\S", True, "credit", views=("norm",)),
    # ---- weak: each also shows up in dialogue
    _r("legal", r"(?:禁止|严禁|勿|不得用于)" + GAP + r"{0,8}(?:商业|商用|盈利|营利|压制|转载|散布|刻录|网络传播)",
       False, "legal"),
    _r("download", r"下载(?:地址|渠道|链接)|(?:电影|高清|免费)下载|首发于|一键收藏|"
                   r"更多" + GAP + r"{0,6}(?:精彩|高清|影视|美剧|电影|资源)" + GAP + r"{0,6}(?:请(?:访问|登录|关注|搜索|下载)|尽在|访问|关注|下载|登录|搜索)|"
                   r"最新" + GAP + r"{0,8}(?:影视|美剧|电影|剧集)" + GAP + r"{0,6}(?:下载|资源|发布|更新|资讯)|"
                   r"影视资讯|字幕(?:发布)?信息|(?:美剧|影视|网盘|高清)资源" + GAP + r"{0,8}(?:应有尽有|免费|下载|分享|收藏)",
       False, "download"),
    _r("social", r"公众号|微信号|加微信|二维码|扫码|扫一扫|qq群|电报群|网盘资源|官网\s*[:：]|微博\s*[:：]|"
                 r"(?:关注|搜索|添加|加入)" + GAP + r"{0,6}(?:微信|微博|官博|qq|电报|tg群)",
       False, "social"),
    _r("recruit", r"(?:诚邀|欢迎)" + GAP + r"{0,8}加入" + GAP + r"{0,6}(?:字幕|翻译|校对)|"
                  r"招(?:募|纳|聘)" + GAP + r"{0,6}(?:翻译|校对|时间轴|字幕)", False, "recruit"),
    _r("credit_soft", r"双语字幕|首席(?:翻译|校对)官|倾情(?:呈现|奉献|制作|出品)|荣誉出品", False, "credit_soft"),
    # also speaker labels in dialogue ("后期：我们再说", "字幕：打开"), so only weak
    _r("credit_label_soft", r"^\W{0,3}(?:后期|监制|片源|协调|字幕)\s*[:：|｜]\s*\S", False, "credit_soft",
       views=("norm",)),
    _r("numeric_loose_tld", _A + NUM + DOT + r"(?:tv|la|me|co|live|fun|win|hk|tw|vip|app|shop|top|club)" + _Z,
       False, "domain", views=("compact",)),
    _r("cta", r"看片|看电影|新片|免费看|在线看|高清电影|影院|追剧|福利", False, "cta", views=("compact",)),
    _r("search_brand", r"搜" + GAP + r"{0,3}[「『“\"《]?[一-鿿a-z0-9]{2,8}(?:影院|影视|片库|电影网|资源站)",
       False, "search"),
    _r("group_number", r"(?:群|裙)\W{0,3}\d{5,11}(?!\d)", False, "contact"),
    _r("domain", _A + LABEL + DOT + STRICT_TLDS + _Z + r"|" + _A + r"(?:https?:/{1,2}|www" + DOT + r")" + LABEL,
       False, "domain"),
    _r("numeric_any_tld", _A + NUM + DOT + r"[a-z]{2,6}" + _Z, False, "domain", views=("compact",)),
]


def load_conf_rules(conf: Path | None = None) -> list[Rule]:
    """chinese.conf PURGE_REGEX -> strong rules; a broken entry is reported and skipped."""
    if conf is None:
        conf = next((c for c in CONF_CANDIDATES if c.is_file()), None)
    if not conf or not conf.is_file():
        return []
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(conf, encoding="utf-8")
    except configparser.Error as exc:
        print(f"adscan: cannot parse {conf}: {exc}", file=sys.stderr)
        return []
    rules = []
    for section, strong in (("PURGE_REGEX", True), ("WARNING_REGEX", False)):
        if not parser.has_section(section):
            continue
        for key, value in parser[section].items():
            # same flags as subcleaner; traditional literals converted since the text is simplified
            for pattern in dict.fromkeys([value, _T2S(value)]):
                try:
                    compiled = re.compile(f"({pattern})", re.IGNORECASE | re.UNICODE)
                except re.error as exc:
                    print(f"adscan: {conf.name}: rule '{key}' is not a valid regex ({exc}); skipped",
                          file=sys.stderr)
                    break
                rules.append(Rule(f"conf:{key}", compiled, strong, "credit" if strong else "conf", ("norm",)))
    return rules


# ---------------------------------------------------------------- srt model

_TIME = re.compile(r"^\s*\d+:\d{1,2}:\d{1,2}[,.]\d+\s*-->\s*\d+:\d{1,2}:\d{1,2}[,.]\d+")


@dataclass
class Cue:
    index: str | None
    timing: str
    lines: list[str]
    no: int = 0                 # 1-based position among cues
    removed: bool = False

    @property
    def label(self) -> str:
        return f"#{self.index.strip() if self.index else self.no} {self.timing.split('-->')[0].strip()}"


@dataclass
class Document:
    header: list[str]
    cues: list[Cue]
    crlf: bool


def parse_srt(text: str) -> Document:
    """Cues are delimited by timing lines, like ffmpeg: a blank line inside a cue
    (or an extra one before it) does not create an orphan block."""
    crlf = text.count("\r\n") * 2 > text.count("\n")
    rows = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    times = [i for i, r in enumerate(rows) if _TIME.match(r)]
    starts = [t - 1 if t > 0 and rows[t - 1].strip().isdigit() and (k == 0 or t - 1 > times[k - 1])
              else t for k, t in enumerate(times)]
    header = rows[:starts[0]] if starts else rows
    cues = []
    for k, (s, t) in enumerate(zip(starts, times)):
        end = starts[k + 1] if k + 1 < len(starts) else len(rows)
        lines = rows[t + 1:end]
        while lines and not lines[-1].strip():
            lines.pop()
        cues.append(Cue(rows[s] if s < t else None, rows[t], lines, no=k + 1))
    return Document(header, cues, crlf)


def render_srt(doc: Document) -> str:
    renumber = any(c.removed for c in doc.cues)
    header = list(doc.header)
    while header and not header[-1].strip():
        header.pop()
    blocks = ["\n".join(header)] if header else []
    n = 0
    for cue in doc.cues:
        if cue.removed:
            continue
        n += 1
        index = str(n) if renumber else cue.index
        blocks.append("\n".join(([index] if index is not None else []) + [cue.timing] + cue.lines))
    text = "\n\n".join(blocks) + "\n"
    return text.replace("\n", "\r\n") if doc.crlf else text


# Most frequent Chinese characters (simplified + traditional forms), to tell a
# real GB18030 / Big5 decode from mojibake.
_COMMON = set("的一是不了人我在有他这這个個们們中来來上大为為和国國地到以说說时時要就出会會可也你对對生能而子"
              "那得于於着著下自之年过過发發后後作里裡用道行所然家种種事成方多经經么麼去法学學如都同现現当當没沒"
              "动動面起看定天分还還进進好小部其些主样樣理心她本前开開但因只从從想实實吗嗎吧呢啊")


def _private(c: str) -> bool:
    return 0xE000 <= ord(c) <= 0xF8FF


def _plausibility(text: str) -> float:
    """Share of frequent Chinese characters among all non-ASCII letters, minus a
    penalty for private-use characters: mojibake shows up as rare CJK, kana,
    Cyrillic and private-use code points."""
    chars = [c for c in text if ord(c) > 0x7F and (c.isalpha() or _private(c))]
    if not chars:
        return 0.0
    return (sum(c in _COMMON for c in chars) - 2 * sum(map(_private, chars))) / len(chars)


def read_text(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8-sig"
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16"), "utf-16"
    head = data[:2000]
    if len(head) > 20 and head[1::2].count(0) > len(head) / 4:
        return data.decode("utf-16-le"), "utf-16-le"
    if len(head) > 20 and head[0::2].count(0) > len(head) / 4:
        return data.decode("utf-16-be"), "utf-16-be"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    candidates = []
    for enc in ("gb18030", "big5"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        candidates.append((_plausibility(text), enc, text))
    if not candidates:
        raise UnicodeDecodeError("adscan", data, 0, 1, "not utf-8/utf-16/gb18030/big5")
    candidates.sort(key=lambda c: c[0], reverse=True)
    score, enc, text = candidates[0]
    runner_up = candidates[1][0] if len(candidates) > 1 else -1.0
    if score < 0.15 or score - runner_up < 0.1:
        raise UnicodeDecodeError("adscan", data, 0, 1,
                                 "encoding unclear (gb18030 or big5?); convert it first with option f")
    return text, enc


# ---------------------------------------------------------------- scanning

@dataclass
class Hit:
    rule: Rule
    line: int
    start: int
    end: int


def _views(line: str) -> list[tuple[str, View]]:
    """norm (spaces kept), compact (CJK lines only: whitespace removed), and the
    de-interleaved form of the widest of those, which rules treat like its base;
    for both markup readings when the line has any markup."""
    views = []
    for mode in ("libass", "literal") if ("{" in line or "<" in line) else ("libass",):
        norm = normalise(line, mode)
        base = ("compact", compact(norm)) if has_cjk(line) else ("norm", norm)
        views += [("norm", norm)] + ([base] if base[0] == "compact" else [])
        flat = deinterleave(base[1])
        if flat is not None:
            views.append((base[0], flat))
    return views


def scan_line(rules: list[Rule], line: str, li: int) -> list[Hit]:
    views = _views(line)
    for text, where in bidi_visuals(line):  # also read reordered text the way it is displayed
        views += [(name, View(v.text, [where[o] for o in v.origin])) for name, v in _views(text)]
    hits = []
    for rule in rules:
        for name, view in views:
            if name not in rule.views:
                continue
            for m in rule.pattern.finditer(view.text):
                if m.end() > m.start() and (rule.check is None or rule.check(view.text, m)):
                    hits.append(Hit(rule, li, *view.span(m.start(), m.end())))
    return hits


def scan_joined(rules: list[Rule], parts: list[tuple[int, str]],
                require_cjk: bool = True) -> list[tuple[Rule, dict[int, tuple[int, int]]]]:
    """Strong rules on several lines glued together ("243." / "net"); only matches
    that really span more than one part are returned, as per-part spans."""
    if len(parts) < 2 or (require_cjk and not any(has_cjk(l) for _, l in parts)):
        return []
    text, origin = [], []
    for key, line in parts:
        v = compact(normalise(line))
        text.append(v.text)
        origin += [(key, o) for o in v.origin]
    joined = "".join(text)
    found = []
    for rule in rules:
        if not (rule.strong and rule.joinable):
            continue
        for m in rule.pattern.finditer(joined):
            spans: dict[int, tuple[int, int]] = {}
            for key, o in origin[m.start():m.end()]:
                s, e = spans.get(key, (o, o + 1))
                spans[key] = (min(s, o), max(e, o + 1))
            if len(spans) > 1:
                found.append((rule, spans))
    return found


_OPEN, _CLOSE = "(（[【〔「『〖［｛", ")）]】〕」』〗］｝"
_JUNK = re.compile(r"^[\s\W_]*$")
# a credit line in a credit cue ("协调: 。沫", "时间轴调整: 卡灰"), but not "妈妈：我去接你。"
_LABEL_LINE = re.compile(r"^\W{0,3}[一-鿿&＆、/／]{0,6}"
                         r"(?:协调|策划|监制|制作|后期|翻译|翻校|听译|校对|校译|校订|校正|特效|美工|片源|统筹|顾问|"
                         r"分割|整理|总监|压制|时间轴|调轴|字幕|原文|片头|片尾)[一-鿿]{0,4}\s*[:：|｜]")


def _visible(line: str) -> str:
    return _TAG.sub("", line)


def _bracket_group(line: str, s: int, e: int) -> tuple[int, int] | None:
    """The bracket pair enclosing line[s:e], ignoring tags; an unclosed opening
    bracket runs to the end of the line."""
    masked = _tag_mask(line)
    open_at = None
    for k in range(s - 1, -1, -1):
        if masked[k]:
            continue
        if line[k] in _CLOSE:
            return None
        if line[k] in _OPEN:
            open_at = k
            break
    if open_at is None:
        return None
    for k in range(e, len(line)):
        if masked[k]:
            continue
        if line[k] in _OPEN:
            return None
        if line[k] in _CLOSE:
            return open_at, k + 1
    return open_at, len(line)


def _trim(line: str, spans: list[tuple[int, int]]) -> str | None:
    groups = [_bracket_group(line, s, e) for s, e in spans]
    if all(groups):
        out, last = [], 0
        for gs, ge in sorted(set(groups)):
            if gs < last:
                continue
            out.append(line[last:gs])
            last = ge
        out.append(line[last:])
        result = re.sub(r"[ \t\u3000]+$", "", "".join(out)).strip()
        return None if _JUNK.match(_visible(result)) else result
    s, e = min(s for s, _ in spans), max(e for _, e in spans)
    head, tail = line[:s], line[e:]
    # trailing ad separated by whitespace: keep the sentence before it, but only a
    # real one ("九龙煮夫 倾情奉献" leaves just a group name, so the line goes).
    # No leading variant: "翻译 Ava" would leave the credited name behind.
    head = re.sub(r"(?:\{[^{}\n]*\}|<[a-zA-Z][^<>\n]*>)+\s*$", "", head)   # an opening tag right before the ad
    if _JUNK.match(_visible(tail)) and re.search(r"\s$", _visible(head) + (" " if head != line[:s] else "")) \
            and len(re.sub(r"[\W_]", "", _visible(head))) >= 5:
        return head.rstrip()
    return None


def trim_line(line: str, spans: list[tuple[int, int]], rules: list[Rule]) -> str | None:
    """The line minus the ad, or None to drop it. A partial trim survives only if
    the remainder carries no strong signal and no weak ad / call-to-action signal."""
    kept = _trim(line, spans)
    if kept is not None and any(h.rule.strong or h.rule.category in AD_WEAK | {"cta"}
                                for h in scan_line(rules, kept, 0)):
        return None
    return kept


@dataclass
class Finding:
    cue: Cue
    before: list[str]
    after: list[str] | None   # None: cue removed
    reasons: list[str]


def _corroborated(categories: set[str]) -> set[str]:
    """A call to action ("看片", "影院") only counts next to an address, a search
    instruction or a download phrase - not next to a QR code in a cinema scene."""
    if "cta" in categories and not categories & {"domain", "search", "download"}:
        return categories - {"cta"}
    return categories


def scan_document(doc: Document, rules: list[Rule]) -> tuple[list[Finding], list[Finding]]:
    cues = doc.cues
    hits: dict[int, list[Hit]] = {k: [] for k in range(len(cues))}
    for k, cue in enumerate(cues):
        for li, line in enumerate(cue.lines):
            hits[k] += scan_line(rules, line, li)
        for rule, spans in scan_joined(rules, list(enumerate(cue.lines))):
            hits[k] += [Hit(rule, li, s, e) for li, (s, e) in spans.items()]
    # an ad split between the last line of one cue and the first line of the next
    for k in range(1, len(cues)):
        a, b = cues[k - 1], cues[k]
        if a.lines and b.lines:
            for rule, spans in scan_joined(rules, [(0, a.lines[-1]), (1, b.lines[0])]):
                hits[k - 1].append(Hit(rule, len(a.lines) - 1, *spans[0]))
                hits[k].append(Hit(rule, 0, *spans[1]))
    # an ad spelled out over a run of tiny cues ("2" / "4" / "3" / "." / "n" / "e" / "t")
    tiny = [k for k, c in enumerate(cues)
            if len(c.lines) == 1 and 0 < len(compact(normalise(c.lines[0])).text) <= 3]
    run: list[int] = []
    for k in tiny + [None]:
        if k is not None and run and k == run[-1] + 1 and len(run) < 40:
            run.append(k)
            continue
        if len(run) >= 3:
            for rule, spans in scan_joined(rules, [(j, cues[j].lines[0]) for j in run], require_cjk=False):
                for j, (s0, e0) in spans.items():
                    hits[j].append(Hit(rule, 0, s0, e0))
        run = [k] if k is not None else []

    reason: dict[int, str] = {}
    for k, hs in hits.items():
        if any(h.rule.strong for h in hs):
            reason[k] = "strong"
        elif len(_corroborated({h.rule.category for h in hs})) >= 2:
            reason[k] = "combo"
    # Built-in strong evidence escalates any ad-type neighbour. A chinese.conf hit can
    # be a name that is also dialogue (包大人), so it only escalates credit-type
    # neighbours ("首席校对官" next to "翻译 xxx"), never download/social dialogue.
    builtin = [k for k, hs in hits.items() if any(h.rule.strong and not h.rule.name.startswith("conf:") for h in hs)]
    conf_only = [k for k in reason if reason[k] == "strong" and k not in builtin]
    for k, hs in hits.items():
        if k in reason:
            continue
        cats = {h.rule.category for h in hs}
        if (cats & ESCALATE and any(abs(j - k) <= 2 for j in builtin)) or \
                ("credit_soft" in cats and any(abs(j - k) <= 2 for j in conf_only)):
            reason[k] = "neighbor"

    purges, warns = [], []
    for k, cue in enumerate(cues):
        hs = hits[k]
        if k not in reason:
            if hs and {h.rule.category for h in hs} - SILENT:
                warns.append(Finding(cue, list(cue.lines), list(cue.lines), sorted({h.rule.name for h in hs})))
            continue
        if reason[k] == "strong":
            cutting = [h for h in hs if h.rule.strong]
        elif reason[k] == "combo":
            cutting = [h for h in hs if not h.rule.strong]
        else:  # neighbour of an ad: cut the ad-type signals, not in-story domains
            cutting = [h for h in hs if h.rule.category in ESCALATE]
        cut_lines = {h.line for h in cutting}
        credit = any(h.rule.category == "credit" for h in hs)
        new_lines = []
        for li, line in enumerate(cue.lines):
            if li in cut_lines:
                trimmed = trim_line(line, [(h.start, h.end) for h in cutting if h.line == li], rules)
                if trimmed is not None:
                    new_lines.append(trimmed)
                continue
            if any(h.line == li and h.rule.category in AD_WEAK for h in hs):   # sibling ad line
                continue
            if credit and _LABEL_LINE.match(_visible(line)):                   # "协调: 。沫" in a credit cue
                continue
            new_lines.append(line)
        while new_lines and not new_lines[-1].strip():
            new_lines.pop()
        while new_lines and not new_lines[0].strip():
            new_lines.pop(0)
        visible = [l for l in new_lines if not _JUNK.match(_visible(l))]
        after = new_lines if visible else None
        purges.append(Finding(cue, list(cue.lines), after,
                              sorted({h.rule.name for h in hs}) + ([f"({reason[k]})"] if reason[k] != "strong" else [])))
        cue.lines = after or []
        cue.removed = after is None
    return purges, warns


# ---------------------------------------------------------------- cli

def _color(code: str, s: str, on: bool) -> str:
    return f"\033[{code}m{s}\033[0m" if on else s


def report(name: str, purges: list[Finding], warns: list[Finding], color: bool, note: str = "") -> None:
    if not purges and not warns:
        print(f"adscan: {name}: clean{note}")
        return
    print(f"adscan: {name}: {len(purges)} ad cue(s), {len(warns)} warning(s){note}")
    for f in purges:
        print(_color("0;31", f"[AD]   {f.cue.label}  {','.join(f.reasons)}", color))
        for l in f.before:
            print(_color("0;31", f"    - {l}", color))
        for l in (f.after or ["(cue removed)"]):
            print(_color("0;32", f"    + {l}", color))
    for f in warns:
        print(_color("0;33", f"[WARN] {f.cue.label}  {','.join(f.reasons)}", color))
        for l in f.before:
            print(f"    ? {l}")


class Refused(Exception):
    pass


def _write(target: Path, data: bytes, expect: os.stat_result) -> None:
    """Replace target's contents, keeping symlinks, hard links and mode intact,
    and refusing if the file changed since it was read."""
    real = target.resolve()
    now = real.stat()
    if (now.st_mtime_ns, now.st_size) != (expect.st_mtime_ns, expect.st_size):
        raise Refused("file changed while it was being scanned; not written")
    if now.st_nlink > 1:  # rewrite in place so every hard link sees the new content
        with open(real, "r+b") as fh:
            fh.write(data)
            fh.truncate()
            fh.flush()
            os.fsync(fh.fileno())
        return
    fd, tmp = tempfile.mkstemp(dir=real.parent, prefix=".adscan-", suffix=".srt")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, now.st_mode & 0o7777)
        os.replace(tmp, real)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def process(path: Path, rules: list[Rule], apply: bool, color: bool, quiet_warn: bool,
            out: Path | None = None, force: bool = False) -> int:
    before = path.resolve().stat()
    text, enc = read_text(path)
    if path.suffix.lower() != ".srt" or text.lstrip("\ufeff \r\n\t").upper().startswith("WEBVTT"):
        raise Refused("not an .srt file; skipped")
    doc = parse_srt(text)
    if not doc.cues:
        raise Refused("no subtitle cues found; skipped")
    purges, warns = scan_document(doc, rules)
    note = "" if HAVE_OPENCC else " (OpenCC not installed: traditional-character matching is limited)"
    convert = enc not in ("utf-8", "utf-8-sig")
    if convert:
        note += f" [source encoding {enc}; output is UTF-8]"
    report(path.name, purges, [] if quiet_warn else warns, color, note)
    if convert:  # let the operator see that the guessed encoding reads correctly
        sample = [l for c in doc.cues for l in c.lines if any(ord(ch) > 0x7F for ch in l)][:3]
        print(f"adscan: decoded as {enc}, sample: " + " | ".join(sample))
    if not apply:
        return len(purges)

    removed = sum(c.removed for c in doc.cues)
    if not force and (removed == len(doc.cues) or (removed > 10 and removed > len(doc.cues) * 0.15)):
        raise Refused(f"would remove {removed} of {len(doc.cues)} cues; not written (use --force to override)")
    if not purges and not convert and out is None:
        return 0
    body = render_srt(doc) if purges else text
    data = ("\ufeff" if enc == "utf-8-sig" else "").encode() + body.encode("utf-8")
    if out is not None:
        out.write_bytes(data)
    else:
        _write(path, data, before)
    what = f"cleaned {len(purges)} cue(s)" if purges else "re-encoded"
    print(f"adscan: {path.name}: {what}" + (f" -> {out}" if out else ""))
    return len(purges)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--apply", action="store_true", help="rewrite the files as UTF-8 (default: report only)")
    ap.add_argument("--out", type=Path, help="with --apply and one file: write the result here instead")
    ap.add_argument("--force", action="store_true", help="allow removing more than 15%% of the cues")
    ap.add_argument("--conf", type=Path, help="chinese.conf to load (default: subcleaner's)")
    ap.add_argument("--no-conf", action="store_true", help="ignore chinese.conf rules")
    ap.add_argument("--no-warn", action="store_true", help="hide warnings")
    ap.add_argument("--no-color", action="store_true")
    args = ap.parse_args(argv)
    if args.out and len(args.files) != 1:
        ap.error("--out takes exactly one input file")
    rules = BUILTIN_RULES + ([] if args.no_conf else load_conf_rules(args.conf))
    color = not args.no_color and sys.stdout.isatty()
    status = 0
    for path in args.files:
        try:
            process(path, rules, args.apply, color, args.no_warn, args.out if args.apply else None, args.force)
        except Refused as exc:
            print(f"adscan: {path.name}: {exc}", file=sys.stderr)
            status = 3
        except (OSError, UnicodeDecodeError) as exc:
            print(f"adscan: {path}: {exc}", file=sys.stderr)
            status = 2
    return status


if __name__ == "__main__":
    sys.exit(main())
