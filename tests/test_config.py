"""Settings loading, validation and the atomic save of config."""
import json

import pytest

from hunt_companion import config


def test_defaults_fill_missing_keys():
    cfg = config.validate({"shorts": {"layout": "square"}})
    assert cfg["shorts"]["layout"] == "square"
    assert cfg["shorts"]["pre_roll"] == config.DEFAULTS["shorts"]["pre_roll"]
    assert cfg["watcher"]["render_when"] == "manual"
    assert cfg["app"]["close_to_tray"] is True


def test_unknown_keys_are_kept():
    cfg = config.validate({"future_section": {"x": 1}, "shorts": {"brand_new": "kept", "layout": "fit"}})
    assert cfg["future_section"] == {"x": 1}
    assert cfg["shorts"]["brand_new"] == "kept"
    assert cfg["shorts"]["layout"] == "fit"


def test_non_dict_section_is_replaced_by_defaults():
    cfg = config.validate({"shorts": "nonsense"})
    assert cfg["shorts"] == config.DEFAULTS["shorts"]


def test_out_of_range_numbers_are_clamped():
    cfg = config.validate({"shorts": {"music_vol": 3.5, "pre_roll": 0.0, "post_roll": 99.0},
                              "capture": {"keep_days": -4, "max_gb": 1e9},
                              "watcher": {"settle": 1.0}})
    assert cfg["shorts"]["music_vol"] == 1.0
    assert cfg["shorts"]["pre_roll"] == 3.0
    assert cfg["shorts"]["post_roll"] == 10.0
    assert cfg["capture"]["keep_days"] == 1.0
    assert cfg["capture"]["max_gb"] == 5000.0
    assert cfg["watcher"]["settle"] == 10.0


def test_numeric_strings_are_coerced_and_garbage_falls_back():
    cfg = config.validate({"shorts": {"music_vol": "0.5", "pre_roll": "nope"}})
    assert cfg["shorts"]["music_vol"] == 0.5
    assert cfg["shorts"]["pre_roll"] == config.DEFAULTS["shorts"]["pre_roll"]


def test_invalid_choices_fall_back_to_defaults():
    cfg = config.validate({"shorts": {"layout": "circular", "audio": "turbo"},
                              "watcher": {"render_when": "whenever"},
                              "capture": {"quality": "potato"}})
    assert cfg["shorts"]["layout"] == "follow"
    assert cfg["shorts"]["audio"] == "auto"
    assert cfg["watcher"]["render_when"] == "manual"
    assert cfg["capture"]["quality"] == "balanced"


def test_old_demucs_audio_value_falls_back_to_auto():
    cfg = config.validate({"shorts": {"audio": "demucs", "layout": "square", "overlay": "off"}})
    assert cfg["shorts"]["audio"] == "auto"
    assert cfg["shorts"]["layout"] == "square"      # the other settings are kept as they were
    assert cfg["shorts"]["overlay"] == "off"


@pytest.mark.parametrize("mode", ["auto", "music", "keep"])
def test_audio_modes_are_valid(mode):
    assert config.validate({"shorts": {"audio": mode}})["shorts"]["audio"] == mode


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
    saved = config.save({"shorts": {"layout": "square", "pre_roll": 20.0},
                            "custom": {"note": "kept"}}, tmp_path)
    assert saved["shorts"]["layout"] == "square"
    assert saved["shorts"]["pre_roll"] == 20.0
    assert saved["custom"] == {"note": "kept"}
    assert json.loads((tmp_path / "config.json").read_text("utf-8")) == saved
    assert not list(tmp_path.glob("*.tmp"))

    loaded = config.load(tmp_path)
    assert loaded == saved


def test_save_merges_with_the_existing_file(tmp_path):
    config.save({"shorts": {"layout": "fit", "music_vol": 0.9}}, tmp_path)
    saved = config.save({"shorts": {"pre_roll": 9.0}}, tmp_path)
    assert saved["shorts"]["layout"] == "fit"
    assert saved["shorts"]["music_vol"] == 0.9
    assert saved["shorts"]["pre_roll"] == 9.0


def test_path_uses_the_given_base(tmp_path):
    assert config.path(tmp_path) == tmp_path / "config.json"
