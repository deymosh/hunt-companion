"""Both ways to run: our own exe when setup built it, plain Python from the source when it didn't."""
from hunt_companion import paths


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
