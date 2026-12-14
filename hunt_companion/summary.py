"""Post-match summary: XP, Hunt Dollars, kills (plus bounty and monsters), read from one screenshot
of Hunt's summary page with the Windows OCR, and stored with the match it belongs to. Assists are
not on the summary screens (neither the summary page nor the team details tab shows them).

The screen also shows player names. They are only ever in memory: the OCR words are reduced to
the numbers here and then dropped, never stored or logged.

  data/summaries.json   {"version": 1, "matches": {<match id>: {"xp": .., "dollars": .., ...}}}
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from hunt_companion.capture import bitmap
from hunt_companion.capture.bitmap import Bitmap
from hunt_companion.capture.ocr import Line, Result, Word

FIELDS = ("xp", "xp_total", "dollars", "kills", "bounty", "monsters", "hunter_xp", "blood_bonds", "battle_pass",
          "judgment_marks")
# s after the match end the summary may still belong to it. Game.log opens the summary screen
# 17-30 s after the match end (see docs/internals.md); a player can stay on it for minutes.
MAX_AFTER = 15 * 60
# Hunt's text language (Game.log: "set user preferred language 'spanish'") -> OCR recognizer
OCR_LANG = {"english": "en-US", "spanish": "es-ES", "german": "de-DE", "french": "fr-FR",
            "italian": "it-IT", "russian": "ru-RU", "polish": "pl-PL", "portuguese": "pt-BR",
            "brazilian": "pt-BR", "chinese": "zh-CN", "japanese": "ja-JP", "korean": "ko-KR",
            "turkish": "tr-TR"}
LANG_RE = re.compile(rb"set user preferred language '(\w+)'")
# The summary page ("Resumen de la misión") at 1920x1080, measured on real screenshots (see
# docs/internals.md). Values sit in fixed places whatever the language, so they are found by
# position, not by their labels: (field, edge, x, y) = the value word's left or right edge and its
# vertical centre, in 1080p pixels. Bounty is shown twice; both places vote.
CELLS = (
    ("bounty", "right", 520, 244),    # top grid, left column: bounty collected
    ("kills", "right", 520, 344),     # top grid, left column: hunters killed
    ("monsters", "right", 918, 244),  # top grid, right column: monsters killed
    ("xp", "right", 920, 662),        # bloodline progress row, right end
    ("hunter_xp", "right", 866, 457),  # hunter progress row (only after an extraction), right end
    ("bounty", "left", 228, 835),     # total rewards row: bounty
    ("xp_total", "left", 360, 835),   # total rewards row: XP (hunter + bloodline; = bloodline after a death)
    ("dollars", "left", 492, 835),    # total rewards row: Hunt Dollars
    ("blood_bonds", "left", 624, 835),   # Blood Bonds: orange coin
    ("battle_pass", "left", 756, 835),   # battle pass points: a star (its colour follows the pass)
    ("judgment_marks", "left", 888, 835),  # grey circle with an X
)
# The image is read at these scales of a 1080p-high copy and the passes vote: on the first
# screenshot each scale missed a different small value (1x read them all, 2.5x lost the kills).
# Read as-is, a 720p screenshot gave "+2" as 42; resized to 1080p first it reads right.
OCR_SCALES = (1.0, 1.5, 2.0)
EDGE_TOL = 22   # px (1080p) a value's edge may be off its cell
ROW_TOL = 12    # px (1080p) a value's centre may be off its row
# OCR misreads of the leading "+" (as "*" or "4") and of digits in Hunt's number font
SIGN = "+*"
DIGIT_FIX = str.maketrans({"I": "1", "l": "1", "|": "1", "O": "0", "o": "0", "S": "5", "B": "8"})
VALUE_RE = re.compile(r"[+*]?[0-9IlOSB|][0-9IlOSB|.,]*")


def number(s: str) -> int | None:
    """'+4235' / '*150' / '4.325' / 'I' -> int, None for anything that isn't one value. Thousands
    separators differ by language and Hunt's values are whole numbers, so separators are dropped.
    A word of misread letters only ('Bob', 'SOS') is a word, not a number, unless it's one character."""
    s = s.strip()
    if not VALUE_RE.fullmatch(s):
        return None
    raw = re.sub(r"[.,]", "", s.lstrip(SIGN))
    if len(raw) > 1 and not re.search(r"[0-9]", raw):
        return None
    digits = raw.translate(DIGIT_FIX)
    return int(digits) if digits.isdigit() else None


def _cells(res: Result) -> dict[str, list[tuple[int, bool]]]:
    """Every (value, had a sign) found in each field's cells in one OCR pass."""
    u = res.height / 1080 if res.height else 1.0
    ox = (res.width - 1920 * u) / 2  # wider or narrower than 16:9: assume the layout stays centred
    found: dict[str, list[tuple[int, bool]]] = {}
    for line in res.lines:
        for w in line.words:
            v = number(w.text)
            if v is None:
                continue
            for field, side, x, y in CELLS:
                edge = w.x if side == "left" else w.x + w.w
                if abs(edge - (ox + x * u)) <= EDGE_TOL * u and abs(w.cy - y * u) <= ROW_TOL * u:
                    found.setdefault(field, []).append((v, w.text[:1] in SIGN))
    return found


def vote(cands: list[tuple[int, bool]]) -> int:
    """The value most passes agree on. Ties go to a value read with its '+' (a '+' misread as '4'
    makes a bigger number without one), then to the smaller value."""
    count: dict[int, list] = {}
    for v, signed in cands:
        c = count.setdefault(v, [0, 0])
        c[0] += 1
        c[1] += signed
    return max(count, key=lambda v: (count[v][0], count[v][1], -v))


# The top grid's value cells (x, y, w, h in 1080p pixels). Each holds "+N", right-aligned. Windows
# OCR drops a lone "+0" (on 2 screenshots it never read one, at any scale or contrast), so a cell
# OCR missed is checked by shape: a "+" and one glyph with a single centred hole is a 0.
GRID = {"bounty": (455, 228, 75, 34), "kills": (455, 328, 75, 34),
        "monsters": (853, 228, 75, 34), "tokens": (853, 328, 75, 34)}
# Total rewards row: the icon of each slot (centre x, y in 1080p). A reward the match didn't give
# leaves its slot empty (no icon, no value); measured: 0 bright pixels empty, 150+ with an icon.
SLOT_ICON = {"bounty": (200, 835), "xp": (333, 835), "dollars": (465, 835), "blood_bonds": (597, 835),
             "battle_pass": (729, 835), "judgment_marks": (861, 835)}
SLOT_LIT = 20       # bright pixels (> 140) in a 50x50 box: fewer = empty slot
# Values outside these are misreads (a "+" read as a 4 turns 2 kills into 42).
BOUNDS = {"kills": 12, "monsters": 400, "bounty": 20000, "dollars": 50000, "xp": 50000, "hunter_xp": 100000,
          "xp_total": 150000, "blood_bonds": 1000, "battle_pass": 10000, "judgment_marks": 1000}
# Parts read again on their own, at 2x: on one extraction no full-frame pass read the hunter XP
# ("+3156"), and the same row cropped read it at every scale. The crops start right of the
# names (hunter, player), so they hold only the numbers. (x, y, w, h) in 1080p pixels.
# Each crop holds one row, centred on it; the OCR's word heights on a crop this small drift by up
# to 14 px between scales, so a crop's words are put on its centre line.
CROPS = ((600, 432, 330, 50), (600, 640, 330, 44), (215, 813, 720, 44))


def _grid_cell(img: Bitmap, field: str, u: float, ox: float) -> list:
    x, y, w, h = GRID[field]
    return bitmap.blobs(img.gray(round(ox + x * u), round(y * u), round(w * u), round(h * u)),
                        min_px=max(2, round(4 * u * u)))


def _slot_empty(img: Bitmap, field: str, u: float, ox: float) -> bool:
    x, y = SLOT_ICON[field]
    s = round(50 * u)
    g = img.gray(round(ox + x * u) - s // 2, round(y * u) - s // 2, s, s)
    return sum(v > 140 for row in g for v in row) < SLOT_LIT * u * u


# Rewards row values the OCR missed are read by shape. Windows OCR never read a lone grey "+4" or
# "+9" (Judgment Marks) on 3 summaries, at any scale, contrast or crop, and once dropped "+775"
# (XP). The value is a "+" and a run of digit glyphs 15 px tall (1080p) starting at its cell's
# left edge; the next slot's icon is taller or further away, so the run ends there.
ROW_VALUES = {f: x for f, side, x, y in CELLS if y == 835}
GLYPH_H = 15        # px (1080p)
GLYPH_GAP = 6       # px (1080p) at most between two digits of one value
SHAPE_LEVEL = 0.55  # of the brightest pixel near the "+": the ink threshold (grey text peaks at 152)
# The real strips rescaled read right at 1080p, 1440p and 2160p, but 900p and 720p misread a digit
# (4 as 6, 2 as 5): the glyphs are too small for the hole and stroke rules, so smaller screens
# keep the OCR alone.
SHAPE_MIN_U = 1.0


def shape_value(img: Bitmap, field: str, u: float = 1.0, ox: float = 0.0) -> int | None:
    """A rewards row value read from its pixels: "+" then digits (bitmap.digit), or None."""
    if u < SHAPE_MIN_U - 0.01:
        return None
    x = round(ox + (ROW_VALUES[field] - 6) * u)
    y, w, h = round(815 * u), round(110 * u), round(40 * u)
    g = img.gray(x, y, w, h)
    if not g or not g[0]:
        return None
    head = max(max(r[:round(30 * u)]) for r in g)
    if head < 60:
        return None
    bs = [b for b in bitmap.blobs(g, max(40, round(head * SHAPE_LEVEL)), max(2, round(3 * u * u)))
          if b.h >= 4 * u]
    i = next((i for i, b in enumerate(bs) if bitmap.is_plus(b)), None)
    if i is None:
        return None
    lo, hi = (GLYPH_H - 3) * u, (GLYPH_H + 3) * u
    digits, prev = [], bs[i]
    for b in bs[i + 1:]:
        if not lo <= b.h <= hi or b.x0 - prev.x1 > GLYPH_GAP * u:
            break
        d = bitmap.digit(b)
        if d is None:
            return None
        digits.append(d)
        prev = b
    return int("".join(map(str, digits))) if digits else None


def crops(image: bytes) -> list[tuple[bytes, int, int, int]]:
    """(BMP, x, y, height) of each CROPS part of a screenshot, in its own pixels."""
    try:
        img = Bitmap(image)
    except ValueError:
        return []
    u, ox = _geometry(img)
    out = []
    for x, y, w, h in CROPS:
        px, py = round(ox + x * u), round(y * u)
        out.append((img.crop(px, py, round(w * u), round(h * u)), px, py, round(h * u)))
    return out


def shifted(results: list[Result], x: int, y: int, h: int, width: int, height: int) -> list[Result]:
    """OCR results of a one-row crop (at x, y, h high) placed back in a width x height screenshot,
    every word on the crop's centre line."""
    out = []
    for r in results:
        lines = [Line(ln.text, [Word(w.text, w.x + x, y + (h - w.h) // 2, w.w, w.h) for w in ln.words])
                 for ln in r.lines]
        out.append(Result(r.lang, width, height, lines, r.scale))
    return out


def _geometry(img: Bitmap) -> tuple[float, float]:
    u = img.height / 1080
    return u, (img.width - 1920 * u) / 2


REWARDS_ROW = (180, 805, 760, 60)  # x, y, w, h (1080p): the total rewards row, icons and values
ROW_STILL = 0.02  # mean brightness change between two frames below this share = the row stopped


def _row_level(img: Bitmap, u: float, ox: float) -> float:
    x, y, w, h = REWARDS_ROW
    g = img.gray(round(ox + x * u), round(y * u), round(w * u), round(h * u))
    return sum(map(sum, g)) / max(1, sum(map(len, g)))


def ready(image: bytes, before: bytes | None = None) -> bool:
    """True once the summary page has finished drawing. It animates in: the grid first, then the
    hunter and bloodline progress, and the total rewards row last, its slots fading in one by one
    (more than 12 s after it opened on an extraction, measured). Drawn = the grid's "+" signs are
    there, the XP slot (the first reward) is lit, and the rewards row looks the same as in the
    frame before (a second earlier)."""
    try:
        img = Bitmap(image)
    except ValueError:
        return False
    u, ox = _geometry(img)
    pluses = sum(bool(b) and bitmap.is_plus(b[0]) for b in (_grid_cell(img, f, u, ox) for f in GRID))
    if pluses < 3 or _slot_empty(img, "xp", u, ox):
        return False
    if before is None:
        return True
    try:
        prev = Bitmap(before)
    except ValueError:
        return False
    if (prev.width, prev.height) != (img.width, img.height):
        return False
    a, b = _row_level(img, u, ox), _row_level(prev, u, ox)
    return abs(a - b) <= ROW_STILL * max(a, b, 1.0)


def parse(results: list[Result] | Result, image: bytes | None = None) -> dict:
    """{field: int} for the fields found, voting across OCR passes. With the screenshot (BMP), the
    page is checked first (the top grid's four "+" signs: any other screen gives {}), a cell OCR
    missed may still be a 0, and an empty reward slot means 0 of that reward. Nothing else is kept."""
    if isinstance(results, Result):
        results = [results]
    cands: dict[str, list[tuple[int, bool]]] = {}
    for res in results:
        for f, vs in _cells(res).items():
            cands.setdefault(f, []).extend(vs)
    out = {f: vote(vs) for f, vs in cands.items()}
    if image is not None:
        try:
            img = Bitmap(image)
        except ValueError:
            img = None
        if img is not None:
            u, ox = _geometry(img)
            cells = {f: _grid_cell(img, f, u, ox) for f in GRID}
            if sum(bool(b) and bitmap.is_plus(b[0]) for b in cells.values()) < 3:
                return {}  # not the summary page (e.g. the team details tab)
            for f, b in cells.items():
                if f not in out and f != "tokens" and len(b) == 2 and bitmap.is_plus(b[0]) and bitmap.is_zero(b[1]):
                    out[f] = 0
            if not _slot_empty(img, "xp", u, ox):  # the rewards row is drawn: an empty slot is a 0
                for f in ("bounty", "dollars", "blood_bonds", "battle_pass", "judgment_marks"):
                    if f not in out and _slot_empty(img, f, u, ox):
                        out[f] = 0
                for f in ROW_VALUES:
                    if f not in out:
                        v = shape_value(img, f, u, ox)
                        if v is not None:
                            out[f] = v
    return {f: v for f, v in out.items() if f in BOUNDS and 0 <= v <= BOUNDS[f]}


# The top grid shows its final numbers as soon as it appears; the XP rows count up while the page
# draws (hunter XP read 7898, then 19586, 2 s apart), and the rewards row comes last.
STATIC = ("bounty", "kills", "monsters")


def settled(values: dict, before: dict) -> dict:
    """The values of a page that wasn't fully drawn that can be trusted: the grid's, and any other
    that the frame before read the same (it stopped counting)."""
    return {f: v for f, v in values.items() if f in STATIC or before.get(f) == v}


def correct_counter(kd: dict, values: dict) -> dict:
    """The overlay counter after its match's summary was read. Kills come from NVIDIA clips, which
    NVIDIA sometimes doesn't save; the summary's "hunters killed" is the match's real count, so it
    replaces the clip count and the session total moves by the difference."""
    if "kills" not in values:
        return kd
    diff = values["kills"] - kd.get("kills", 0)
    return {**kd, "kills": values["kills"], "session_kills": max(0, kd.get("session_kills", 0) + diff)}


def describe(values: dict) -> str:
    """'4,325 XP  $312  3 kills' for the fields that were read."""
    parts = []
    xp = values.get("xp_total", values.get("xp"))
    if xp is not None:
        parts.append(f"{xp:,} XP")
    if "dollars" in values:
        parts.append(f"${values['dollars']:,}")
    if "kills" in values:
        parts.append(f"{values['kills']} kill{'' if values['kills'] == 1 else 's'}")
    return "  ".join(parts)


def game_language(log_head: bytes) -> str | None:
    """Hunt's text language from the start of Game.log (the first preferred language it sets)."""
    m = LANG_RE.search(log_head)
    return m[1].decode("ascii", "replace").lower() if m else None


def pick_match(t: datetime, matches: list) -> object | None:
    """The match a summary screenshot taken at t belongs to: the last one that ended before t,
    at most MAX_AFTER s earlier, with no other match started in between. Matches: gamelog.Match."""
    ended = [m for m in matches if m.end is not None and m.end <= t + timedelta(seconds=5)]
    if not ended:
        return None
    last = max(ended, key=lambda m: m.end)
    if (t - last.end).total_seconds() > MAX_AFTER:
        return None
    if any(last.end < m.start <= t for m in matches):
        return None  # a newer match started (and hasn't ended): we're not on last's summary
    return last


CORE = ("kills", "xp", "dollars")  # read on 50-54 of the first 54 saved summaries


def complete(rec: dict | None) -> bool:
    """The match's saved summary already holds the core values, so going back to the summary
    screen doesn't read it again on its own (a re-read merges, and a half-drawn screen could
    overwrite a good value). The hotkey still reads it on request."""
    return bool(rec) and all(k in rec for k in CORE)


def path(data: Path) -> Path:
    return data / "summaries.json"


def load(data: Path) -> dict:
    try:
        r = json.loads(path(data).read_text("utf-8"))
        return r.get("matches", {}) if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: Path, match_id: str, values: dict, taken: datetime) -> dict:
    """Merge values into the match's record (a later read fills fields an earlier one missed, and
    a newer value wins). Atomic write. Returns the match's record."""
    allm = load(data)
    rec = dict(allm.get(match_id, {}))
    rec.update({k: int(v) for k, v in values.items() if k in FIELDS})
    rec["read_at"] = taken.isoformat(timespec="seconds")
    allm[match_id] = rec
    p = path(data)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps({"version": 1, "matches": allm}, indent=0), "utf-8")
    os.replace(tmp, p)
    return rec
