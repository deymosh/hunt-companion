"""Settings loading, validation and the atomic save of config."""
import json

import pytest

from hunt_companion import config


def test_defaults_fill_missing_keys():
    cfg = config.validate({"capture": {"quality": "small"}})
    assert cfg["capture"]["quality"] == "small"
    assert cfg["capture"]["keep_days"] == config.DEFAULTS["capture"]["keep_days"]
    assert cfg["app"]["close_to_tray"] is True


def test_unknown_keys_are_kept():
    # "shorts" is a section of 0.1.0: an old file still loads, and nothing reads it
    cfg = config.validate({"shorts": {"layout": "fit"}, "capture": {"brand_new": "kept", "quality": "high"}})
    assert cfg["shorts"] == {"layout": "fit"}
    assert cfg["capture"]["brand_new"] == "kept"
    assert cfg["capture"]["quality"] == "high"


def test_non_dict_section_is_replaced_by_defaults():
    cfg = config.validate({"capture": "nonsense"})
    assert cfg["capture"] == config.DEFAULTS["capture"]


def test_out_of_range_numbers_are_clamped():
    cfg = config.validate({"capture": {"keep_days": -4, "max_gb": 1e9}})
    assert cfg["capture"]["keep_days"] == 1.0
    assert cfg["capture"]["max_gb"] == 5000.0


def test_numeric_strings_are_coerced_and_garbage_falls_back():
    cfg = config.validate({"capture": {"keep_days": "12.5", "max_gb": "nope"}})
    assert cfg["capture"]["keep_days"] == 12.5
    assert cfg["capture"]["max_gb"] == config.DEFAULTS["capture"]["max_gb"]


def test_invalid_choices_fall_back_to_defaults():
    cfg = config.validate({"capture": {"quality": "potato", "record_matches": "sometimes"}, "summary": {"mode": "psychic"}})
    assert cfg["capture"]["quality"] == "balanced"
    assert cfg["capture"]["record_matches"] == "auto"
    assert cfg["summary"]["mode"] == "auto"


@pytest.mark.parametrize("value, expected", [
    (True, True), (False, False), ("true", True), ("off", False), ("yes", True), (0, False), (1, True),
])
def test_booleans_are_coerced(value, expected):
    cfg = config.validate({"app": {"close_to_tray": value}})
    assert cfg["app"]["close_to_tray"] is expected


def test_load_missing_file_returns_defaults(tmp_path):
    assert config.load(tmp_path) == config.DEFAULTS


def test_load_broken_json_returns_defaults(tmp_path):
    (tmp_path / "config.json").write_text("{not json", "utf-8")
    assert config.load(tmp_path) == config.DEFAULTS


def test_load_json_that_is_not_an_object_returns_defaults(tmp_path):
    for text in ("[]", "null", "3"):
        (tmp_path / "config.json").write_text(text, "utf-8")
        assert config.load(tmp_path) == config.DEFAULTS


def test_save_round_trips_and_leaves_no_tmp_file(tmp_path):
    saved = config.save({"capture": {"quality": "high", "keep_days": 20.0}, "custom": {"note": "kept"}}, tmp_path)
    assert saved["capture"]["quality"] == "high"
    assert saved["capture"]["keep_days"] == 20.0
    assert saved["custom"] == {"note": "kept"}
    assert json.loads((tmp_path / "config.json").read_text("utf-8")) == saved
    assert not list(tmp_path.glob("*.tmp"))
    assert config.load(tmp_path) == saved


def test_save_merges_with_the_existing_file(tmp_path):
    config.save({"capture": {"quality": "small", "max_gb": 40.0}}, tmp_path)
    saved = config.save({"capture": {"keep_days": 9.0}}, tmp_path)
    assert saved["capture"]["quality"] == "small"
    assert saved["capture"]["max_gb"] == 40.0
    assert saved["capture"]["keep_days"] == 9.0


def test_path_uses_the_given_base(tmp_path):
    assert config.path(tmp_path) == tmp_path / "config.json"


def test_the_keep_key_is_checked_like_the_summary_key():
    cap = config.validate({"capture": {"keep_key": "ctrl+f9", "moments": "yes"}})["capture"]
    assert (cap["keep_key"], cap["moments"]) == ("Ctrl+F9", True)
    assert config.validate({"capture": {"keep_key": "K"}})["capture"]["keep_key"] == "F8"  # would eat every K
    assert config.validate({"capture": {"keep_key": ""}})["capture"]["keep_key"] == ""


def test_moments_is_off_by_default():
    assert config.DEFAULTS["capture"]["moments"] is False
