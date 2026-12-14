"""Pure logic in hunt_companion.shorts: NVIDIA clip names, offset alignment, FFT low-pass and beat detection.

Importing the package needs no ffmpeg. No audio files are opened and nothing is played: every
signal here is generated with numpy.
"""
import numpy as np
import pytest

from hunt_companion import shorts as hs
from hunt_companion.shorts import music

import fnmatch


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


def _click_track(bpm: float, offset: float = 0.3, seconds: float = 12.0, sr: int = 11025):
    """Decaying noise bursts on a strict beat grid; no file, no output."""
    rng = np.random.default_rng(7)
    x = np.zeros(int(seconds * sr))
    period = 60.0 / bpm
    burst = int(0.03 * sr)
    env = np.exp(-np.arange(burst) / (0.006 * sr))
    k = 0
    while (t0 := offset + k * period) + burst / sr < seconds:
        i = int(round(t0 * sr))
        x[i:i + burst] += rng.standard_normal(burst) * env
        k += 1
    return x


@pytest.mark.parametrize("bpm", [90.0, 128.0])
def test_onset_envelope_and_tempo_phase(bpm):
    sr = 11025
    x = _click_track(bpm, offset=0.3)
    env, fps = music._onset_envelope(x, sr)
    assert fps == pytest.approx(sr / 256)
    assert env.ndim == 1 and len(env) > 0
    assert env.max() > 0

    got_bpm, phase = music._tempo_and_phase(env, fps)
    assert got_bpm == pytest.approx(bpm, rel=0.02)

    # The returned phase is the first beat's sample time (the detector's onset lag is corrected).
    period = 60.0 / got_bpm
    delta = (phase - 0.3) % period
    delta = min(delta, period - delta)
    assert delta < 0.015


def test_mix_gain_recovers_the_nvidia_level():
    rng = np.random.default_rng(7)
    track = rng.standard_normal(4000 * 12) * 0.02          # OBS game track
    off = 3.0
    game = track[int(off * 4000):int(off * 4000) + 4000 * 6]
    nv = 4.5 * game + rng.standard_normal(len(game)) * 0.01  # NVIDIA mix: hotter game + other sound
    assert hs.mix_gain(nv, track, off) == pytest.approx(4.5, rel=0.03)


def test_mix_gain_is_clamped():
    track = np.ones(4000) * 0.001
    from hunt_companion.shorts.align import OBS_MAX_GAIN
    assert hs.mix_gain(np.ones(4000), track, 0.0) == OBS_MAX_GAIN
    assert hs.mix_gain(np.ones(4000) * 0.0001, track, 0.0) == 1.0
    assert hs.mix_gain(np.ones(10), np.zeros(10), 0.0) == 1.0


@pytest.mark.parametrize("mode, clean, has_music, expected", [
    ("keep", True, True, "mix"),
    ("keep", True, False, "mix"),
    ("keep", False, False, "mix"),
    ("music", True, True, "music"),
    ("music", False, True, "music"),
    ("music", True, False, None),
    ("music", False, False, None),
    ("auto", True, True, "obs"),
    ("auto", True, False, "obs"),
    ("auto", False, True, "mix"),
    ("auto", False, False, "mix"),
])
def test_audio_source(mode, clean, has_music, expected):
    assert hs.audio_source(mode, clean, has_music) == expected


def test_build_timeline_closes_a_gap_between_clips(monkeypatch):
    """A clip that starts after the previous one ends is appended straight after it (ffmpeg trims
    from 0), so offsets, pieces and events use the clamped position, not the gapped one."""
    from datetime import datetime, timedelta
    from pathlib import Path
    from hunt_companion.shorts import merge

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
