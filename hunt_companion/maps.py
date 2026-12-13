"""The map layer: the four maps, point categories, shared points and the player's own points.

Game.log names only the map of a match (PrepareLevel 'levels/<id>'): on 106 logs the level ids
were cemetery, civilwar, colorado, creek and shooting (the shooting range), with no compound
names and no coordinates. So every point comes from a person, never from the game.

- The map images are Crytek's art: tools/map_images.py downloads them from the wiki into
  %LOCALAPPDATA%\\HuntCompanion\\data\\maps on the player's PC. The repo holds no images.
- Shared points (`hunt_companion/data/map_points.json`) ship with the app. They are our own
  work under CC0, placed by hand from the in-game map; never copied from fan sites.
- The player's own points live in data\\map_points.json in the app root (appdirs), written atomically.

Positions are fractions of the square map (0..1 from the top-left corner), so they line up on
any copy of the map image whatever its pixel size.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path

from hunt_companion import gamelog

MAPS = [  # level id (Game.log), in the game's own map order
    {"id": "cemetery", "name": gamelog.MAP_NAMES["cemetery"]},
    {"id": "civilwar", "name": gamelog.MAP_NAMES["civilwar"]},
    {"id": "creek", "name": gamelog.MAP_NAMES["creek"]},
    {"id": "colorado", "name": gamelog.MAP_NAMES["colorado"]},
]
MAP_IDS = [m["id"] for m in MAPS]
# huntshowdownravenhq.com has one maps page with a map picker, no per-map address. Linked to,
# never scraped: the site has no data licence.
RAVENHQ_URL = "https://huntshowdownravenhq.com/maps/"
WIKI_MAP_URL = "https://huntshowdown.wiki.gg/wiki/Maps"
# External pages the app may open in the browser (the UI asks for them by key, never by URL).
LINKS = {"ravenhq": RAVENHQ_URL, "wiki": WIKI_MAP_URL}

# What a mark can be, grouped the way the map reads: where you come in and get out, the
# monsters worth knowing about, fixed places, what you loot, and your own notes. The types are the game's own; the
# icons are ours (ui/js/map.js). Fights are personal and never part of the shared layer.
GROUPS = [
    {"key": "routes", "label": "Spawns and exits"},
    {"key": "threats", "label": "Threats"},
    {"key": "places", "label": "Places"},
    {"key": "supply", "label": "Supply"},
    {"key": "yours", "label": "Yours"},
]
CATEGORIES = [  # key, label, group
    {"key": "spawn", "label": "Hunter spawn", "group": "routes"},
    {"key": "wagon", "label": "Extraction wagon", "group": "routes"},
    {"key": "boat", "label": "Extraction boat", "group": "routes"},
    {"key": "rotjaw", "label": "Rotjaw", "group": "threats"},
    {"key": "hellborn", "label": "Hellborn", "group": "threats"},
    {"key": "compound", "label": "Compound name", "group": "places"},
    {"key": "hunting_tower", "label": "Hunting tower", "group": "places"},
    {"key": "watch_tower", "label": "Watch tower", "group": "places"},
    {"key": "workbench", "label": "Workbench", "group": "places"},
    {"key": "armory", "label": "Armory", "group": "places"},
    {"key": "register", "label": "Cash register", "group": "places"},
    {"key": "kennel", "label": "Dog kennel", "group": "places"},
    {"key": "coop", "label": "Chicken coop", "group": "places"},
    {"key": "easter_egg", "label": "Easter egg", "group": "places"},
    {"key": "firefighter", "label": "Firefighter supply", "group": "supply"},
    {"key": "military", "label": "Military supply", "group": "supply"},
    {"key": "medical", "label": "Medical supply", "group": "supply"},
    {"key": "clockmaker", "label": "Clockmaker's supply", "group": "supply"},
    {"key": "postal", "label": "Postal supply", "group": "supply"},
    {"key": "cocoon", "label": "Beetle cocoon", "group": "supply"},  # loot: it gives a beetle
    {"key": "clue", "label": "Clue", "group": "yours"},
    {"key": "fight", "label": "Fight", "group": "yours"},
    {"key": "note", "label": "Note", "group": "yours"},
]
CAT_KEYS = {c["key"] for c in CATEGORIES}
SHARED_CATS = CAT_KEYS - {"fight"}
LABEL_MAX = 60
MAX_POINTS = 2000  # per map: far above any real use, keeps a runaway client from bloating the file
POINT_ID_RE = re.compile(r"[0-9a-f]{6,32}")
MATCH_ID_RE = re.compile(r"\d{4}-\d\d-\d\d_\d{6}")
SHARED_FILE = Path(__file__).resolve().parent / "data" / "map_points.json"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")


def clean_point(p: dict, shared: bool = False) -> dict | None:
    """A validated copy of one point, or None. Unknown keys are dropped."""
    if not isinstance(p, dict):
        return None
    cat = str(p.get("cat") or "")
    if cat not in (SHARED_CATS if shared else CAT_KEYS):
        return None
    try:
        x, y = float(p["x"]), float(p["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        return None
    pid = str(p.get("id") or "") or uuid.uuid4().hex[:10]
    if not POINT_ID_RE.fullmatch(pid):
        return None
    out = {"id": pid, "cat": cat, "x": round(x, 5), "y": round(y, 5)}
    label = " ".join(str(p.get("label") or "").split())[:LABEL_MAX]
    if label:
        out["label"] = label
    match = str(p.get("match") or "")
    if match and not shared and MATCH_ID_RE.fullmatch(match):
        out["match"] = match
    if not shared and isinstance(p.get("created"), str) and len(p["created"]) <= 32:
        out["created"] = p["created"]
    return out


def clean_file(d: dict, shared: bool = False) -> dict:
    """Keep the known maps and valid points of a loaded points file."""
    maps = d.get("maps") if isinstance(d, dict) else None
    out: dict[str, list[dict]] = {m: [] for m in MAP_IDS}
    if isinstance(maps, dict):
        for mid in MAP_IDS:
            pts = maps.get(mid)
            if isinstance(pts, list):
                seen: set[str] = set()
                for p in pts[:MAX_POINTS]:
                    c = clean_point(p, shared)
                    if c and c["id"] not in seen:
                        seen.add(c["id"])
                        out[mid].append(c)
    return out


def load_shared(path: Path = SHARED_FILE) -> dict:
    try:
        d = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"licence": d.get("licence"), "note": d.get("note"), "maps": clean_file(d, shared=True)}


def shared_export(points: list[dict]) -> list[dict]:
    """The player's points in the shared file's format: no fights, no match link, no dates."""
    out = []
    for p in points:
        c = clean_point(p, shared=True)
        if c:
            out.append(c)
    return out


def map_image(maps_dir: Path, mid: str) -> Path | None:
    """The image for a map: <id>.png from tools/map_images.py, or a file the player put there."""
    if mid not in MAP_IDS:
        return None
    for ext in IMAGE_EXT:
        p = maps_dir / f"{mid}{ext}"
        if p.is_file():
            return p
    return None


class MapPoints:
    """The player's own points in data\\map_points.json in the app root (appdirs)."""

    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()
        try:
            d = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            d = {}
        self.maps = clean_file(d)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "maps": self.maps}, indent=1), "utf-8")
        os.replace(tmp, self.path)

    def put(self, mid: str, point: dict) -> dict:
        if mid not in MAP_IDS:
            return {"error": "unknown map"}
        clean = clean_point(point)
        if not clean:
            return {"error": "bad point"}
        with self.lock:
            pts = self.maps[mid]
            old = next((i for i, x in enumerate(pts) if x["id"] == clean["id"]), None)
            if old is None:
                if len(pts) >= MAX_POINTS:
                    return {"error": "too many points on this map"}
                clean.setdefault("created", datetime.now().isoformat(timespec="seconds"))
                pts.append(clean)
            else:
                clean["created"] = pts[old].get("created") or datetime.now().isoformat(timespec="seconds")
                pts[old] = clean
            self.save()
        return {"point": clean}

    def delete(self, mid: str, pid: str) -> dict:
        if mid not in MAP_IDS:
            return {"error": "unknown map"}
        with self.lock:
            before = len(self.maps[mid])
            self.maps[mid] = [x for x in self.maps[mid] if x["id"] != pid]
            if len(self.maps[mid]) == before:
                return {"error": "no such point"}
            self.save()
        return {"ok": True}
