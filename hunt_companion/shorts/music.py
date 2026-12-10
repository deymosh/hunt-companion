"""Music: tempo and first beat per track, the pick per fight, and a start on the beat."""
from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path
import numpy as np

from hunt_companion.ffmpeg import FFMPEG, NOWIN, probe_duration


MUSIC_EXT = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}

MUSIC_FEAT_VERSION = 3  # bump when music_features changes, so cached entries are recomputed

# An onset shows in the spectral flux before its sample time (the 1024-sample window sees it
# early). Measured on synthetic clicks at 75-128 BPM: 88.6 ms, std 2.6 ms (n=1024, hop=256, 11025 Hz).
ONSET_LAG = 0.0886

def _onset_envelope(x: np.ndarray, sr: int, n: int = 1024, hop: int = 256) -> tuple[np.ndarray, float]:
    """Log-spectral flux (onset strength) with the slow trend removed; returns (envelope, frames/s)."""
    frames = 1 + (len(x) - n) // hop
    S = np.empty((frames, n // 2 + 1))
    win = np.hanning(n)
    for i in range(0, frames, 4096):  # chunked to keep memory small on long tracks
        j = min(frames, i + 4096)
        idx = np.arange(n)[None, :] + hop * np.arange(i, j)[:, None]
        S[i:j] = np.log1p(100.0 * np.abs(np.fft.rfft(x[idx] * win, axis=1)))
    flux = np.clip(np.diff(S, axis=0), 0.0, None).sum(axis=1)
    flux -= np.convolve(flux, np.ones(16) / 16, "same")
    return np.clip(flux, 0.0, None), sr / hop

def _tempo_and_phase(env: np.ndarray, fps: float) -> tuple[float, float]:
    """Autocorrelation tempo weighted by a log-normal prior around 120 BPM (cuts the half/double
    errors of a plain argmax), then the beat phase that puts the most onset strength on the grid.
    On the starter pack a plain argmax gave 64.7/125/187.5 BPM where the beat grid fits 130/83/96."""
    e = env - env.mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    lags = np.arange(1, len(ac))
    bpm = 60.0 * fps / lags
    prior = np.exp(-0.5 * np.log2(bpm / 120.0) ** 2)
    score = np.where((bpm >= 50) & (bpm <= 220), ac[1:] / (ac[0] or 1.0) * prior, -np.inf)
    k = int(lags[int(np.argmax(score))])
    d = 0.0
    if k + 1 < len(ac):
        a, b, c = ac[k - 1], ac[k], ac[k + 1]
        if a - 2 * b + c:
            d = float(np.clip(0.5 * (a - c) / (a - 2 * b + c), -0.5, 0.5))
    return _refine_grid(env, fps, k + d)

def _refine_grid(env: np.ndarray, fps: float, p0: float) -> tuple[float, float]:
    """Fine search (+-3 %) for the period and phase that put the most onset strength on the grid.
    The autocorrelation period alone is off by ~0.3 %, which drifts the grid by >100 ms over a
    track, so a phase fitted to the whole track missed the first beats."""
    best = (-1.0, p0, 0.0)
    for p in np.linspace(p0 * 0.97, p0 * 1.03, 241):
        nb = int((len(env) - 2 - p) / p)
        if nb < 2:
            continue
        phases = np.arange(0.0, p, 0.25)
        idx = phases[:, None] + p * np.arange(nb)[None, :]
        i0 = idx.astype(int)
        fr = idx - i0
        s = (env[i0] * (1 - fr) + env[i0 + 1] * fr).sum(axis=1)
        j = int(np.argmax(s))
        if s[j] > best[0]:
            best = (float(s[j]), float(p), float(phases[j]))
    _, period, phase = best
    t = (phase / fps + ONSET_LAG) % (period / fps)  # envelope frame time -> onset time
    return 60.0 * fps / period, t

def music_features(track: Path, cache_path: Path) -> dict:
    """RMS loudness, tempo and first-beat offset, cached by file size+mtime in work/_music.json."""
    try:
        cache = json.loads(cache_path.read_text("utf-8"))
    except (OSError, ValueError):
        cache = {}
    st = track.stat()
    key = track.name
    hit = cache.get(key)
    if (hit and hit.get("size") == st.st_size and hit.get("mtime") == st.st_mtime
            and hit.get("v") == MUSIC_FEAT_VERSION):
        return hit
    sr = 11025
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(track), "-vn", "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, creationflags=NOWIN)
    x = np.frombuffer(r.stdout, np.float32).astype(np.float64)
    feat = {"v": MUSIC_FEAT_VERSION, "size": st.st_size, "mtime": st.st_mtime,
            "rms": 0.05, "bpm": 100.0, "beat0": 0.0}
    if len(x) > sr * 5:
        env, fps = _onset_envelope(x, sr)
        bpm, beat0 = _tempo_and_phase(env, fps)
        feat.update(rms=round(float(np.sqrt(np.mean(x ** 2))), 5), bpm=round(bpm, 1), beat0=round(beat0, 3))
    cache[key] = feat
    try:
        cache_path.write_text(json.dumps(cache, indent=1), "utf-8")
    except OSError:
        pass
    return feat

def pick_music(tracks: list[Path], feats: dict, kills: int, used: set) -> Path | None:
    """Match the track to the fight: more kills -> faster (BPM) and meatier (RMS). Avoids repeats."""
    if not tracks:
        return None
    target_bpm = 85.0 + 25.0 * max(0, kills - 1)
    rms_vals = [feats[p]["rms"] for p in tracks] or [0.05]
    lo, hi = min(rms_vals), max(rms_vals)

    def score(p: Path) -> float:
        f = feats[p]
        loud = (f["rms"] - lo) / (hi - lo) if hi > lo else 0.5
        return abs(f["bpm"] - target_bpm) / 35.0 * 0.7 + (1.0 - loud) * 0.3

    ranked = sorted(tracks, key=score)
    fresh = [p for p in ranked if p not in used] or ranked
    return fresh[0]

def beat_start(track: Path, bpm: float, length: float, beat0: float = 0.0) -> float | None:
    """Random beat (beat0 + k * period) in the first 30 s, so the music starts in time."""
    try:
        mdur = probe_duration(track)
    except Exception:
        return None
    latest = max(0.0, min(30.0, mdur - length - 2))
    period = 60.0 / max(40.0, bpm)
    beat0 = min(max(0.0, beat0), period)
    beats = int(max(0.0, latest - beat0) / period)
    return round(float(beat0 + random.randint(0, beats) * period), 3) if latest >= beat0 else 0.0
