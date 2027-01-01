"""Starting with Windows, in a temporary Startup folder with a fake Windows switch."""
import pytest

from hunt_companion import config
from hunt_companion.app import startup


@pytest.fixture
def windows(monkeypatch, tmp_path):
    """The Startup folder, and the names Windows has switched off."""
    d = tmp_path / "Startup"
    d.mkdir()
    off: set[str] = set()
    monkeypatch.setattr(startup, "folder", lambda: d)
    monkeypatch.setattr(startup, "switched_off", lambda name: name in off)
    monkeypatch.setattr(startup, "_forget_switch", off.discard)
    monkeypatch.setattr(startup, "_write_shortcut", lambda: (d / startup.NAME).touch())
    return d, off


def files(d):
    return sorted(p.name for p in d.iterdir())


def test_is_off_reads_windows_switch():
    assert startup.is_off(bytes([3] + [0] * 11))
    assert startup.is_off(bytes([1] + [0] * 11))
    assert not startup.is_off(bytes([2] + [0] * 11))
    assert not startup.is_off(None)


def test_a_new_install_starts_with_windows(windows, tmp_path):
    assert startup.setup(tmp_path) is True
    assert files(windows[0]) == [startup.NAME]


def test_setup_replaces_the_watcher_only_entry(windows, tmp_path):
    d, _ = windows
    (d / startup.WATCHER_ONLY).touch()
    assert startup.setup(tmp_path) is True
    assert files(d) == [startup.NAME]


def test_an_old_entry_switched_off_in_windows_stays_off(windows, tmp_path):
    d, off = windows
    (d / startup.WATCHER_ONLY).touch()
    off.add(startup.WATCHER_ONLY)
    assert startup.setup(tmp_path) is False
    assert files(d) == []
    assert config.load(tmp_path)["app"]["start_at_logon"] is False
    assert startup.setup(tmp_path) is False  # and on the next run


def test_setup_does_not_undo_windows_switch_but_settings_does(windows, tmp_path):
    d, off = windows
    startup.setup(tmp_path)
    off.add(startup.NAME)
    assert startup.setup(tmp_path) is False
    assert startup.enabled() is False
    startup.set_enabled(True)
    assert startup.enabled() is True
    startup.set_enabled(False)
    assert files(d) == []
