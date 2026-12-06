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
    ("请把双语字幕打开。",), ("我住在 101.co 房间",), ("他说 1985.Me 和我",), ("房间号 101。TV 开着",),
    ("我在2018. Live 演唱会上见过他",), ("后期：我们再说",), ("字幕：打开",), ("协调：好的",), ("监制：明天到",), ("她在影院扫了二维码。",), ("你看了最新那部电影的发布会吗",), ("这首歌首发于1999年",), ("{\\3c&Hd90c15&}九龙煮夫 倾情奉献",), ("更多精彩今晚六点登陆www.Freeolive.com", "log on to www.Freeolive.Com tonight"),
    ("不 需要说明的是 登录我们的官网TheSimpsons.com",),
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
    after, _, _ = one("登录我们的官网 (新片首发243.net)", "For details, log on to TheSimpsons.com.")
    assert after == ["登录我们的官网", "For details, log on to TheSimpsons.com."]
    after, _, _ = one("No! For details, log on to TheSimpsons.com.", "登录我们的官网TheSimpsons.com", "(243.net)")
    assert after == ["No! For details, log on to TheSimpsons.com.", "登录我们的官网TheSimpsons.com"]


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
