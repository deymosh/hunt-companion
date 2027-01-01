"""Both ways to run: our own exe when setup built it, plain Python from the source when it didn't."""
import os

import pytest

from hunt_companion import paths
from hunt_companion.ffmpeg import find_tool


@pytest.fixture(autouse=True)
def a_checkout(monkeypatch, tmp_path):
    """No packaged app around, whatever the machine has."""
    monkeypatch.setattr(paths, "PACKAGED", tmp_path / "app" / "Hunt Companion.exe")
    monkeypatch.setattr(paths, "UNINSTALLER", tmp_path / "app" / "unins000.exe")


def test_the_launcher_is_used_when_it_was_built(monkeypatch, tmp_path):
    exe = tmp_path / "Hunt Companion.exe"
    exe.touch()
    monkeypatch.setattr(paths, "LAUNCHER", exe)
    assert paths.program() == exe


def test_running_from_source_needs_no_launcher(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "LAUNCHER", tmp_path / "missing.exe")
    assert paths.program() == paths.PYTHONW
    argv = paths.command("watcher", python=paths.program())
    assert argv == [str(paths.PYTHONW), "-m", "hunt_companion", "watcher"]


def test_the_packaged_app_runs_its_own_exe_and_knows_how_it_got_here():
    assert paths.kind() == "source"
    paths.PACKAGED.parent.mkdir()
    paths.PACKAGED.touch()
    assert (paths.kind(), paths.program()) == ("portable", paths.PACKAGED)
    paths.UNINSTALLER.touch()
    assert paths.kind() == "installed"


def test_ffmpeg_is_found_in_wingets_folder_whatever_its_version(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", "")
    monkeypatch.chdir(tmp_path)
    assert find_tool("ffmpeg", tmp_path) == "ffmpeg"
    for i, v in enumerate(("8.0", "9.1")):
        exe = tmp_path / "Gyan.FFmpeg_x" / f"ffmpeg-{v}-full_build" / "bin" / "ffmpeg.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        os.utime(exe, (1000 + i, 1000 + i))
    assert find_tool("ffmpeg", tmp_path) == str(exe)
