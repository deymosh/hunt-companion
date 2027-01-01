"""Watcher rules that touch files, run on a stand-in object (no OBS, no threads)."""
import json
import logging
import queue
import subprocess
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from hunt_companion import fights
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
    save = SimpleNamespace(requested=time.time(), prev=None, stems=["stem"], path=replay, size=10, since=0.0,
                           own=False)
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
                        set_counter=lambda on: shown.append(on), cap={"keep_key": ""}, moments=False)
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
                        set_counter=lambda on: None, cap={"keep_key": ""}, moments=False)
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


# ---- our own clips from the replay buffer (capture.moments) ----

T0 = datetime(2026, 12, 14, 20, 10, 0)


class FakeObs:
    def __init__(self, active=True):
        self.active, self.sent = active, []

    def send(self, req, raw=True):
        self.sent.append(req)
        return {"GetReplayBufferStatus": {"outputActive": self.active},
                "GetLastReplayBufferReplay": {"savedReplayPath": "old.mkv"}}.get(req, {})


class Moments(SimpleNamespace):
    save_moment = Watcher.save_moment
    poll_moments = Watcher.poll_moments
    on_death = Watcher.on_death
    on_keep_key = Watcher.on_keep_key

    def __init__(self, active=True, **kw):
        ws = FakeObs(active)
        super().__init__(**{"saves": [], "own_idx": 0, "deaths_due": [], "moments": True, "counted": [],
                            "notes": [], "ws": ws, "client": lambda: ws, **kw})

    def count(self, what):
        self.counted.append(what)

    def show(self, text, kind="info", sub=None):
        self.notes.append(kind)


def own(w):
    return Watcher.moments.fget(SimpleNamespace(**{"cap": {"moments": True}, "no_obs": False, "highlights_ok": False, **w}))


def test_moments_need_obs_and_no_highlights():
    assert own({})
    assert not own({"cap": {"moments": False}})
    assert not own({"no_obs": True})
    assert not own({"highlights_ok": True})  # NVIDIA already makes a clip of each death
    assert not own({"highlights_ok": None})


def test_auto_records_whole_matches_only_when_nothing_makes_clips():
    rec = lambda mode, ok, moments: Watcher.record_matches.fget(
        SimpleNamespace(cap={"record_matches": mode}, highlights_ok=ok, moments=moments))
    assert rec("auto", False, False)
    assert not rec("auto", False, True)
    assert not rec("auto", True, False)
    assert rec("on", False, True)


def test_a_death_is_saved_once_its_aftermath_is_in_the_buffer():
    w = Moments()
    w.on_death(datetime.now())
    w.poll_moments()
    assert w.saves == [] and w.counted == ["deaths"]
    w.deaths_due = [datetime.now() - timedelta(seconds=5)]
    w.poll_moments()
    assert w.deaths_due == [] and "SaveReplayBuffer" in w.ws.sent
    (stem,) = w.saves[0].stems
    c = fights.clip_from_name(watcher.Path(stem + ".mp4"))
    assert w.saves[0].own and c.own and not c.kill and not c.kept


def test_closing_hunt_saves_the_death_without_waiting():
    w = Moments()
    w.on_death(datetime.now())
    w.poll_moments(force=True)
    assert len(w.saves) == 1


def test_a_death_read_late_gets_no_clip():
    w = Moments()
    w.on_death(datetime.now() - timedelta(minutes=5))
    assert w.deaths_due == [] and w.counted == ["deaths"]


def test_a_key_press_during_a_save_shares_its_replay():
    w = Moments()
    w.save_moment(T0, kill=False)
    w.on_keep_key()
    assert w.ws.sent.count("SaveReplayBuffer") == 1
    assert len(w.saves) == 1 and len(set(w.saves[0].stems)) == 2
    assert w.counted == ["kills"]


def test_the_keep_key_says_when_nothing_was_saved():
    w = Moments(active=False)
    w.on_keep_key()
    assert w.saves == [] and w.counted == [] and w.notes == ["warn"]


class FakeKey:
    def __init__(self):
        self.current = None

    def set(self, spec):
        self.current = spec
        return True


@pytest.mark.parametrize("in_match, moments, held, use", [
    (True, True, "F9", "keep"), (True, False, None, "keep"),
    (False, True, "F8", "summary"), (False, False, "F8", "summary")])
def test_the_key_held_follows_the_match(in_match, moments, held, use):
    w = SimpleNamespace(sum_cfg={"hotkey": "F8"}, cap={"keep_key": "F9"}, moments=moments, game_on=True,
                        in_match=in_match, live=None, hk=FakeKey(), hk_failed=None, hk_use=None, keys=queue.SimpleQueue())
    Watcher.sync_hotkey(w)
    assert (w.hk.current, w.hk_use) == (held, use)


def test_obs_cost_is_the_difference_over_the_match():
    a = {"renderTotalFrames": 1000, "renderSkippedFrames": 10, "outputTotalFrames": 1000, "outputSkippedFrames": 0}
    b = {"renderTotalFrames": 11000, "renderSkippedFrames": 110, "outputTotalFrames": 11000, "outputSkippedFrames": 5,
         "averageFrameRenderTime": 1.26, "cpuUsage": 0.5}
    assert watcher.obs_cost(a, b) == ("drawn late 100 of 10000 (1.00%), dropped by the encoder 5 of 10000 (0.05%), "
                                      "1.3 ms a frame, 0.5 % CPU")
    assert "no frames" in watcher.obs_cost(b, a)  # OBS restarted: its counters began again


def has_ffmpeg():
    try:
        return subprocess.run([watcher.FFMPEG, "-version"], capture_output=True).returncode == 0
    except OSError:
        return False


@pytest.mark.skipif(not has_ffmpeg(), reason="needs ffmpeg")
def test_make_clip_keeps_the_picture_and_the_three_tracks(tmp_path):
    """A generated 2 s replay with three different tones: nothing is played."""
    replay = tmp_path / "Replay.mkv"
    subprocess.run([watcher.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc=s=128x72:r=30:d=2",
                    *(x for f in (300, 500, 700) for x in ("-f", "lavfi", "-i", f"sine=f={f}:d=2")),
                    "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c:v", "mpeg4", "-c:a", "aac", str(replay)], check=True)
    clip, tracks = tmp_path / "clip.mp4", tmp_path / "clip.obs.mkv"
    watcher.make_clip(replay, clip, tracks)

    def kinds(p):
        r = subprocess.run([fights.FFPROBE, "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(p)],
                           capture_output=True, text=True, check=True)
        return [s["codec_type"] for s in json.loads(r.stdout)["streams"]]
    assert kinds(clip) == ["video", "audio"]
    assert kinds(tracks) == ["audio"] * 3
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Replay.mkv", "clip.mp4", "clip.obs.mkv"]


def test_make_clip_leaves_nothing_behind_when_it_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "audio_streams", lambda p: 3)
    monkeypatch.setattr(watcher.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stderr="bad file"))
    with pytest.raises(RuntimeError, match="bad file"):
        watcher.make_clip(tmp_path / "r.mkv", tmp_path / "clip.mp4", tmp_path / "clip.obs.mkv")
    assert list(tmp_path.iterdir()) == []
