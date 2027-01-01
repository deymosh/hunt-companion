"""Audio alignment: NVIDIA clips against each other and OBS track 1 against the NVIDIA clip."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
import numpy as np

from hunt_companion.ffmpeg import FFMPEG, FFPROBE, NOWIN, run
from hunt_companion.fights.clips import Clip


OBS_SAVE_LAG = 1.0        # OBS replay ends ~this long after the NVIDIA clip ends (watcher reaction time)

OBS_SEARCH = 8.0          # +- seconds searched around that guess

OBS_MIN_CORR = 0.25       # normalised correlation needed to trust the alignment (wrong lags score <0.05)

OBS_MIN_COVER = 0.9       # OBS replay must cover this fraction of the NVIDIA clip

OBS_MIN_RMS = 1e-3        # track 1 quieter than ~-60 dBFS = app capture did not hook the game

OBS_MAX_GAIN = 16.0      # cap on the level match below (+24 dB); measured gains are ~4.5

def mix_gain(nv: np.ndarray, track: np.ndarray, offset: float, sr: int = 4000) -> float:
    """How much louder the game sits in the NVIDIA clip than in OBS track 1 (least squares over the
    aligned span), so the Tracks player can play OBS at the clip's level. NVIDIA records the whole
    mix hotter: on 6 replays game and Discord were both x4.3-4.7 (~+13 dB) in the NVIDIA clip, with
    its peaks above 0 dBFS, and the mic was absent. Clamped to [1, OBS_MAX_GAIN]."""
    k = max(int(round(offset * sr)), 0)
    g = track[k:k + len(nv)]
    y = nv[:len(g)]
    energy = float(g @ g)
    if not len(g) or energy <= 0:
        return 1.0
    return float(min(max(float(y @ g) / energy, 1.0), OBS_MAX_GAIN))

def audio_streams(p: Path) -> int:
    r = run([FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "json", str(p)])
    return len(json.loads(r.stdout).get("streams", []))

def audio_mono(p: Path, sr: int = 4000, track: int | None = None, mix_tracks: int = 0) -> np.ndarray:
    """Mono float audio. track=N picks one audio stream; mix_tracks=N sums the first N streams."""
    cmd = [FFMPEG, "-v", "error", "-i", str(p)]
    if mix_tracks > 1:
        ins = "".join(f"[0:a:{i}]" for i in range(mix_tracks))
        cmd += ["-filter_complex", f"{ins}amix=inputs={mix_tracks}:normalize=0[m]", "-map", "[m]"]
    elif track is not None:
        cmd += ["-map", f"0:a:{track}"]
    else:
        cmd += ["-vn"]
    r = subprocess.run(cmd + ["-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True,
                       check=True, creationflags=NOWIN)
    a = np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)
    return a - a.mean()

def find_offset(a: Path | np.ndarray, b: Path | np.ndarray, expected: float, search: float = 3.0,
                sr: int = 4000) -> float:
    """Start of clip B relative to clip A (seconds), via normalised audio cross-correlation."""
    a = audio_mono(a, sr) if isinstance(a, Path) else a
    b = audio_mono(b, sr) if isinstance(b, Path) else b
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    ac = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)  # ac[k] = sum a[i+k] b[i]
    ks = np.arange(max(int((expected - search) * sr), 0), min(int((expected + search) * sr), len(a) - sr) + 1)
    if not len(ks):
        return expected
    overlap = np.minimum(len(a) - ks, len(b))
    energy = np.concatenate([[0.0], np.cumsum(a * a)])[ks + overlap] - np.concatenate([[0.0], np.cumsum(a * a)])[ks]
    rho = ac[ks] / (np.sqrt(energy * float(b @ b)) + 1e-12)  # normalised correlation, no overlap bias
    return int(ks[int(np.argmax(rho))]) / sr

def obs_offset(c: Clip, sr: int = 4000) -> tuple[float, float, float, np.ndarray]:
    """Where NVIDIA clip `c` starts inside its OBS replay: (offset s, corr, share of the clip covered,
    OBS track 1 as mono). Aligns track 1 (Hunt) itself. Do NOT sum the OBS tracks: OBS's app captures
    are not sample-aligned with each other, and adding Discord/mic to the game track cancels the
    shared content (observed corr 0.7 -> 0.2 on a real replay)."""
    track = audio_mono(c.obs, sr, track=0)
    if c.own:  # picture and tracks were cut from one replay: nothing to search for
        return 0.0, 1.0, min(len(track) / sr / max(c.dur, 1e-3), 1.0), track
    nv = audio_mono(c.path, sr)
    obs_dur = len(track) / sr
    off = find_offset(track, nv, obs_dur - c.dur - OBS_SAVE_LAG, search=OBS_SEARCH, sr=sr)
    k = int(round(off * sr))
    overlap = max(min(len(track) - k, len(nv)), 0)
    a, b = track[k:k + overlap], nv[:overlap]
    rho = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12)) if overlap else 0.0
    return off, rho, overlap / max(len(nv), 1), track

def obs_game_track(c: Clip, out: Path, sr: int = 4000) -> str | None:
    """Write the OBS game-only track (track 1) aligned to NVIDIA clip `c`. Returns None on success,
    else the reason it can't be trusted (the caller then falls back to the original mix)."""
    try:
        n = audio_streams(c.obs)
        if n < 1:
            return "OBS replay has no audio"
        off, rho, cover, track = obs_offset(c, sr)
    except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
        return f"OBS replay unreadable for #{c.idx:02d} ({e})"
    if cover < OBS_MIN_COVER:
        return f"OBS replay covers only {cover:.0%} of the clip"
    if rho < OBS_MIN_CORR:
        return f"OBS game track does not match the clip (corr {rho:.2f})"
    k = int(round(off * sr))
    game = track[k:k + int(c.dur * sr)]
    rms = float(np.sqrt(np.mean(game ** 2)))
    if rms < OBS_MIN_RMS:
        return f"OBS track 1 is silent (rms {rms:.1e}) - Hunt application capture not hooked?"
    run([FFMPEG, "-v", "error", "-y", "-i", str(c.obs), "-map", "0:a:0", "-af",
         f"atrim=start={off:.4f}:duration={c.dur:.4f},asetpts=PTS-STARTPTS,apad=whole_dur={c.dur:.4f}",
         "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(out)])
    print(f"    OBS game track for #{c.idx:02d}: offset {off:.2f}s corr {rho:.2f}")
    return None

def rec_audio(path: Path, t0: float, dur: float, sr: int = 4000, track: int = 0) -> np.ndarray:
    """One audio track of a recording part, from t0 for dur seconds (mono float)."""
    r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{dur:.3f}", "-i", str(path),
                        "-map", f"0:a:{track}", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True, check=True, creationflags=NOWIN)
    a = np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)
    return a - a.mean() if len(a) else a

def lowpass(x: np.ndarray, sr: int = 4000, fc: float = 500.0) -> np.ndarray:
    """FFT low-pass. Aligning an NVIDIA clip inside a recording cut with ffmpeg -ss scored 0.14 on
    raw 4 kHz audio but 0.34 below 500 Hz at the same lag; on 6 replay alignments the lag was
    identical and corr 0.40-0.69."""
    if not len(x):
        return x
    spec = np.fft.rfft(x)
    spec[np.fft.rfftfreq(len(x), 1 / sr) > fc] = 0
    return np.fft.irfft(spec, len(x))
