"""The two roots (media, app) and the flat --base layout."""
from pathlib import Path

from hunt_companion import appdirs, config


def test_default_roots_are_split(tmp_path):
    media, app = tmp_path / "Videos" / "Hunt Clips", tmp_path / "Local" / "HuntCompanion"
    d = appdirs.resolve(None, media, app)
    assert (d.raw, d.shorts, d.music) == (media / "raw", media / "shorts", media / "music")
    assert d.config == app / "config.json"
    assert (d.data, d.work, d.models, d.training, d.logs) == (
        app / "data", app / "work", app / "models", app / "training", app / "logs")
    assert d.app_cache == app / "work" / "_app"
    assert not d.explicit and d.base is None and d.base_args() == []


def test_explicit_base_holds_both_parts(tmp_path):
    d = appdirs.resolve(tmp_path)
    assert d.media == d.app == tmp_path
    assert d.raw == tmp_path / "raw" and d.config == tmp_path / "config.json"
    assert d.work == tmp_path / "work" and d.logs == tmp_path / "logs"
    assert d.base == tmp_path
    assert d.base_args() == ["--base", str(tmp_path)]  # child processes get the same root


def test_child_resolves_the_same_roots(tmp_path):
    parent = appdirs.resolve(tmp_path)
    child = appdirs.resolve(Path(parent.base_args()[1]))
    assert child == parent


def test_config_follows_the_app_root(tmp_path):
    assert config.path(tmp_path) == appdirs.resolve(tmp_path).config
    assert config.path(None) == appdirs.APP_ROOT / "config.json"


def test_media_root_is_in_videos():
    assert appdirs.MEDIA_ROOT.name == "Hunt Clips"
    assert appdirs.MEDIA_ROOT.parent == appdirs.videos_dir()
    assert appdirs.APP_ROOT.name == "HuntCompanion"
