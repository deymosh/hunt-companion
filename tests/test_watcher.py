"""Watcher rules that touch files or decide renders, run on a stand-in object (no OBS, no threads)."""
from types import SimpleNamespace

from hunt_companion.capture.watcher import Watcher

NAME = "Hunt  Showdown 2026.12.08 - 21.22.53.36.Has matado a un cazador.DVR.mp4"


def setup(tmp_path, remove, raw_bytes=b"x" * 100, src_bytes=b"x" * 100):
    nvidia, raw = tmp_path / "nvidia", tmp_path / "raw"
    nvidia.mkdir()
    raw.mkdir()
    src = nvidia / NAME
    src.write_bytes(src_bytes)
    if raw_bytes is not None:
        (raw / NAME).write_bytes(raw_bytes)
    return SimpleNamespace(cfg={"remove_nvidia_original": remove}, raw=raw), src


def test_original_removed_when_raw_holds_the_same_size(tmp_path):
    w, src = setup(tmp_path, remove=True)
    Watcher.remove_original(w, src)
    assert not src.exists()
    assert (w.raw / NAME).exists()


def test_original_kept_when_the_option_is_off(tmp_path):
    w, src = setup(tmp_path, remove=False)
    Watcher.remove_original(w, src)
    assert src.exists()


def test_original_kept_without_a_copy_in_raw(tmp_path):
    w, src = setup(tmp_path, remove=True, raw_bytes=None)
    Watcher.remove_original(w, src)
    assert src.exists()


def test_original_kept_when_the_copy_differs_in_size(tmp_path):
    w, src = setup(tmp_path, remove=True, raw_bytes=b"x" * 99)
    Watcher.remove_original(w, src)
    assert src.exists()


def test_manual_mode_never_starts_a_render():
    w = SimpleNamespace(rendering=lambda: False, copies=[], saves=[], to_render={1}, deferred={2},
                        last_activity=0.0, settle=0.0, render_when="manual", game_on=False)
    assert Watcher.maybe_render(w) is False
    assert not w.to_render and not w.deferred
