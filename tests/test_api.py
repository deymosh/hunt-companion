"""The app's API class without its server, window or a real recording."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from hunt_companion.app import api
from hunt_companion.app.api import App


def test_the_tracks_of_a_clip_are_aligned_once_for_all_who_ask(tmp_path, monkeypatch):
    """The page asks for three tracks and the level at once; the alignment is worked out one time."""
    stem = "Hunt  Showdown 2026.12.08 - 21.22.53.36.Has matado a un cazador.DVR"
    (tmp_path / f"{stem}.mp4").touch()
    a = App.__new__(App)
    a.cache, a.raw, a.gen_lock, a.gen_locks = tmp_path / "cache", tmp_path, threading.Lock(), {}
    runs = []

    def align(c):
        runs.append(c)
        time.sleep(0.05)
        return 1.5, 0.9, 1.0, np.ones(10)
    monkeypatch.setattr(api.hs, "probe_duration", lambda p: 25.0)
    monkeypatch.setattr(api.hs, "obs_offset", align)
    monkeypatch.setattr(api.hs, "audio_mono", lambda p: np.ones(10))
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda _: a.obs_clip_info(stem, tmp_path / "x.obs.mkv"), range(4)))
    assert len(runs) == 1
    assert all(g == got[0] and g["offset"] == 1.5 for g in got)
