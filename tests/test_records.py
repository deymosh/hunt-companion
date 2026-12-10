"""Records.put_loadout: validation and storage. Importing the app package must not start a server or window."""
import json
import os
import re

import pytest

if os.name != "nt":  # the app package imports ctypes.wintypes and uses CREATE_NO_WINDOW
    pytest.skip("the app is Windows-only", allow_module_level=True)

from hunt_companion.app.records import Records  # noqa: E402

KNOWN = {
    "mosin": "weapon", "mosin-sniper": "weapon", "romero": "weapon", "knife": "tool",
    "medkit": "tool", "choke": "consumable", "frag": "consumable", "vitality": "consumable",
}


def records(tmp_path):
    return Records(tmp_path / "records.json")


def test_put_loadout_keeps_known_items_in_slot_order(tmp_path):
    r = records(tmp_path)
    out = r.put_loadout({"name": "Sniper kit", "items": ["mosin", "knife", "medkit", "frag"]}, KNOWN)
    lo = out["loadout"]
    assert lo["name"] == "Sniper kit"
    assert lo["items"] == ["mosin", "knife", "medkit", "frag"]
    assert lo["quartermaster"] is False
    assert re.fullmatch(r"[0-9a-f]{6,32}", lo["id"])
    assert r.data["loadouts"] == [lo]


def test_unknown_item_ids_are_dropped(tmp_path):
    r = records(tmp_path)
    out = r.put_loadout({"items": ["mosin", "no-such-item", "", "knife"]}, KNOWN)
    assert out["loadout"]["items"] == ["mosin", "knife"]


def test_items_are_capped_per_slot(tmp_path):
    known = {"w1": "weapon", "w2": "weapon", "w3": "weapon", "t1": "tool", "t2": "tool", "t3": "tool",
             "t4": "tool", "t5": "tool"}
    out = records(tmp_path).put_loadout({"items": ["w3", "w1", "w2", "t1", "t2", "t3", "t4", "t5"]}, known)
    assert out["loadout"]["items"] == ["w3", "w1", "t1", "t2", "t3", "t4"]  # 2 weapons, 4 tools


def test_name_is_trimmed_to_60_characters_and_blank_falls_back(tmp_path):
    r = records(tmp_path)
    long_name = "  " + "x" * 100 + "  "
    out = r.put_loadout({"name": long_name, "items": []}, KNOWN)
    assert out["loadout"]["name"] == "x" * 60
    out = r.put_loadout({"name": "   ", "items": []}, KNOWN)
    assert out["loadout"]["name"] == "Loadout"


def test_bad_id_is_rejected(tmp_path):
    r = records(tmp_path)
    assert r.put_loadout({"id": "NOT-A-HEX-ID", "items": []}, KNOWN) == {"error": "bad loadout id"}
    assert r.data["loadouts"] == []
    assert r.put_loadout({"id": "abc", "items": []}, KNOWN) == {"error": "bad loadout id"}


def test_update_keeps_id_and_created_and_persists(tmp_path):
    path = tmp_path / "records.json"
    path.write_text(json.dumps({"version": 1, "loadouts": [
        {"id": "abc123", "name": "One", "items": ["mosin"], "quartermaster": False,
         "created": "2020-01-02T03:04:05"}]}), "utf-8")
    r = Records(path)
    second = r.put_loadout({"id": "abc123", "name": "Two", "items": ["knife"]}, KNOWN)["loadout"]
    assert second["id"] == "abc123"
    assert second["created"] == "2020-01-02T03:04:05"
    assert len(r.data["loadouts"]) == 1
    assert Records(path).data["loadouts"] == [second]

    stored = json.loads(path.read_text("utf-8"))
    assert stored["version"] == 1
    assert stored["loadouts"][0]["name"] == "Two"
    assert not list(tmp_path.glob("*.tmp"))


def test_quartermaster_is_boolean(tmp_path):
    out = records(tmp_path).put_loadout({"items": [], "quartermaster": "yes"}, KNOWN)
    assert out["loadout"]["quartermaster"] is True


def test_broken_records_file_loads_empty(tmp_path):
    path = tmp_path / "records.json"
    path.write_text("{broken", "utf-8")
    r = Records(path)
    assert r.data == {"version": 1, "loadouts": [], "nights": {}, "fights": {}}
