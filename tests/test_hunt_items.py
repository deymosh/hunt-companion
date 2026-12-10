"""Price-diff logic of tools/hunt_items.py (no network, no real items.json)."""
import json
import sys
from pathlib import Path


TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import hunt_items


def item(iid, name, price, category="weapon"):
    return {"id": iid, "name": name, "price": price, "category": category}


def write_old(tmp_path, payload):
    p = tmp_path / "old.json"
    p.write_text(json.dumps(payload), "utf-8")
    return p


def test_missing_old_file_returns_empty(tmp_path):
    # tmp_path has no old.json
    assert hunt_items.price_changes(tmp_path / "old.json", {"items": []}) == {"since": None, "items": []}


def test_broken_old_file_returns_empty(tmp_path):
    p = tmp_path / "old.json"
    p.write_text("not json", "utf-8")
    assert hunt_items.price_changes(p, {"items": []}) == {"since": None, "items": []}


def test_changed_new_and_removed_items(tmp_path):
    old = write_old(tmp_path, {
        "game_version": "2.9", "fetched_at": "2026-12-01T00:00:00Z",
        "items": [item("mosin", "Mosin", 500), item("knife", "Knife", 20, "tool"),
                  item("gone", "Removed Thing", 100, "consumable")],
    })
    data = {"game_version": "2.10", "fetched_at": "2026-12-09T00:00:00Z",
            "items": [item("mosin", "Mosin", 650), item("knife", "Knife", 20, "tool"),
                      item("new", "New Thing", 300)]}
    result = hunt_items.price_changes(old, data)

    assert result["since"] == "2.9"
    assert result["detected_at"] == "2026-12-09T00:00:00Z"
    assert [c["id"] for c in result["items"]] == ["mosin", "new", "gone"]  # sorted by name
    by_id = {c["id"]: c for c in result["items"]}
    assert by_id["mosin"] == {"id": "mosin", "name": "Mosin", "old": 500, "new": 650}
    assert by_id["new"] == {"id": "new", "name": "New Thing", "old": None, "new": 300}
    assert by_id["gone"] == {"id": "gone", "name": "Removed Thing", "old": 100, "new": None}


def test_unchanged_prices_keep_the_previous_change_set(tmp_path):
    previous = {"since": "2.8", "detected_at": "2026-11-20T00:00:00Z",
                "items": [{"id": "mosin", "name": "Mosin", "old": 450, "new": 500}]}
    old = write_old(tmp_path, {"game_version": "2.9", "price_changes": previous,
                               "items": [item("mosin", "Mosin", 500), item("knife", "Knife", 20, "tool")]})
    data = {"fetched_at": "2026-12-09T00:00:00Z",
            "items": [item("mosin", "Mosin", 500), item("knife", "Knife", 20, "tool")]}
    assert hunt_items.price_changes(old, data) == previous


def test_unchanged_without_previous_changes_gives_empty(tmp_path):
    old = write_old(tmp_path, {"items": [item("mosin", "Mosin", 500)]})
    assert hunt_items.price_changes(old, {"items": [item("mosin", "Mosin", 500)]}) == {"since": None, "items": []}


def test_items_outside_weapon_tool_consumable_are_ignored(tmp_path):
    old = write_old(tmp_path, {"items": [item("t1", "Trait One", 3, "trait"),
                                         item("a1", "Ammo One", 10, "ammo")]})
    data = {"items": [item("t1", "Trait One", 5, "trait"), item("a1", "Ammo One", 12, "ammo"),
                      item("t2", "Trait Two", 4, "trait")]}
    assert hunt_items.price_changes(old, data)["items"] == []


def test_removed_item_missing_a_name_still_works(tmp_path):
    old = write_old(tmp_path, {"items": [{"id": "x", "name": "X", "category": "weapon"}]})
    result = hunt_items.price_changes(old, {"items": []})
    assert result["items"] == [{"id": "x", "name": "X", "old": None, "new": None}]
