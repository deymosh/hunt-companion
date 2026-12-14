"""Watcher rules that touch files or decide renders, run on a stand-in object (no OBS, no threads)."""
import logging
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from hunt_companion.capture import obs, watcher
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
    w = SimpleNamespace(rendering=lambda: False, copies=[], saves=[], to_render={1},
                        last_activity=0.0, settle=0.0, render_when="manual", game_on=False)
    assert Watcher.maybe_render(w) is False
    assert not w.to_render


class Stand(SimpleNamespace):
    run_step = Watcher.run_step
    step_failed = Watcher.step_failed


def test_run_step_logs_a_failure_and_returns_none(caplog):
    w = Stand(step_errors={})
    with caplog.at_level(logging.ERROR, logger="watcher"):
        assert w.run_step("scan", lambda: 1 / 0) is None
        assert w.run_step("scan", lambda: 42) == 42
    assert [r.getMessage() for r in caplog.records] == ["scan: division by zero"]


class FakeClock:
    def __init__(self, *values):
        self.values = list(values)

    def time(self):
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def test_repeated_step_failures_log_once_a_minute(monkeypatch, caplog):
    monkeypatch.setattr(watcher, "time", FakeClock(1000.0, 1030.0, 1061.0))
    w = Stand(step_errors={})
    with caplog.at_level(logging.ERROR, logger="watcher"):
        for _ in range(3):
            w.step_failed("poll_saves", OSError("file is locked"))
    assert len(caplog.records) == 2


def test_a_failed_obs_store_leaves_the_save_pending(tmp_path):
    replay = tmp_path / "Replay.mkv"
    replay.write_bytes(b"x" * 10)
    save = SimpleNamespace(requested=time.time(), prev=None, stems=["stem"], path=replay, size=10, since=0.0)
    w = SimpleNamespace(saves=[save],
                        store_obs=lambda *a, **k: (_ for _ in ()).throw(OSError("locked")))
    with pytest.raises(OSError):
        Watcher.poll_saves(w)
    assert w.saves == [save]


def test_match_state_is_recovered_without_a_hotkey(monkeypatch, tmp_path):
    start = datetime(2026, 12, 14, 20, 0, 0)
    deaths = [datetime(2026, 12, 14, 20, 10, 0)]
    match = SimpleNamespace(start=start, end=None, death_screens=deaths)
    live = SimpleNamespace(path=tmp_path / "Game.log")
    monkeypatch.setattr(watcher.gamelog, "parse_file", lambda p: [match])
    shown = []
    w = SimpleNamespace(sum_cfg={"hotkey": ""}, game_on=True, in_match=None, live=live,
                        match_start=None, death_times=[], hk=None, hk_failed=None,
                        set_counter=lambda on: shown.append(on))
    Watcher.sync_hotkey(w)
    assert w.in_match is True
    assert w.match_start == start
    assert w.death_times == deaths
    assert shown == [True]


def test_match_state_is_out_of_match_when_the_last_match_ended(monkeypatch, tmp_path):
    match = SimpleNamespace(start=datetime(2026, 12, 14, 20, 0, 0),
                            end=datetime(2026, 12, 14, 20, 20, 0), death_screens=[])
    live = SimpleNamespace(path=tmp_path / "Game.log")
    monkeypatch.setattr(watcher.gamelog, "parse_file", lambda p: [match])
    w = SimpleNamespace(sum_cfg={"hotkey": ""}, game_on=True, in_match=None, live=live,
                        match_start=None, death_times=[], hk=None, hk_failed=None,
                        set_counter=lambda on: None)
    Watcher.sync_hotkey(w)
    assert w.in_match is False


class ClosedStdin:
    def write(self, b):
        raise ValueError("I/O operation on closed file")

    def flush(self):
        pass


def test_send_ignores_a_stdin_closed_by_close_overlay():
    w = SimpleNamespace(overlay=SimpleNamespace(poll=lambda: None, stdin=ClosedStdin()))
    Watcher.send(w, {"text": "hi"})
    assert w.overlay is None


def test_ws_settings_falls_back_to_empty_on_a_bad_file(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    monkeypatch.setattr(obs, "WS_CFG", cfg)
    assert obs.ws_settings() == {}
    cfg.write_text("{not json", "utf-8")
    assert obs.ws_settings() == {}
    cfg.write_text('["not", "an", "object"]', "utf-8")
    assert obs.ws_settings() == {}
    cfg.write_text('{"server_enabled": true}', "utf-8")
    assert obs.ws_settings() == {"server_enabled": True}
