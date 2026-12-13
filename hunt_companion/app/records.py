"""The player's own records kept next to the match archive: favourites/deleted sets, loadouts, nights and fight weapons."""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path


class JsonSet:
    """A set of strings persisted as a JSON list (favorites, deleted clip names)."""

    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()
        try:
            self.items = set(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError):
            self.items = set()

    def update(self, add=(), remove=()):
        with self.lock:
            self.items |= set(add)
            self.items -= set(remove)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(sorted(self.items)), "utf-8")
            os.replace(tmp, self.path)

LOADOUT_SLOTS = {"weapon": 2, "tool": 4, "consumable": 4}

class Records:
    """The player's own records in data\\records.json in the app root (appdirs): saved loadouts, which loadout was
    used on which night, and the weapon a fight was won with. Kept with the match archive so it
    survives log cleanup and reinstalls."""

    def __init__(self, path: Path):
        self.path, self.lock = path, threading.Lock()
        try:
            d = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            d = {}
        self.data = {"version": 1, "loadouts": d.get("loadouts", []), "nights": d.get("nights", {}),
                     "fights": d.get("fights", {})}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), "utf-8")
        os.replace(tmp, self.path)

    def put_loadout(self, lo: dict, known: dict) -> dict:
        """Validate and store one loadout. `known` maps item id -> category."""
        name = str(lo.get("name") or "").strip()[:60] or "Loadout"
        picked: dict[str, list[str]] = {c: [] for c in LOADOUT_SLOTS}
        for iid in lo.get("items") or []:
            cat = known.get(str(iid))
            if cat in picked and len(picked[cat]) < LOADOUT_SLOTS[cat]:
                picked[cat].append(str(iid))
        clean = {"id": str(lo.get("id") or "") or uuid.uuid4().hex[:10], "name": name,
                 "items": [i for c in LOADOUT_SLOTS for i in picked[c]],
                 "quartermaster": bool(lo.get("quartermaster"))}
        if not re.fullmatch(r"[0-9a-f]{6,32}", clean["id"]):
            return {"error": "bad loadout id"}
        with self.lock:
            los = self.data["loadouts"]
            old = next((x for x in los if x["id"] == clean["id"]), None)
            clean["created"] = old["created"] if old else datetime.now().isoformat(timespec="seconds")
            if old:
                los[los.index(old)] = clean
            else:
                los.append(clean)
            self.save()
        return {"loadout": clean}

    def delete_loadout(self, lid: str) -> dict:
        with self.lock:
            self.data["loadouts"] = [x for x in self.data["loadouts"] if x["id"] != lid]
            self.data["nights"] = {k: v for k, v in self.data["nights"].items() if v != lid}
            self.save()
        return {"ok": True}

    def set_night(self, night: str, lid: str | None) -> dict:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", night):
            return {"error": "bad night"}
        with self.lock:
            if lid and any(x["id"] == lid for x in self.data["loadouts"]):
                self.data["nights"][night] = lid
            else:
                self.data["nights"].pop(night, None)
            self.save()
        return {"ok": True}

    def set_fight(self, gid: str, weapon: str | None, known: dict) -> dict:
        if not re.fullmatch(r"[\w.-]{1,80}", gid):
            return {"error": "bad fight id"}
        with self.lock:
            if weapon and known.get(weapon) == "weapon":
                self.data["fights"][gid] = weapon
            else:
                self.data["fights"].pop(gid, None)
            self.save()
        return {"ok": True}
