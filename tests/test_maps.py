"""Map layer: point validation, the shared file and the player's own points (synthetic data)."""
import json

from hunt_companion import maps


def test_clean_point_keeps_valid_fields_and_drops_the_rest():
    p = maps.clean_point({"id": "abc123", "cat": "clue", "x": 0.25, "y": "0.5", "label": "  by the   well ",
                          "match": "2026-12-09_002717", "created": "2026-12-09T00:30:00", "player": "x"})
    assert p == {"id": "abc123", "cat": "clue", "x": 0.25, "y": 0.5, "label": "by the well",
                 "match": "2026-12-09_002717", "created": "2026-12-09T00:30:00"}


def test_clean_point_rejects_bad_input():
    ok = {"cat": "spawn", "x": 0.1, "y": 0.1}
    assert maps.clean_point(ok)["id"]  # a new id is made
    assert maps.clean_point({**ok, "cat": "boss"}) is None
    assert maps.clean_point({**ok, "x": 1.5}) is None
    assert maps.clean_point({**ok, "y": -0.01}) is None
    assert maps.clean_point({**ok, "x": "near"}) is None
    assert maps.clean_point({**ok, "id": "../x"}) is None
    assert maps.clean_point("spawn") is None
    long = maps.clean_point({**ok, "label": "x" * 200})
    assert len(long["label"]) == maps.LABEL_MAX
    assert "match" not in maps.clean_point({**ok, "match": "yesterday"})


def test_shared_points_have_no_fights_matches_or_dates():
    assert maps.clean_point({"cat": "fight", "x": 0.5, "y": 0.5}, shared=True) is None
    mine = [{"id": "aaaaaa", "cat": "fight", "x": 0.5, "y": 0.5, "match": "2026-12-09_002717"},
            {"id": "bbbbbb", "cat": "workbench", "x": 0.2, "y": 0.3, "label": "By the barn",
             "match": "2026-12-09_002717", "created": "2026-12-09T00:30:00"}]
    assert maps.shared_export(mine) == [{"id": "bbbbbb", "cat": "workbench", "x": 0.2, "y": 0.3, "label": "By the barn"}]


def test_clean_file_keeps_known_maps_and_drops_duplicates():
    d = {"maps": {"cemetery": [{"id": "aaaaaa", "cat": "clue", "x": 0.1, "y": 0.2},
                               {"id": "aaaaaa", "cat": "clue", "x": 0.3, "y": 0.4},
                               {"id": "bbbbbb", "cat": "nope", "x": 0.1, "y": 0.2}],
                  "moon": [{"cat": "clue", "x": 0.1, "y": 0.2}]}}
    out = maps.clean_file(d)
    assert set(out) == set(maps.MAP_IDS)
    assert [p["x"] for p in out["cemetery"]] == [0.1]
    assert maps.clean_file("garbage") == {m: [] for m in maps.MAP_IDS}


def test_shipped_shared_file_is_valid():
    raw = json.loads(maps.SHARED_FILE.read_text("utf-8"))
    shared = maps.load_shared()
    assert shared["licence"] == "CC0-1.0"
    for mid in maps.MAP_IDS:  # every shipped point survives validation unchanged
        assert shared["maps"][mid] == raw["maps"].get(mid, [])


def test_map_points_put_update_delete_and_atomic_file(tmp_path):
    path = tmp_path / "map_points.json"
    store = maps.MapPoints(path)
    assert store.put("moon", {"cat": "clue", "x": 0.1, "y": 0.1}) == {"error": "unknown map"}
    assert store.put("creek", {"cat": "clue", "x": 2, "y": 0.1}) == {"error": "bad point"}
    p = store.put("creek", {"cat": "fight", "x": 0.4, "y": 0.6, "match": "2026-12-09_002717"})["point"]
    created = p["created"]
    store.put("creek", {**p, "label": "Bridge", "created": "1999-01-01T00:00:00"})
    again = maps.MapPoints(path).maps["creek"]
    assert len(again) == 1 and again[0]["label"] == "Bridge" and again[0]["created"] == created
    assert not path.with_suffix(".tmp").exists()
    assert store.delete("creek", p["id"]) == {"ok": True}
    assert store.delete("creek", p["id"]) == {"error": "no such point"}
    assert maps.MapPoints(path).maps["creek"] == []


def test_map_image_prefers_png_and_ignores_unknown_maps(tmp_path):
    assert maps.map_image(tmp_path, "creek") is None
    (tmp_path / "creek.jpg").write_bytes(b"x")
    assert maps.map_image(tmp_path, "creek").name == "creek.jpg"
    (tmp_path / "creek.png").write_bytes(b"x")
    assert maps.map_image(tmp_path, "creek").name == "creek.png"
    (tmp_path / "moon.png").write_bytes(b"x")
    assert maps.map_image(tmp_path, "moon") is None


def test_every_category_has_a_known_group_and_a_unique_key():
    groups = {g["key"] for g in maps.GROUPS}
    keys = [c["key"] for c in maps.CATEGORIES]
    assert len(keys) == len(set(keys))
    assert all(c["group"] in groups for c in maps.CATEGORIES)
    assert maps.SHARED_CATS == set(keys) - {"fight"}
