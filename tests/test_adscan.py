"""Tests for adscan.py and subcleaner's chinese.conf.

Run with:  python3 tests/test_adscan.py   (or pytest tests/test_adscan.py)
Fixtures are real ads that leaked through subcleaner in the library, bypasses
and false positives found by two adversarial reviews, and file-safety cases.
"""
import configparser
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import adscan  # noqa: E402

RULES = adscan.BUILTIN_RULES + adscan.load_conf_rules()
T = "00:01:00,000 --> 00:01:02,000"


def run(*cues):
    """Scan cues (each a tuple of lines). Returns (lines after per cue or None, purged nos, warned nos)."""
    doc = adscan.Document([], [adscan.Cue(str(k + 1), T, list(c), no=k + 1) for k, c in enumerate(cues)], False)
    purges, warns = adscan.scan_document(doc, RULES)
    return ([None if c.removed else c.lines for c in doc.cues],
            {f.cue.no for f in purges}, {f.cue.no for f in warns})


def one(*lines):
    after, purged, warned = run(lines)
    return after[0], bool(purged), bool(warned)


# ---------------------------------------------------------------- real leaks

def test_reprisal_piggybacked_on_dialogue():
    after, purged, _ = one("有时候事情过去 会想起来的(新 片首发24 3.ne t)",
                           "You know, sometimes memories have a way of coming back.")
    assert purged and after == ["有时候事情过去 会想起来的", "You know, sometimes memories have a way of coming back."]


def test_reprisal_on_its_own_line_under_a_sign():
    after, _, _ = one("联邦调查局悬赏令", "提供信息者奖励5000 2017-6-26", "(新 片首发24 3.ne t)")
    assert after == ["联邦调查局悬赏令", "提供信息者奖励5000 2017-6-26"]


def test_overboard_recruitment_line_after_bilingual_dialogue():
    after, _, _ = one("我认识这家伙 我怎么会认识这家伙的呢？", "I know that guy. How do I know that guy?",
                      "CHD字幕组 招纳翻译 诚邀您的加入 QQ群569620609")
    assert after == ["我认识这家伙 我怎么会认识这家伙的呢？", "I know that guy. How do I know that guy?"]


def test_whole_ad_cues_are_removed():
    for lines in [
        ("本字幕由人人影视字幕组翻译", "禁止用作任何商业盈利行为"),
        ("最新海外影视剧下载",),
        ("辛普森爱好者制作QQ479195242，希望有同好的朋友跟我一起来做这个字幕！",),
        ("马上关注微信人人美剧（rrmjapp）",),
        ("本論壇字幕僅翻譯交流學習之用", "禁止任何商業用途否則後果自負"),
        ("打开微信   扫描左侧二维码", "或搜索公众号:    ustvboom", "了解最新影视字幕发布信息"),
        ("打开微信   扫描左侧二维码", "或搜索公众号:    美剧炸了", "了解最新影视资讯字幕信息"),
        ("本字幕仅供学习，禁止私自压制散布",),
        ("一键收藏网盘资源", "美剧资源应有尽有"),
        ("字幕翻译:侯敏生",),
        ("{\\an8}字幕翻譯：劉晏汝",),
        ("<font color=#38B0DE>-=YTET-伊甸园字幕组=-", "翻译: 逸飞 花竹梗", "校对: 猪猡龙龙</font>"),
        ("影片压制: 暮云春树   招募Q号: 76846146",),
        ("-=圣城家园SCG字幕组 http:=-", "协调: 。沫", "翻译: Mocha大魔王", "校对: 浅陷夜蓝"),
    ]:
        after, purged, _ = one(*lines)
        assert purged and after is None, (lines, after)


def test_weak_ad_next_to_a_strong_ad_is_removed():
    after, purged, _ = run(("马上关注微信人人美剧（rrmjapp）",), ("扫码即刻关注",), ("你好",))
    assert after == [None, None, ["你好"]]


# ---------------------------------------------------------------- bypasses

def test_obfuscated_variants_are_caught():
    zw = "\u200b"
    for line in [
        "243.n" + zw + "et", "２４３．ｃｏｍ", "看片上243点com", "看片上243。net", "看片上243.nеt",
        "看片上243.n<i>e</i>t", "看片上 2 4 3 . n e t", "字 幕 组 出品", "字幕" + zw + "组", "人人影視",
        "ＹＹｅＴｓ", "yyets人人", "Q群：12345678", "加入我们 qq 123456789", "新片首发 243 .tv", "www.243.net",
        "今晚看电影 243[.]net", "24 3.ne t", "(24 3 . ne t)", "看片上(dy243.net)", "看片上 www.dy243.com",
        "看片上243丶net", "看片上243‧net", "看片上243 dot net", "看片上二四三点net",
        "看片上243.n\u0332e\u0332t\u0332", "看片上243.ɴᴇᴛ", "看片上(243.neТ)", "看片上(243.ΝΕΤ)",
        "福利裙 12345678", "VX：dy2430", "Q：123456789", "电报 @dy243",
        "今晚看片 bluewhale.com", "今晚看片就搜「蓝鲸影院」", "(高清电影 搜 二四三影院)",
    ]:
        after, purged, _ = one(line)
        assert purged and after is None, (line, after)


def _neg(base, word):
    return "".join(chr(base + ord(c) - 97) for c in word)


UNICODE_OBFUSCATION = {
    "armenian o": "243.c\u0585m", "lisu NET": "243.\ua4e0\ua4f0\ua4d4", "math bold": "243.\U0001d427\U0001d41e\U0001d42d",
    "circled": "243.\u24dd\u24d4\u24e3", "parenthesized": "243.\u24a9\u24a0\u24af",
    "negative squared": "243." + _neg(0x1F170, "net"), "negative circled": "243." + _neg(0x1F150, "net"),
    "regional indicators": "243." + _neg(0x1F1E6, "net"), "superscript": "243.\u207f\u1d49\u1d57",
    "cyrillic mix": "243.n\u0435\u0442", "precomposed accent": "243.n\u00e8t", "dotless i": "243.v\u0131p",
    "roman numeral": "243.\u217dom", "letterlike": "243.\u2115et", "arabic-indic digits": "\u0662\u0664\u0663.net",
    "devanagari digits": "\u0968\u096a\u0969.net", "cyrillic Ze as 3": "24\u0417.net",
    "circled digits": "\u2461\u2463\u2462.net", "keycap digits": "2\ufe0f\u20e34\ufe0f\u20e33\ufe0f\u20e3.net",
    "superscript digits": "\u00b2\u2074\u00b3.net", "one dot leader": "243\u2024net", "arabic full stop": "243\u06d4net",
    "circle dot": "243\u25cbnet", "black circle": "243\u25cfnet", "degree": "243\u00b0net", "dot above": "243\u02d9net",
    "pinyin dian": "243 dian net", "(dot)": "243(dot)net", "leet c0m": "243.c0m", "leet n3t": "243.n3t",
    "braille blank": "243.n\u2800et", "tag characters": "".join(c + "\U000e0061" for c in "243.net"),
    "variation selector": "243.n\U000e0100et", "hangul filler": "243.n\u3164et", "line separator": "243.\u2028net",
    "enclosing circle": "243.n\u20dde\u20ddt\u20dd", "RLO reversed": "\u202eten.342\u202c",
    "arabic context run swap": "\u0645 net.243", "ASS \\N": "243.\\Nnet", "ASS \\h": "243\\h.\\hnet",
    "alpha-hidden decoy": "243.n{\\alpha&HFF&}X{\\r}et", "fscx0 decoy": "243.n{\\fscx0}X{\\fscx100}et",
    "font size 0 decoy": '243.n<font size="0">X</font>et', "interleaved digits": "2-4-3.n-e-t",
}


def test_unicode_and_rendering_obfuscation_is_trimmed():
    for name, ad in UNICODE_OBFUSCATION.items():
        after, purged, _ = one("有时候事情过去 会想起来的(" + ad + ")")
        assert purged and after == ["有时候事情过去 会想起来的"], (name, after)


# Red-team round 2 (Opus): each payload was rendered with ffmpeg + libass and shows the
# ad. Several exploit the scanner's own assumptions: ffmpeg's SRT decoder ignores
# {\\alpha} / {\\fs0} / <font size=0>, shows unknown "<...>" literally, and an empty
# "{}" or zero-width char between the dot and a lookalike TLD broke folding.
RENDER_VERIFIED = {
    'alpha_hide_ad': '{\\alpha&HFF&}243.net',
    'alpha_hide_mid': '243.{\\alpha&HFF&}net',
    'fs0_hide': '243.{\\fs0}net',
    'fscx0_hide': '243.{\\fscx0}net',
    'font0_hide': '243.<font size="0">net</font>',
    'font0_whole': '<font size=0>\u65b0\u7247\u9996\u53d1243.net</font>',
    'lt_tag_www': '<www.243.net>',
    'lt_tag_dy': '<dy243.com>',
    'lt_tag_qq': '<QQ\u7fa4:123456789>',
    'brace_lit': '{243.net}',
    'zw_before_lisu': '243.\u200b\ua4e0\ua4f0\ua4d4',
    'tag_before_lisu': '243.<i>\ua4e0\ua4f0\ua4d4</i>',
    'empty_brace_lisu': '243.{}\ua4e0\ua4f0\ua4d4',
    'nested_rlo_lre': '243.\u202e\u202aet\u202cn\u202c',
    'nested_rlo_lri': '243.\u202e\u2066et\u2069n\u202c',
    'dot_A78F': '243\ua78fnet',
    'dot_318D': '243\u318dnet',
    'dot_16EB': '243\u16ebnet',
    'dot_FE12': '243\ufe12net',
    'dot_1427': '243\u1427net',
    'dot_2981': '243\u2981net',
    'dot_02D1': '243\u02d1net',
    'stroke_net': '243.\u0272\u0247\u0167',
    'stroke_com': '243.\u023c\xf8\u0271',
    'stroke_mix': '243.n\u0247\u0167',
    'stroke_mix2': '243.c\xf8m',
    'abkh_e': '243.n\u04bdt',
    'pe_n': '243.\u043f\u0435\u0442',
    'nlong': '243.\u019eet',
}


def test_render_verified_payloads_are_trimmed():
    for name, ad in RENDER_VERIFIED.items():
        after, purged, _ = one("有时候事情过去 会想起来的(" + ad + ")")
        assert purged and after == ["有时候事情过去 会想起来的"], (name, after)


def test_obfuscated_ad_phrases_are_caught():
    for line in ["新、片、首、发", "字/幕/组 出品", "人入影视出品", "宇幕组", "\u2f08\u2f08影视", "xinpianshoufa 243"]:
        after, purged, _ = one(line)
        assert purged and after is None, (line, after)


def test_ad_spelled_over_tiny_cues():
    after, _, _ = run(("看片",), ("2",), ("4",), ("3",), (".",), ("n",), ("e",), ("t",), ("你好啊朋友",))
    assert after[1:8] == [None] * 7 and after[8] == ["你好啊朋友"], after


def test_ad_split_across_lines_of_one_cue():
    after, purged, _ = one("今晚新片首发 243.", "net")
    assert purged and after is None


def test_ad_split_across_two_cues():
    after, purged, _ = run(("我们今晚去看那部 243.",), ("net",))
    assert after == [["我们今晚去看那部"], None]


def test_unknown_tld_is_at_least_warned():
    after, purged, warned = one("精彩不断 (243.wtf)")
    assert warned and not purged


# ---------------------------------------------------------------- false positives

DIALOGUE = [
    ("我才能翻译这个",), ("还需要校对一遍吗",), ("首发阵容了", "of the 1961 Chicago Blackhawks."),
    ("而他会成为  我们的首发四分卫",), ("3.999999999分", "3.999999999..."),
    ("他的社保号是多少？",), ("377318622",), ("身分证号码", "social security number 669547311?"),
    ("Mr. Smith, e.g. the U.S. Navy.",), ("Yeah. So what?",), ("It's 3.5 percent.",),
    ("是天空(sky)",), ("(相当于37.8摄氏度)",), ("仅供官方使用",), ("我很关注这件事",),
    ("NETFLIX 出品",), ("欢迎加入我们的大家庭", "with your very own red blazer."),
    ("来抱一下  老兄女婿  欢迎加入我们家", "Bring it in, Bro-Son. Welcome to the family."),
    ("好了 海滩救护队每年只招聘一个新人",), ("♪他们去了Na，la，la，la，na，na♪",),
    ("那是种子  不是这案子的",), ("现在带你去磁力共振扫描",), ("Margaery Tyrell.",),
    ("用微博告诉我你具体在干吗",), ("列车本站停车",), ("I'm telling you, Mike.Me and Marcus go way back.",),
    ("The lab is at 22.5 degrees.",), ("Room 1203.",), ("翻译官来了吗",),
    ("我不得不承认 这是第二次了",), ("我们需要更多资源 请求支援",),
    ("晚上10点 TV 上见",), ("特效：都是假的",),
    ("I was born in 1985.Me and my brother grew up here.",), ("Room 101.Co-pilot is ready.",),
    ("勿忘我", "那是商业机密"), ("这是法律禁止的。", "商业贿赂另算。"), ("Get me the .cc file.",),
    ("20. Сом（鲶鱼）",), ("20. με（和）",), ("Chapter 12. Net income fell.",), ("我们去电影院看片吧",),
    ("他带了一群人",), ("福利院的孩子们",),
    ("晚上10点VIP室见",), ("明天10点App更新",), ("今晚11点 shop 关门",), ("我们12点 top 见",),
    ("南极有企鹅 100000 只",),
]
# lines that may legitimately be warned about, but must never be changed
DIALOGUE_WARN_OK = [
    ("法律禁止商业捕鲸",), ("严禁散布谣言",), ("把下载地址发给我",), ("公司在招聘翻译",),
    ("扫一扫这个二维码就能获取优惠",), ("他带了一群 30000 人的军队",), ("官网：没有",),
    ("请把双语字幕打开。",), ("他说 1985.Me 和我",), ("房间号 101。TV 开着",),
    ("我在2018. Live 演唱会上见过他",), ("后期：我们再说",), ("字幕：打开",), ("协调：好的",), ("监制：明天到",), ("她在影院扫了二维码。",), ("你看了最新那部电影的发布会吗",), ("这首歌首发于1999年",), ("{\\3c&Hd90c15&}九龙煮夫 倾情奉献",),
    ("关注我们的微信和微博账号哦", "Be sure to follow us on Kinterest and Critter!"),
]


def test_dialogue_is_untouched_and_not_warned():
    for lines in DIALOGUE:
        after, purged, warned = one(*lines)
        assert not purged and after == list(lines), (lines, after)
        assert not warned, ("unexpected warning", lines)


def test_dialogue_with_ad_like_words_is_only_warned():
    for lines in DIALOGUE_WARN_OK:
        after, purged, _ = one(*lines)
        assert not purged and after == list(lines), (lines, after)


def test_ad_cue_keeps_its_in_story_lines():
    after, _, _ = one("登录我们的官网 (新片首发243.net)", "For details, call us tonight.")
    assert after == ["登录我们的官网", "For details, call us tonight."]


# Policy (2026-12): every address is cut, in-story ones included; only the line
# (or bracket / trailing segment) that holds it, never the rest of the cue.
IN_STORY_DOMAINS = [
    ("Preferably to the Gap, but I will", "also take Amazon.com or OfficeMax."),
    ("For the main event, log on to", "www.FreeOlive.com tonight at 6 p.m."),
    ("更多精彩今晚六点登陆www.Freeolive.com", "log on to www.Freeolive.Com tonight"),
    ("不 需要说明的是 登录我们的官网TheSimpsons.com",), ("Yeah, so, just pull up", "pizzabythedozen.Com."),
    ("我住在 101.co 房间",), ("DoctorKnockers@aol.com.",),
]


def test_in_story_domains_are_cut_but_only_their_line():
    for cue in IN_STORY_DOMAINS:
        after, purged, _ = one(*cue)
        assert purged and not _left_reads_as_ad(after), (cue, after)
        if len(cue) == 2 and "Preferably" in cue[0]:
            assert after == [cue[0]], after


def test_conf_name_hit_does_not_pull_in_neighbours():
    after, _, _ = run(("包大人 冤枉啊",), ("把下载地址发给我",))
    assert after[1] == ["把下载地址发给我"], after


def test_trailing_ad_after_inline_tag_keeps_dialogue():
    after, purged, _ = one("<i>台词在这里呢</i> <font color=red>243.net</font>")
    assert purged and after == ["<i>台词在这里呢</i>"], after


def test_credit_cleanup_keeps_dialogue_with_a_colon():
    after, purged, _ = one("妈妈：我去接你。", "(字幕组)")
    assert purged and after == ["妈妈：我去接你。"], after


def test_short_big5_file_is_not_misread_as_gb18030():
    body = "1\n00:00:01,000 --> 00:00:02,000\n皮可夢外掛花了我們600元\n"
    status, raw = _apply(body.encode("big5"))
    assert raw.decode("utf-8") == body or (status == 2 and raw == body.encode("big5")), raw


def test_trims_keep_the_dialogue():
    for line, kept in [("我还记得（<i>243.net</i>）", "我还记得"),
                       ("有时候事情过去 会想起来的〖新片首发243.net〗", "有时候事情过去 会想起来的"),
                       ("有时候事情过去 会想起来的(新片首发243.net", "有时候事情过去 会想起来的")]:
        after, purged, _ = one(line)
        assert purged and after == [kept], (line, after)


def test_credit_label_never_leaves_the_name_behind():
    for line in ["翻译 Ava", "时间轴     想念Gallifrey的Wholock", "原创翻译 @陶景淼(新浪微博) 欢迎交流",
                 "影片压制:梦幻  字幕制作:龙套  招募Q群:324446465"]:
        after, purged, _ = one(line)
        assert purged and after is None, (line, after)


# ---------------------------------------------------------------- parsing and file safety

def _apply(raw: bytes, name="x.zh.srt", args=()):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / name
        path.write_bytes(raw)
        status = adscan.main(["--apply", "--no-color", *args, str(path)])
        return status, path.read_bytes()


def test_apply_keeps_bom_and_crlf_and_renumbers():
    srt = ("1\r\n00:00:01,000 --> 00:00:02,000\r\n你好\r\nHello\r\n\r\n"
           "2\r\n00:00:03,000 --> 00:00:04,000\r\n本字幕由人人影视字幕组翻译\r\n\r\n"
           "3\r\n00:00:05,000 --> 00:00:06,000\r\n有时候 会想起来的(新 片首发24 3.ne t)\r\n\r\n"
           "4\r\n00:00:07,000 --> 00:00:08,000\r\n再见\r\n")
    _, raw = _apply(b"\xef\xbb\xbf" + srt.encode())
    assert raw.decode("utf-8-sig") == (
        "1\r\n00:00:01,000 --> 00:00:02,000\r\n你好\r\nHello\r\n\r\n"
        "2\r\n00:00:05,000 --> 00:00:06,000\r\n有时候 会想起来的\r\n\r\n"
        "3\r\n00:00:07,000 --> 00:00:08,000\r\n再见\r\n") and raw.startswith(b"\xef\xbb\xbf")


def test_blank_lines_inside_a_cue_are_scanned_and_never_orphaned():
    srt = ("1\n00:00:01,000 --> 00:00:02,000\n你好\n\n\n"
           "2\n00:00:03,000 --> 00:00:04,000\n本字幕由人人影视字幕组翻译\n\n禁止商业用途 QQ群 12345678\n\n"
           "3\n00:00:05,000 --> 00:00:06,000\n有时候事情过去\n\n新片首发 243.net\n\n"
           "4\n00:00:07,0000 --> 00:00:08,000\n再见\n")
    _, raw = _apply(srt.encode())
    assert raw.decode() == ("1\n00:00:01,000 --> 00:00:02,000\n你好\n\n"
                            "2\n00:00:05,000 --> 00:00:06,000\n有时候事情过去\n\n"
                            "3\n00:00:07,0000 --> 00:00:08,000\n再见\n")


def test_refuses_non_srt_and_mass_removal():
    status, raw = _apply(b"WEBVTT\n\nintro\n00:00:01.000 --> 00:00:02.000\n243.net\n", name="x.zh.srt")
    assert status == 3 and raw.startswith(b"WEBVTT")
    single = "1\n00:00:01,000 --> 00:00:02,000\n本字幕由人人影视字幕组翻译\n".encode()
    status, raw = _apply(single)
    assert status == 3 and raw == single


def test_legacy_encodings_are_detected_and_written_as_utf8():
    body = ("1\n00:00:01,000 --> 00:00:02,000\n你好 我们是朋友\n\n"
            "2\n00:00:03,000 --> 00:00:04,000\n這是我的家 你好 (243.net)\n\n"
            "3\n00:00:05,000 --> 00:00:06,000\n他说了什么\n")
    expect = body.replace(" (243.net)", "")
    for enc in ("big5", "gb18030"):
        source = body if enc == "gb18030" else body.replace("们", "們").replace("说", "說").replace("么", "麼")
        want = expect if enc == "gb18030" else expect.replace("们", "們").replace("说", "說").replace("么", "麼")
        _, raw = _apply(source.encode(enc))
        assert raw.decode("utf-8") == want, enc
    _, raw = _apply(body.encode("utf-16-le"))
    assert raw.decode("utf-8") == expect
    clean = "1\n00:00:01,000 --> 00:00:02,000\n你好 我们是朋友\n"
    _, raw = _apply(clean.encode("gb18030"))
    assert raw.decode("utf-8") == clean


def test_dry_run_and_clean_utf8_file_are_not_written():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "x.srt"
        body = "1\n00:00:01,000 --> 00:00:02,000\n你好\n\n2\n00:00:03,000 --> 00:00:04,000\n本字幕由人人影视字幕组翻译\n"
        path.write_text(body, encoding="gb18030")
        adscan.main(["--no-color", str(path)])
        assert path.read_text(encoding="gb18030") == body
        path.write_text("1\n00:00:01,000 --> 00:00:02,000\n你好\n", encoding="utf-8")
        mtime = path.stat().st_mtime_ns
        adscan.main(["--apply", "--no-color", str(path)])
        assert path.stat().st_mtime_ns == mtime


def test_symlinks_and_hard_links_are_preserved():
    body = ("1\n00:00:01,000 --> 00:00:02,000\n你好\n\n"
            "2\n00:00:03,000 --> 00:00:04,000\n有时候事情过去 会想起来的(243.net)\n")
    with tempfile.TemporaryDirectory() as d:
        real, link, hard = Path(d) / "real.srt", Path(d) / "link.srt", Path(d) / "hard.srt"
        real.write_text(body)
        link.symlink_to(real)
        adscan.main(["--apply", "--no-color", str(link)])
        assert link.is_symlink() and "243" not in real.read_text()
        real.write_text(body)
        os.link(real, hard)
        adscan.main(["--apply", "--no-color", str(hard)])
        assert os.path.samefile(real, hard) and "243" not in real.read_text()


def test_concurrent_edit_is_not_overwritten():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "x.srt"
        path.write_text("old")
        stale = path.stat()
        path.write_text("edited by someone else")
        try:
            adscan._write(path, b"new", stale)
            raise AssertionError("expected Refused")
        except adscan.Refused:
            pass
        assert path.read_text() == "edited by someone else"


def test_broken_conf_entry_is_skipped():
    with tempfile.TemporaryDirectory() as d:
        conf = Path(d) / "chinese.conf"
        conf.write_text("[META]\n[WARNING_REGEX]\n[PURGE_REGEX]\nbad: (unclosed\npct: 100%免费\nok: 测试广告\n",
                        encoding="utf-8")
        names = {r.name for r in adscan.load_conf_rules(conf)}
        assert names == {"conf:pct", "conf:ok"}


# ---------------------------------------------------------------- chinese.conf as subcleaner uses it

def _conf_hits(text):
    parser = configparser.ConfigParser()
    parser.read(ROOT / "subcleaner/regex_profiles/default/chinese.conf", encoding="utf-8")
    joined = " ".join(text.replace("-\n", "-").split())   # what subcleaner's regex punisher sees
    return [k for k, v in parser["PURGE_REGEX"].items()
            if re.search(f"({v})", joined, re.IGNORECASE | re.UNICODE)]


def test_chinese_conf_matches_terms_inside_chinese_text():
    for text in ["本字幕由人人影视字幕组翻译", "你好字幕组", "本字幕仅供学习，", "yyets人人", "nordvpn优惠码",
                 "QQ479195242", "字幕翻譯：劉晏汝", "翻译：黛拉", "时间轴 想念", "看片 243.cc", "看新片去電影.cc",
                 "Q：123456789", "(Q：123456789)"]:
        assert _conf_hits(text), text


def test_chinese_conf_leaves_dialogue_alone():
    for text in ["我才能翻译", "还需要校对一遍吗", "3.999999999分\n3.999999999...", "377318622",
                 "social security number 669547311?", "Margaery Tyrell.", "etc. cc me later", "宋氏家族的人",
                 "Get me the .cc file."]:
        assert not _conf_hits(text), text


# ---------------------------------------------------------------- English

EN_ADS = [
    "Downloaded from YTS.MX",
    "Support us and become VIP member to remove all ads from www.OpenSubtitles.org",
    "Advertise your product or brand here contact www.OpenSubtitles.org today",
    "Watch free movies at movies123.to",
    "Sync and corrections by n17t01 www.addic7ed.com",
    "Get 70% off NordVPN at nordvpn.com/deal",
    "Please rate this subtitle at www.osdb.link/abc12",
    "Official YIFY movies site: YTS.AG",
    "Join our Telegram @freemovieshd for new releases",
    "Visit bestfreestreams.net for more movies",
    "Stream every new movie free at hdfilmz.cc",
    "Subtitles by explosiveskull",
]
_CYR = str.maketrans("aceopxyiABCEHKMOPTXsj", "\u0430\u0441\u0435\u043e\u0440\u0445\u0443\u0456\u0410\u0412\u0421"
                     "\u0415\u041d\u041a\u041c\u041e\u0420\u0422\u0425\u0455\u0458")
_SMALL = dict(zip("abcdefghijklmnoprstuvwyz", "\u1d00\u0299\u1d04\u1d05\u1d07\ua730\u0262\u029c\u026a\u1d0a"
                  "\u1d0b\u029f\u1d0d\u0274\u1d0f\u1d18\u0280\ua731\u1d1b\u1d1c\u1d20\u1d21\u028f\u1d22"))


def _mathbold(s):
    return "".join(chr(0x1D400 + ord(c) - 65) if "A" <= c <= "Z" else chr(0x1D41A + ord(c) - 97) if "a" <= c <= "z"
                   else chr(0x1D7CE + ord(c) - 48) if "0" <= c <= "9" else c for c in s)


EN_TRANSFORMS = {
    "plain": lambda s: s,
    "cyrillic": lambda s: s.translate(_CYR),
    "zero-width": lambda s: re.sub(r"(?<=\w)(?=\w)", "\u200b", s),
    "fullwidth": lambda s: "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in s),
    "math-bold": _mathbold,
    "letter-spaced": lambda s: " ".join(s),
    "spoken-dot": lambda s: s.replace(".", " dot "),
    "bracket-dot": lambda s: s.replace(".", "[.]"),
    "leet": lambda s: s.translate(str.maketrans("oOeEiIaAsS", "0033114455")),
    "empty-tags": lambda s: re.sub(r"(?<=\w)(?=\w)", "<i></i>", s),
    "hidden-decoys": lambda s: re.sub(r"(\w)(\w)", r"\1{\\alpha&HFF&}x{\\alpha&H00&}\2", s),
    "rlo": lambda s: "\u202e" + s[::-1] + "\u202c",
    "small-caps": lambda s: "".join(_SMALL.get(c, c) for c in s),
    "dashed-letters": lambda s: re.sub(r"(?<=\w)(?=\w)", "-", s),
    "strike-marks": lambda s: "".join(c + ("\u0336" if c.isalpha() and i % 3 == 0 else "") for i, c in enumerate(s)),
}


def _left_reads_as_ad(lines):
    """Whatever survived still carries an address, brand or ad phrase."""
    return lines is not None and any(h.rule.strong or h.rule.category == "domain"
                                     for l in lines for h in adscan.scan_line(RULES, l, 0))


def test_english_ads_survive_no_readable_obfuscation():
    for ad in EN_ADS:
        for name, f in EN_TRANSFORMS.items():
            after, purged, _ = one(f(ad))
            assert purged and not _left_reads_as_ad(after), (name, ad, after)


def test_english_ad_split_over_two_cues():
    for a, b in [("Downloaded from", "YTS.MX"), ("Visit bestfreestreams.net", "for more movies"),
                 ("Watch free", "movies at movies123.to"), ("Please rate this subtitle", "www.osdb.link/abc12")]:
        after, purged, _ = run((a,), (b,))
        assert not _left_reads_as_ad(after[0]) and not _left_reads_as_ad(after[1]), (a, b, after)


EN_DIALOGUE = [  # from the library (run-on sentences, Spanish, names) and common speech
    "Oh, no, that's Will.i.am.", "and you've got the job.To be honest", "I'm done with drugs.Me neither.",
    "There's a WhatsApp group and--", "...every WhatsApp group.", "and downloaded from each IP\naddress in and around Salem.",
    "\u00a1Hola, amigo! Come on! \u00a1V\u00e9monos!", "Caf\u00e9 au lait for S\u00f8ren in \u0141\u00f3d\u017a.",
    "n\u01d0 h\u01ceo, that's how you say it.", "6  5  4  3  2  1", "T H E  S I M P S O N S", "A A A A A A",
    "Send me an e-mail.", "I watch everything with subtitles on.", "We stream the game online tonight.",
    "Free movies? At this hour?", "Join us for dinner on Sunday.", "Follow me on the way out.",
    "The dot-com bubble burst in 2000.", "I'll text you the address.", "It's 100% off the record.",
    "Take the 101 to the 405.", "He scored 1337 points.", "Ripped by a bear, they said.",
    "Translation: he's not coming.", "My subtitles are in Spanish.",
]


def test_english_dialogue_is_not_cut():
    for text in EN_DIALOGUE:
        after, purged, _ = one(*text.split("\n"))
        assert not purged, (text, after)


# ---------------------------------------------------------------- obfuscation signal / sanitizer

def _kinds(line):
    return {k for k, _, _ in adscan.obfuscations(line)}


def test_obfuscation_signals():
    assert _kinds("Visit best\u200bfree.net") == {"invisible-in-word"}
    assert _kinds("Visit b\u0435stfree.net") == {"lookalike"}                       # Cyrillic e
    assert _kinds("free {\\alpha&HFF&}movies") == {"hidden-text"}
    assert _kinds("<font size=0>x</font>243.net") == {"hidden-text"}
    assert _kinds("243.{}net") == {"empty-override"}
    assert _kinds("\u202eten.342") == {"bidi-override"}
    assert _kinds("n\u0336et") == {"combining"}
    assert _kinds("\U0001d42f\U0001d422\U0001d42c\U0001d422\U0001d42d") == {"lookalike"}  # math bold "visit"


def test_ordinary_text_has_no_obfuscation_signal():
    for line in ["\u200e你好", "\u202aDr. Smith\u202c：你好", "什\u200b\u200b么",
                 "\u00a1Hola!", "Caf\u00e9 S\u00f8ren \u0141\u00f3d\u017a", "n\u01d0 h\u01ceo", "e\u0301t\u00e9",
                 "<font size=\"16\">Hello</font>", "{\\fs16}{\\c&HFFFFFF&}Hello", "{\\an8}Top", "\u2460 \u2461",
                 "T H E  S I M P S O N S", "\U0001f468\u200d\U0001f469\u200d\U0001f467", "\u05e9\u05dc\u05d5\u05dd \u202b\u05d0\u202c"]:
        assert not _kinds(line), (line, _kinds(line))


def test_obfuscation_turns_a_plain_domain_into_an_ad():
    after, purged, _ = one("Visit b\u0435stfreestreams.to")
    assert purged and after is None
    _, purged, warned = one("Visit bestfreestreams.to")        # plain letters, word-like TLD: only warned
    assert not purged and warned


def test_font_size_16_is_not_hidden_text():
    assert adscan.normalise('<font size="16">243.net</font>').text == "243.net"


def test_sanitize_line_is_display_preserving():
    s = lambda l, **k: adscan.sanitize_line(l, **k)[0]
    assert s("open\u200bsub\u2060titles") == "opensubtitles"
    assert s("www.\u043epensubtitles.\u043erg") == "www.opensubtitles.org"
    assert s("\u0421\u043e\u043c Le\u0443n") == "\u0421\u043e\u043c Leyn"          # pure Cyrillic word kept
    assert s("Caf\u00e9 S\u00f8ren \u0141\u00f3d\u017a \u00a1Hola! n\u01d0") == "Caf\u00e9 S\u00f8ren \u0141\u00f3d\u017a \u00a1Hola! n\u01d0"
    assert s("cafe\u0301") == "cafe\u0301"                                           # an accent: left as written
    assert s("n\u0336e\u0336t") == "net"
    assert s("\U0001d418\U0001d413\U0001d412.\U0001d40c\U0001d417") == "YTS.MX"
    assert s("\uff39\uff34\uff33.mx") == "YTS.mx" and s("\uff23\uff25\uff2f很忙") == "\uff23\uff25\uff2f很忙"
    assert s("\u1d0f\u1d1c\u0280 site") == "our site"
    assert s("{\\fs16}{\\c&HFFFFFF&}{\\an8}<font size=\"16\" color=#fff><i>Hi</i></font>") == \
        "{\\fs16}{\\c&HFFFFFF&}{\\an8}<font size=\"16\" color=#fff><i>Hi</i></font>"
    for styled in ["243.{\\alpha&HFF&}net", "{\\fs0\\c&H00&}x", "<font size=0 color=red>x</font>",
                   "One <font size=\"1\">word</font>.", "{\\t(0,800,\\alpha&HFF&)}Goodbye."]:
        assert s(styled) == styled, styled          # styling is never rewritten; the scan judges hidden text
    assert s("Y<i></i>TS<b> </b>.MX") == "YTS .MX" and s("243.{}net") == "243.net"
    assert s("\u200e你好\u202aA\u202c") == "你好A"
    assert s("\u05e9\u202b\u05d0\u202c", keep_bidi=True) == "\u05e9\u202b\u05d0\u202c"
    assert s("\U0001f468\u200d\U0001f469 \u2764\ufe0f") == "\U0001f468\u200d\U0001f469 \u2764\ufe0f"
    assert s("\u200b") == "\u200b"                                                # nothing visible left: unchanged
    assert s("a\u3164b\u2003c") == "a b c"
    assert s("bad\u0085codepage") == "bad\u0085codepage"                          # C1: an encoding problem


def test_sanitize_cli_reports_and_rewrites_only_with_the_flag():
    srt = "1\n00:00:01,000 --> 00:00:02,000\n\u200e你好\n\n2\n00:00:03,000 --> 00:00:04,000\nLe\u0443n\n\n"
    status, out = _apply(srt.encode(), name="x.en.srt")
    assert status == 0 and out == srt.encode()
    status, out = _apply(srt.encode(), name="x.en.srt", args=("--sanitize",))
    assert status == 0 and out.decode().rstrip("\n") == srt.replace("\u200e", "").replace("\u0443", "y").rstrip("\n")


# ---------------------------------------------------------------- round-3 review (Codex, Opus)

def _run_timed(*cues):
    """cues: (start_seconds, [lines]); each lasts 2 s."""
    def ts(t):
        return f"00:{int(t) // 60:02d}:{int(t) % 60:02d},000"
    doc = adscan.Document([], [adscan.Cue(str(k + 1), f"{ts(t)} --> {ts(t + 2)}", list(lines), no=k + 1)
                               for k, (t, lines) in enumerate(cues)], False)
    adscan.scan_document(doc, RULES)
    return [None if c.removed else c.lines for c in doc.cues]


def test_cues_a_minute_apart_do_not_corroborate_each_other():
    assert _run_timed((60, ["Start at the red dot to your left."]), (120, ["Visit us."])) == \
        [["Start at the red dot to your left."], ["Visit us."]]
    after = _run_timed((60, ["I ordered it on Amazon.com."]), (120, ["Come visit us, Grandma."]), (180, ["I miss you."]))
    assert after[1:] == [["Come visit us, Grandma."], ["I miss you."]], after


def test_back_to_back_split_ad_is_still_combined():
    after = _run_timed((60, ["Watch free"]), (62, ["movies at movies123.to"]))
    assert after == [None, None], after


def test_pinyin_dian_is_not_a_dot_in_english_and_does_not_crash():
    after, purged, _ = one("The median nerve is the nervus medianus.")
    assert not purged


def test_ideographic_full_stop_before_a_space_ends_a_sentence():
    _, purged, _ = one("按 B。 App 会重启。")
    assert not purged


def test_short_technical_greek_is_neither_folded_nor_contagious():
    after, _, _ = one("Say H\u03b1.", "Amazon.com")
    assert after == ["Say H\u03b1."], after
    after, _, _ = run(("Subtitles by Jane.",), ("Say H\u03b1.",), ("We are ready.",))
    assert after == [None, ["Say H\u03b1."], ["We are ready."]], after
    for line in ["Say H\u03b1.", "Give him 5\u03bcg of epinephrine.", "给他注射 5\u03bcg 肾上腺素",
                 "The p-value is \u03c32 squared.", "Give him 5\u00b5g now."]:
        assert adscan.sanitize_line(line)[0] == line, line


def test_sanitizer_keeps_accents_variants_and_keycaps():
    for line in ["\u1ecd\u0301", "葛\U000e0100", "Press 1\ufe0f\u20e3 now", "Press 1\u20e3 now"]:
        assert adscan.sanitize_line(line)[0] == line, ascii(line)
    for line in ["o\u0323\u0301", "The mean is x\u0304.", "<font face=\"Display x\u0304\">a</font>"]:
        assert adscan.sanitize_line(line)[0] == line, ascii(line)


def test_trailing_address_keeps_the_sentence_and_its_closing_tag():
    assert one("I will never give in. Amazon.com")[0] == ["I will never give in."]
    assert one("<i>We made it. Amazon.com</i>")[0] == ["<i>We made it.</i>"]


def test_sanitize_never_turns_dialogue_into_a_timing_line():
    srt = ("1\n00:00:01,000 --> 00:00:02,000\n00:05:00,000 \u200b--> 00:05:03,000\nThat is what the screen said.\n\n"
           "2\n00:00:03,000 --> 00:00:04,000\nOkay.\n\n")
    status, out = _apply(srt.encode(), name="x.en.srt", args=("--sanitize",))
    doc = adscan.parse_srt(out.decode())
    assert status == 0 and len(doc.cues) == 2 and doc.cues[0].timing.startswith("00:00:01"), out


def test_credit_cue_border_lines_go_with_the_credit():
    after, purged, _ = one("<font color=#38B0DE>----------------------------",
                           "本論壇字幕僅翻譯交流學習之用",
                           "禁止任何商業用途否則後果自負",
                           "----------------------------</font>")
    assert purged and after is None, after


REDTEAM_EN = {   # own round-3 attempts at readable English addresses
    "spaced-real-dot": [["Visit bestfreestreams . net for more"]],
    "spaced-tld": [["Visit bestfreestreams.n e t"]],
    "reprisal-en": [["We should go (bestfreestreams.ne t)"]],
    "comma-dot": [["Visit bestfreestreams,net"]],
    "new-tld": [["freeflix.stream"]],
    "shortener": [["Get it at is.gd/fr33"]], "shortener2": [["rb.gy/x7k2p"]], "goo.gl": [["goo.gl/abc12"]],
    "line-split-dot": [["Visit bestfreestreams", ".net for more movies"]],
    "line-split-dot2": [["Visit bestfreestreams.", "net"]],
    "one-letter-per-cue": [[c] for c in "freeflix.net"],
    "handle-ig": [["Follow @freeflixhd on Instagram"]], "handle-alone": [["IG: @freeflixhd"]],
    "discord-code": [["discord: gg/freeflix"]], "email-ad": [["Contact: ads@freeflix.stream"]],
    "ip-bare": [["Watch free at 185.22.33.4"]],
}


def test_own_red_team_english_addresses_are_cut():
    for name, cues in REDTEAM_EN.items():
        after, _, _ = run(*[tuple(c) for c in cues])
        assert not any(_left_reads_as_ad(a) for a in after), (name, after)
    assert one("We should go (bestfreestreams.ne t)")[0] == ["We should go"]


def test_sentence_breaks_are_not_joined_into_addresses():
    for cues in [(("I'm just asking you for",), ("one more chance, Mary.",), ("one more chance, Mary.", "求你")),
                 (("我在听。",), ("{\\r原文字幕}One... Can I call someone?",)),
                 (("它就是这样.",), ("Man/Boy Love的首字母",)),
                 (("Wait...",), ("one more thing.",)), (("Done.",), ("Net profit is up.",))]:
        _, purged, _ = run(*cues)
        assert not purged, cues


# ---------------------------------------------------------------- round-3 verification (Codex, Opus)

def test_a_trim_never_exposes_a_timing_line():
    srt = ("1\n00:00:01,000 --> 00:00:02,000\n(Amazon.com) 00:05:00,000 --> 00:05:03,000\nThat is what the screen said.\n\n"
           "2\n00:06:00,000 --> 00:06:01,000\nOkay.\n\n")
    status, out = _apply(srt.encode(), name="x.en.srt", args=("--sanitize",))
    doc = adscan.parse_srt(out.decode())
    assert status == 0 and [c.timing[:12] for c in doc.cues] == ["00:00:01,000", "00:06:00,000"], out


def test_joins_and_escalation_respect_time():
    after = _run_timed((1, ["It was income after tax."]), (61, ["net profit fell again."]), (121, ["Stay safe."]))
    assert after == [["It was income after tax."], ["net profit fell again."], ["Stay safe."]], after
    after = _run_timed((1, ["Instagram: @alice"]), (61, ["I downloaded it from my phone."]), (121, ["Come home."]))
    assert after[1:] == [["I downloaded it from my phone."], ["Come home."]], after


def test_disguise_evidence_must_share_the_line():
    after, purged, _ = one("She said o\u0323\u0336.", "I downloaded it from the archive.")
    assert not purged, after


def test_run_on_sentences_and_units_are_not_addresses():
    for line in ["Give her 10 fl.oz/day.", "按 B。App 会重启。", "Wait,Link!", "I said no.Shop is closed.",
                 "It's over.Net result: nothing.", "Sure,top it off.", "Well,net profit is up.", "Yeah,club soda.",
                 "He went quiet . online, he was loud.", "approx.km/hr",
                 "I downloaded it from the archive for version 2.10.300.1 yesterday."]:
        _, purged, _ = one(line)
        assert not purged, line


def test_technical_greek_and_marks_are_left_alone():
    for line in ["The marker is TNF\u03b1.", "IFN\u03b3 levels", "PPAR\u03b3 agonist", "The mean is x\u0304."]:
        assert adscan.sanitize_line(line)[0] == line, ascii(line)
        assert not _kinds(line), ascii(line)


def test_trim_keeps_by_sentences_and_nested_tags():
    assert one("By the way, I still love you. Amazon.com")[0] == ["By the way, I still love you."]
    assert one('<font color="red"><font size="14">We made it. Amazon.com</font></font>')[0] == \
        ['<font color="red"><font size="14">We made it.</font></font>']


def test_second_verification_cases():
    after, _, _ = one("I remember yesterday.", "Watch free movies downloaded from our channel.",
                      '<font size="1">I miss my family.</font>')
    assert after == ["I remember yesterday.", '<font size="1">I miss my family.</font>'], after
    assert one("It was income after tax.", "net profit fell again.")[1] is False
    after = _run_timed((121, ["It was income after tax."]), (1, ["net profit fell again."]), (181, ["Okay."]))
    assert after == [["It was income after tax."], ["net profit fell again."], ["Okay."]], after
    for line in ["The pump displaces 12 cu.in/rev.", "选 12。App 会重启。"]:
        assert not one(line)[1], line
    assert adscan.sanitize_line("Give her 1.5\u03bcg now.")[0] == "Give her 1.5\u03bcg now."
    assert one("By noon. Amazon.com")[0] == ["By noon."]
    assert one("<i>Keep this (Amazon.com</i>)", "Please.")[0] == ["<i>Keep this</i>", "Please."]


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok    {name}")
            except AssertionError as exc:
                failed += 1
                print(f"FAIL  {name}: {exc}")
    sys.exit(1 if failed else 0)
