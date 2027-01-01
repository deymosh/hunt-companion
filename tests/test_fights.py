"""Pure logic in hunt_companion.fights: NVIDIA clip names, finding a fight, offset alignment, FFT low-pass
and how small a shared clip gets.

Importing the package needs no ffmpeg. No audio files are opened and nothing is played: every
signal here is generated with numpy.
"""
import fnmatch
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from hunt_companion import fights as hs
from hunt_companion.fights import align, clips, cuts, export, merge


KILL_NAME = "Hunt  Showdown 2026.12.08 - 21.22.53.36.Has matado a un cazador.DVR.mp4"
DEATH_NAME = "Hunt  Showdown 2026.12.08 - 22.37.54.45.Has muerto.DVR.mp4"


def test_name_re_parses_kill_clip():
    m = hs.NAME_RE.search(KILL_NAME)
    assert m is not None
    assert m.groups()[:7] == ("2026", "12", "08", "21", "22", "53", "36")
    assert m.group(8) == "Has matado a un cazador"


def test_name_re_parses_death_clip():
    m = hs.NAME_RE.search(DEATH_NAME)
    assert m is not None
    assert m.groups()[:7] == ("2026", "12", "08", "22", "37", "54", "45")
    assert m.group(8) == "Has muerto"


def test_timestamp_seconds_are_not_the_clip_number():
    """The glob pitfall: `*.37.*` also matches the 22:37:54 stamp; the clip number is the 7th group."""
    m = hs.NAME_RE.search(DEATH_NAME)
    assert m.group(7) == "45"
    assert m.group(7) != "37"
    assert fnmatch.fnmatch(DEATH_NAME, "*.37.*")  # what must never be used to select clips


def test_name_re_is_case_insensitive_for_the_suffix():
    m = hs.NAME_RE.search(KILL_NAME[:-4] + ".dvr.MP4")
    assert m is not None
    assert m.group(7) == "36"


@pytest.mark.parametrize("name", [
    "Hunt  Showdown 2026.12.08 - 21.22.53.36.Has muerto.mp4",  # not a .DVR.mp4 name
    "Hunt  Showdown 2026.12.08 - 21.22.53.36.Has muerto.DVR.mkv",
    "Hunt  Showdown 2026.12.08 21.22.53.36.Has muerto.DVR.mp4",  # missing " - "
    "Hunt  Showdown 2026.12.08 - 21.22.53.Has muerto.DVR.mp4",   # missing clip number
    "notes.txt",
])
def test_name_re_rejects_other_names(name):
    assert hs.NAME_RE.search(name) is None


def test_find_offset_recovers_a_known_shift():
    sr = 4000
    rng = np.random.default_rng(1234)
    a = rng.standard_normal(sr * 8)
    lag = int(2.25 * sr)  # clip B starts 2.25 s into clip A
    b = a[lag:lag + sr * 4]
    assert hs.find_offset(a, b, expected=2.3, search=0.3, sr=sr) == pytest.approx(2.25, abs=1 / sr)


def test_find_offset_returns_expected_when_the_search_window_is_empty():
    a = np.zeros(4000)
    assert hs.find_offset(a, a, expected=-5.0, search=0.1) == -5.0


def test_lowpass_removes_high_tone_and_keeps_low_one():
    sr, n = 4000, 8000
    t = np.arange(n) / sr
    x = np.sin(2 * np.pi * 200 * t) + 0.5 * np.sin(2 * np.pi * 1500 * t)
    y = hs.lowpass(x, sr, fc=500.0)

    def amp(sig, freq):
        return np.abs(np.fft.rfft(sig))[int(round(freq * n / sr))] * 2 / n

    assert amp(y, 200) == pytest.approx(1.0, abs=0.05)
    assert amp(y, 1500) < 0.01
    assert len(y) == len(x)


def test_lowpass_passes_an_empty_signal_through():
    x = np.array([], dtype=float)
    assert hs.lowpass(x, 4000, 500.0) is x


def test_mix_gain_recovers_the_nvidia_level():
    rng = np.random.default_rng(7)
    track = rng.standard_normal(4000 * 12) * 0.02          # OBS game track
    off = 3.0
    game = track[int(off * 4000):int(off * 4000) + 4000 * 6]
    nv = 4.5 * game + rng.standard_normal(len(game)) * 0.01  # NVIDIA mix: hotter game + other sound
    assert hs.mix_gain(nv, track, off) == pytest.approx(4.5, rel=0.03)


def test_mix_gain_is_clamped():
    track = np.ones(4000) * 0.001
    from hunt_companion.fights.align import OBS_MAX_GAIN
    assert hs.mix_gain(np.ones(4000), track, 0.0) == OBS_MAX_GAIN
    assert hs.mix_gain(np.ones(4000) * 0.0001, track, 0.0) == 1.0
    assert hs.mix_gain(np.ones(10), np.zeros(10), 0.0) == 1.0


def test_build_timeline_closes_a_gap_between_clips(monkeypatch):
    """A clip that starts after the previous one ends is appended straight after it (ffmpeg trims
    from 0), so offsets, pieces and events use the clamped position, not the gapped one."""

    t0 = datetime(2026, 12, 8, 21, 22, 53)
    a = hs.Clip(Path("a.mp4"), t0, 1, True, dur=20.0)
    b = hs.Clip(Path("b.mp4"), t0 + timedelta(seconds=60), 2, True, dur=20.0)
    # No files are read: the cross-correlation would put B 60 s after A.
    monkeypatch.setattr(merge, "find_offset", lambda x, y, expected, **kw: expected)
    g = hs.Group([a, b])
    merge.build_timeline(g)

    assert g.offsets == [0.0, 20.0]
    assert g.pieces == [(a.path, 0.0, 20.0), (b.path, 0.0, 20.0)]
    assert g.events == [(15.0, True), (35.0, True)]


@pytest.mark.parametrize("seconds, height, fps", [(8, 1080, 60), (17.5, 720, 60), (37, 720, 30), (120, 540, 30)])
def test_a_longer_clip_gets_fewer_pixels(seconds, height, fps):
    kbps, h, f = export.plan(seconds)
    assert (h, f) == (height, fps)
    assert (kbps + export.AUDIO_KBPS) * 1000 / 8 * seconds <= export.TARGET < export.LIMIT


def test_find_fight_measures_only_its_own_clips(tmp_path, monkeypatch):
    for name in (KILL_NAME, DEATH_NAME):
        (tmp_path / name).touch()
    (tmp_path / "obs").mkdir()
    (tmp_path / "obs" / f"{KILL_NAME[:-4]}.obs.mkv").touch()
    measured = []
    monkeypatch.setattr(clips, "probe_duration", lambda p: measured.append(p.name) or 25.0)
    g = clips.find_fight(tmp_path, "2026-12-08_212253_kill", [])
    assert measured == [KILL_NAME]
    assert [(c.idx, c.kill, c.dur, c.obs is not None) for c in g.clips] == [(36, True, 25.0, True)]
    assert clips.find_fight(tmp_path, "2026-12-08_212253_death", []) is None


def test_our_own_clip_names_read_like_nvidias():
    t = datetime(2026, 12, 8, 21, 22, 53)
    kill, death = (hs.clip_from_name(Path(hs.obs_clip_name(t, 3, k))) for k in (True, False))
    assert (kill.time, kill.idx, kill.kill, kill.own, kill.kept) == (t, 3, True, True, True)
    assert (death.time, death.idx, death.kill, death.own, death.kept) == (t, 3, False, True, False)
    assert not hs.clip_from_name(Path(KILL_NAME)).own


def test_a_kept_clip_is_shown_whole():
    """The keep key doesn't say when the kill was, so nothing before the last event is cut away."""
    t = datetime(2026, 12, 8, 21, 22, 53)
    g = hs.Group([hs.Clip(Path(hs.obs_clip_name(t, 1, True)), t, 1, True, dur=45.0, own=True)])
    merge.build_timeline(g)
    assert g.whole == [(0.0, 45.0)]
    assert g.events == [(40.0, False)]  # no kill time to protect from the death-screen cut
    g.events = [(40.0, True)]
    assert cuts.keep_segments(g, 44.8, [(30.0, 33.0)]) == [(0.0, 30.0), (33.0, 44.8)]


def test_the_tracks_of_our_own_clip_start_with_its_picture(monkeypatch):
    monkeypatch.setattr(align, "audio_mono", lambda p, sr, track=None: np.ones(sr * 45))
    c = hs.Clip(Path("a.mp4"), datetime(2026, 12, 8), 1, True, dur=45.0, obs=Path("a.obs.mkv"), own=True)
    off, corr, cover, _ = hs.obs_offset(c)
    assert (off, corr, cover) == (0.0, 1.0, 1.0)


def test_game_log_does_not_relabel_our_own_clips():
    from hunt_companion.gamelog import Match
    t = datetime(2026, 12, 8, 21, 22, 53)
    m = Match(t - timedelta(minutes=9), "creek", t + timedelta(minutes=9), [t])
    own = [hs.clip_from_name(Path(hs.obs_clip_name(t, 1, k))) for k in (True, False)]
    hs.mark_deaths(own, [m])
    assert [c.kill for c in own] == [True, False]
