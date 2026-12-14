"""Post-match summary: hotkey parsing, OCR result parsing, pixel checks and match linking, on
synthetic data only (invented numbers, words and drawn shapes; no screenshots, no player names)."""
from datetime import datetime, timedelta

import pytest

from hunt_companion import config, gamelog, summary
from hunt_companion.capture import bitmap, hotkey, screenshot
from hunt_companion.capture.ocr import Line, Result, Word, parse as parse_ocr


# ---- hotkey -----------------------------------------------------------------------------------
@pytest.mark.parametrize("spec, canon", [("f8", "F8"), ("F12", "F12"), ("ctrl+alt+s", "Ctrl+Alt+S"),
                                         ("Shift + F9", "Shift+F9"), ("alt+ctrl+1", "Ctrl+Alt+1"),
                                         ("numpad5", "NumPad5"), ("ctrl+pagedown", "Ctrl+PageDown")])
def test_hotkey_canonical(spec, canon):
    assert hotkey.normalize(spec) == canon


def test_hotkey_codes():
    assert hotkey.parse("F8")[:2] == (0, 0x77)
    assert hotkey.parse("Ctrl+Alt+S")[:2] == (hotkey.MOD_CONTROL | hotkey.MOD_ALT, ord("S"))


@pytest.mark.parametrize("spec", ["", "s", "shift+s", "ctrl+ctrl+f1", "hyper+f1", "f25", "ctrl+enter"])
def test_hotkey_rejects(spec):
    with pytest.raises(ValueError):
        hotkey.parse(spec)


def test_config_hotkey_validation(tmp_path):
    assert config.validate({"summary": {"hotkey": "ctrl+alt+s"}})["summary"]["hotkey"] == "Ctrl+Alt+S"
    assert config.validate({"summary": {"hotkey": "s"}})["summary"]["hotkey"] == "F8"  # bad -> default
    assert config.validate({"summary": {"hotkey": ""}})["summary"]["hotkey"] == ""      # off
    assert config.validate({})["overlay"] == {"notes": False, "counter": False}


# ---- numbers and OCR words ----------------------------------------------------------------------
@pytest.mark.parametrize("text, value", [("+4235", 4235), ("*150", 150), ("4.325", 4325), ("4,325", 4325),
                                         ("+0", 0), ("I", 1), ("1O", 10), ("abc", None), ("", None),
                                         ("Bob", None), ("SOS", None), ("580/750", None), ("Player", None)])
def test_number(text, value):
    assert summary.number(text) == value


def word(text: str, x: float, cy: float, right: bool = False, u: float = 1.0) -> Word:
    """A word box 12 px per character, 17 px high; x is its right edge when right=True."""
    w = 12 * len(text) * u
    h = 17 * u
    return Word(text, int(x - w if right else x), int(cy - h / 2), int(w), int(h))


def page(words: list[Word], w: int = 1920, h: int = 1080) -> Result:
    return Result("es-ES", w, h, [Line(x.text, [x]) for x in words])


SUMMARY_WORDS = [word("+150", 520, 244, True), word("+2", 520, 344, True), word("+7", 918, 244, True),
                 word("Name", 187, 662), word("+4235", 920, 662, True),
                 word("+150", 228, 835), word("+4235", 360, 835), word("+150", 492, 835), word("+104", 755, 835)]


def test_parse_positions():
    assert summary.parse(page(SUMMARY_WORDS)) == {"bounty": 150, "kills": 2, "monsters": 7, "xp": 4235,
                                                  "xp_total": 4235, "dollars": 150, "battle_pass": 104}


def test_parse_scales_with_resolution():
    u = 1440 / 1080
    ws = [word("+2", 520 * u, 344 * u, True, u), word("+4235", 360 * u, 835 * u, u=u)]
    assert summary.parse(page(ws, 2560, 1440)) == {"kills": 2, "xp_total": 4235}


def test_parse_ignores_off_cell_words():
    ws = [word("42", 700, 344), word("+3", 520, 400, True), word("+9", 300, 835)]
    assert summary.parse(page(ws)) == {}


def test_vote_across_passes():
    # one pass misreads "+2" as "42" (dropped by the bounds) and "+150" as "4150"
    a = page([word("+2", 520, 344, True), word("+150", 492, 835)])
    b = page([word("42", 520, 344, True), word("4150", 492, 835)])
    c = page([word("+2", 520, 344, True), word("*150", 492, 835)])
    assert summary.parse([a, b, c]) == {"kills": 2, "dollars": 150}
    assert summary.vote([(4150, False), (150, True)]) == 150


def test_ocr_json():
    rs = parse_ocr({"lang": "en-US", "w": 1920, "h": 1080, "passes": [
        {"scale": 1.0, "lines": [{"t": "+2", "w": [{"t": "+2", "b": [500, 336, 20, 17]}]}]},
        {"scale": 2.0, "lines": []}]})
    assert [r.scale for r in rs] == [1.0, 2.0] and rs[0].lines[0].box == (500, 336, 520, 353)
    assert summary.parse(rs) == {"kills": 2}


# ---- pixels: page check, lone "+0", empty reward slots -------------------------------------------
def canvas(w: int = 1920, h: int = 1080) -> bytearray:
    return bytearray(b"\x20\x20\x20\xff" * (w * h))  # dark grey, like the summary panel


def fill(px: bytearray, x0: int, y0: int, x1: int, y1: int, v: int = 230, w: int = 1920) -> None:
    for y in range(y0, y1):
        px[(y * w + x0) * 4:(y * w + x1) * 4] = bytes([v, v, v, 255]) * (x1 - x0)


def plus(px, x, y):  # a 7x7 "+" with its top-left corner at x, y
    fill(px, x, y + 3, x + 7, y + 5)
    fill(px, x + 3, y, x + 5, y + 7)


def zero(px, x, y):  # a 10x16 ring
    fill(px, x, y, x + 10, y + 16)
    fill(px, x + 3, y + 3, x + 7, y + 13, 0x20)


def two(px, x, y):  # any glyph without a hole
    fill(px, x, y, x + 10, y + 16)


def bmp(px: bytearray, w: int = 1920, h: int = 1080) -> bytes:
    return screenshot._bmp(w, h, bytes(px))


def grid(px, kills_glyph=zero):
    for gx, gy in ((500, 238), (500, 338), (898, 238), (898, 338)):  # bounty, kills, monsters, tokens
        plus(px, gx, gy)
    kills_glyph(px, 509, 336)
    zero(px, 509, 236)
    zero(px, 907, 336)


def test_pixels_lone_zero_and_empty_slots():
    px = canvas()
    grid(px)
    two(px, 907, 236)               # monsters: not a 0, and OCR didn't read it -> unknown
    fill(px, 320, 820, 346, 850)    # xp slot icon; bounty and dollars slots stay empty
    ocr_pass = page([word("+565", 360, 835), word("+565", 920, 662, True)])
    assert summary.parse([ocr_pass], bmp(px)) == {"xp": 565, "xp_total": 565, "kills": 0, "bounty": 0, "dollars": 0,
                                                  "blood_bonds": 0, "battle_pass": 0, "judgment_marks": 0}


def test_pixels_ocr_wins_over_shape():
    px = canvas()
    grid(px)
    fill(px, 450, 820, 480, 850)    # dollars slot has an icon: never 0 by shape
    assert summary.parse([page([word("+3", 520, 344, True)])], bmp(px)) == {"kills": 3, "bounty": 0}


def test_pixels_reject_other_screens():
    px = canvas()                   # no "+" in the grid cells: e.g. the team details tab
    assert summary.parse([page(SUMMARY_WORDS)], bmp(px)) == {}


def test_bitmap_shapes():
    px = canvas(40, 20)
    w = 40
    fill(px, 2, 5, 9, 7, w=w)
    fill(px, 4, 2, 6, 10, w=w)                         # "+"
    fill(px, 12, 2, 22, 18, w=w)
    fill(px, 15, 5, 19, 15, 0x20, w=w)                 # "0"
    fill(px, 26, 2, 36, 18, w=w)
    fill(px, 29, 3, 33, 8, 0x20, w=w)                  # a hole in the top part: a 9, not a 0
    img = bitmap.Bitmap(bmp(px, 40, 20))
    b = bitmap.blobs(img.gray(0, 0, 40, 20))
    assert [bitmap.is_plus(x) for x in b] == [True, False, False]
    assert [bitmap.is_zero(x) for x in b] == [False, True, False]


# Simple stroke digits, 8x15 (the 1 is 4 wide): only the traits bitmap.digit reads (holes, a narrow
# 1, a 5's upper-left stroke, a 7 that leans left) match Hunt's number font.
TOP, MID, LEFT, RIGHT, BOTH = "########", "########", "##......", "......##", "##....##"
DIGITS = {
    "0": [TOP] + [BOTH] * 13 + [TOP],
    "1": ["..##", ".###", "####"] + ["..##"] * 12,
    "2": [TOP] * 2 + [RIGHT] * 5 + [MID] + [LEFT] * 5 + [TOP] * 2,
    "3": [TOP] * 2 + [RIGHT] * 5 + [MID] + [RIGHT] * 5 + [TOP] * 2,
    "4": [".....##."] * 3 + ["...####."] * 2 + ["..##.##."] * 5 + [TOP] * 2 + [".....##."] * 3,
    "5": [TOP] * 2 + [LEFT] * 5 + [MID] + [RIGHT] * 5 + [TOP] * 2,
    "6": [TOP] * 2 + [LEFT] * 5 + [MID] + [BOTH] * 5 + [TOP] * 2,
    "7": [TOP] * 2 + [RIGHT] * 3 + [".....##."] * 3 + ["....##.."] * 3 + ["...##..."] * 4,
    "8": [TOP] * 2 + [BOTH] * 5 + [MID] + [BOTH] * 5 + [TOP] * 2,
    "9": [TOP] * 2 + [BOTH] * 5 + [MID] + [RIGHT] * 5 + [TOP] * 2,
}


def glyph(px, x, y, art, v=230, w=1920, k=1):
    """Draw ASCII art ('#' = ink) with its top-left corner at x, y, each cell k x k pixels."""
    for r, row in enumerate(art):
        for c, ch in enumerate(row):
            if ch == "#":
                fill(px, x + c * k, y + r * k, x + (c + 1) * k, y + (r + 1) * k, v, w)


def value(px, x, y, text, v=230, w=1920, k=1):
    """'+N' as it sits in a reward slot: a 7x7 "+" centred on the digits' row, 3 px gaps."""
    fill(px, x, y + 6 * k, x + 7 * k, y + 8 * k, v, w)
    fill(px, x + 3 * k, y + 3 * k, x + 4 * k + k, y + 10 * k, v, w)
    x += 10 * k
    for ch in text:
        glyph(px, x, y, DIGITS[ch], v, w, k)
        x += (len(DIGITS[ch][0]) + 3) * k


def test_digit_shapes():
    px = canvas(200, 20)
    for i, d in enumerate("0123456789"):
        glyph(px, 2 + i * 12, 2, DIGITS[d], w=200)
    b = bitmap.blobs(bitmap.Bitmap(bmp(px, 200, 20)).gray(0, 0, 200, 20))
    assert [bitmap.digit(x) for x in b] == list(range(10))


def test_shape_value_reads_grey_judgment_marks():
    px = canvas()
    value(px, 888, 828, "4", v=150)  # Judgment Marks: small grey digits the OCR misses
    value(px, 756, 828, "1203", v=200)
    img = bitmap.Bitmap(bmp(px))
    assert summary.shape_value(img, "judgment_marks") == 4
    assert summary.shape_value(img, "battle_pass") == 1203
    assert summary.shape_value(img, "dollars") is None  # nothing there


def test_shape_value_scales_up_not_down():
    px = canvas(3840, 2160)
    value(px, 888 * 2, 828 * 2, "96", v=150, w=3840, k=2)
    assert summary.shape_value(bitmap.Bitmap(bmp(px, 3840, 2160)), "judgment_marks", 2.0) == 96
    px = canvas(1280, 720)
    value(px, 592, 552, "4", v=150, w=1280)
    assert summary.shape_value(bitmap.Bitmap(bmp(px, 1280, 720)), "judgment_marks", 720 / 1080) is None


def test_parse_fills_reward_values_ocr_missed():
    px = canvas()
    grid(px)
    fill(px, 320, 820, 346, 850)    # xp slot icon: the rewards row is drawn
    fill(px, 848, 820, 874, 850)    # judgment marks icon
    value(px, 888, 828, "9", v=150)
    ocr_pass = page([word("+565", 360, 835), word("+565", 920, 662, True)])
    out = summary.parse([ocr_pass], bmp(px))
    assert out["judgment_marks"] == 9 and out["xp_total"] == 565


def test_correct_counter_from_summary_kills():
    kd = {"kills": 1, "deaths": 1, "session_kills": 5, "session_deaths": 2}
    assert summary.correct_counter(kd, {"kills": 3}) == {"kills": 3, "deaths": 1, "session_kills": 7,
                                                         "session_deaths": 2}  # NVIDIA missed two clips
    assert summary.correct_counter(kd, {"xp": 900}) is kd
    assert summary.correct_counter({"kills": 4, "session_kills": 2}, {"kills": 0})["session_kills"] == 0


def test_describe():
    assert summary.describe({"xp": 4325, "dollars": 312, "kills": 1, "bounty": 9}) == "4,325 XP  $312  1 kill"
    assert summary.describe({"kills": 0}) == "0 kills"


def test_game_language():
    head = b"<16:56:18> [GamePlatform] Attempting to automatically set user preferred language 'spanish'...\n" \
           b"<16:56:18> [GamePlatform] Attempting to automatically set user preferred language 'english'...\n"
    assert summary.game_language(head) == "spanish" and summary.OCR_LANG["spanish"] == "es-ES"
    assert summary.game_language(b"nothing") is None


# ---- which match ---------------------------------------------------------------------------------
T0 = datetime(2026, 12, 10, 17, 0, 0)


def match(start_min: float, end_min: float | None) -> gamelog.Match:
    return gamelog.Match(T0 + timedelta(minutes=start_min), "colorado",
                         T0 + timedelta(minutes=end_min) if end_min is not None else None)


def test_pick_match_latest_ended():
    a, b = match(0, 20), match(25, 40)
    assert summary.pick_match(T0 + timedelta(minutes=40, seconds=30), [a, b]) is b


def test_pick_match_not_during_next_match():
    a, b = match(0, 20), match(25, None)
    assert summary.pick_match(T0 + timedelta(minutes=30), [a, b]) is None


def test_pick_match_too_late_or_none():
    assert summary.pick_match(T0 + timedelta(minutes=20 + 16), [match(0, 20)]) is None
    assert summary.pick_match(T0, []) is None


def test_save_merges(tmp_path):
    summary.save(tmp_path, "m1", {"xp": 100, "kills": 2, "name": "never stored", "assists": 1}, T0)
    rec = summary.save(tmp_path, "m1", {"dollars": 50, "kills": 3}, T0 + timedelta(seconds=10))
    assert rec == {"xp": 100, "kills": 3, "dollars": 50, "read_at": "2026-12-10T17:00:10"}
    assert summary.load(tmp_path)["m1"] == rec


def test_live_log_summary_event(tmp_path):
    p = tmp_path / "Game.log"
    p.write_bytes(b"Log Started at Thu Dec 10 17:00:00 2026 (UTC+1)\n")
    live = gamelog.LiveLog(p)
    live.poll()  # the existing file is read silently
    with open(p, "ab") as f:
        f.write(b"<16:20:00> Starting UI state machine 'post_match_summary/StateMachine'...\n")
    assert [e[0] for e in live.poll()] == ["summary"]


def test_ready_and_unlit_rewards_row():
    px = canvas()
    grid(px)
    assert not summary.ready(bmp(px))  # rewards row not drawn yet: no slot counts as empty
    assert "dollars" not in summary.parse([page([])], bmp(px))
    fill(px, 320, 820, 346, 850)       # the XP slot's icon appears last
    assert summary.ready(bmp(px))
    assert summary.parse([page([])], bmp(px))["dollars"] == 0


def test_hunter_xp_after_extraction():
    assert summary.parse(page([word("+19586", 866, 457, True)])) == {"hunter_xp": 19586}


def test_settled_keeps_grid_and_stopped_counters():
    now = {"kills": 3, "bounty": 448, "hunter_xp": 19586, "xp": 3000}
    assert summary.settled(now, {"hunter_xp": 7898, "xp": 3000}) == {"kills": 3, "bounty": 448, "xp": 3000}
    assert summary.settled(now, {}) == {"kills": 3, "bounty": 448}


def test_live_log_summary_end_event(tmp_path):
    p = tmp_path / "Game.log"
    p.write_bytes(b"Log Started at Thu Dec 10 17:00:00 2026 (UTC+1)\n")
    live = gamelog.LiveLog(p)
    live.poll()
    with open(p, "ab") as f:
        f.write(b"<16:20:00> Starting UI state machine 'post_match_summary/StateMachine'...\n"
                b"<16:20:30> Stopping UI state machine 'post_match_summary/StateMachine'...\n")
    assert [e[0] for e in live.poll()] == ["summary", "summary_end"]


def test_crop_words_go_back_on_their_row():
    r = page([Word("+3156", 227, 32, 37, 18)], 330, 50)   # drifted y inside a 50 px crop
    back = summary.shifted([r], 600, 432, 50, 1920, 1080)
    assert back[0].lines[0].words[0].x == 827 and back[0].lines[0].words[0].cy == 457
    assert summary.parse(back) == {"hunter_xp": 3156}


def test_bitmap_crop():
    px = canvas(40, 20)
    fill(px, 10, 5, 20, 15, w=40)
    part = bitmap.Bitmap(bitmap.Bitmap(bmp(px, 40, 20)).crop(8, 3, 16, 14))
    assert (part.width, part.height) == (16, 14)
    g = part.gray(0, 0, 16, 14)
    assert g[2][2] > 200 and g[0][0] < 50


def test_ready_waits_for_a_still_rewards_row():
    px = canvas()
    grid(px)
    fill(px, 320, 820, 346, 850)
    before = bmp(px)
    fill(px, 850, 815, 875, 855)    # the last slot is still fading in
    assert not summary.ready(bmp(px), before)
    assert summary.ready(bmp(px), bmp(px))


def test_complete_needs_the_core_values():
    assert summary.complete({"kills": 0, "xp": 1200, "dollars": 300, "read_at": "x"})
    assert not summary.complete({"kills": 2, "bounty": 0})  # xp and dollars missed: read again
    assert not summary.complete(None)
    assert not summary.complete({})
