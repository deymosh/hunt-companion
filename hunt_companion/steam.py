"""Hunt's all-time playtime from Steam's own files on this PC. Read-only, and no request to Steam.

Steam keeps it per account in userdata/<account>/config/localconfig.vdf: minutes under the game's app
id, written when the game starts or stops. It covers every PC and counts menus and queues too, so it
is always more than the match time in Game.log. The account folder's name is never kept."""
from __future__ import annotations

import os
import re
from pathlib import Path

HUNT_APP = "594650"
# The game's block holds plain values and may nest one-level blocks (e.g. "autocloud").
APP_RE = re.compile(r'"' + HUNT_APP + r'"\s*\{((?:[^{}]|\{[^{}]*\})*)\}')
VALUE_RE = re.compile(r'"(LastPlayed|Playtime)"\s+"(\d+)"')


def steam_dir() -> Path:
    return Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"


def parse_playtime(text: str) -> tuple[int, int] | None:
    """(last played as a Unix time, minutes played) from a localconfig.vdf. The app id also names
    blocks without a playtime (e.g. cloud settings), so the first block that has one counts."""
    for m in APP_RE.finditer(text):
        v = dict(VALUE_RE.findall(m[1]))
        if "Playtime" in v:
            return int(v.get("LastPlayed", 0)), int(v["Playtime"])
    return None


def playtime_minutes(root: Path | None = None) -> int | None:
    """Minutes of Hunt on the account that played it last, None when Steam has no record of it."""
    found = []
    for p in ((root or steam_dir()) / "userdata").glob("*/config/localconfig.vdf"):
        try:
            v = parse_playtime(p.read_text("utf-8", "replace"))
        except OSError:  # Steam may be rewriting it
            continue
        if v:
            found.append(v)
    return max(found)[1] if found else None
