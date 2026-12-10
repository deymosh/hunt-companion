"""Action-following horizontal crop for the "follow" layout (a 1080x1080 window that pans across
the 1920 px frame instead of the fixed centre square).

What the screen offers (no game memory, EAC-safe):
  - Hunt does NOT highlight enemies. The cyan/blue silhouettes are TEAMMATES, so they are masked out.
  - The player aims with the camera, so the crosshair (screen centre) is a strong prior: enemies are
    usually near the middle. The point of following is the moment an enemy runs wide.
  - Enemies, tracers and muzzle flashes show up as motion that is NOT explained by your own camera
    movement. Each frame pair is aligned by phase correlation (global camera shift), and what is
    still different after that is "independent motion".
  - Scenery flicker (rain, lit windows, smoke) is broad and weak; a moving body is strong. A higher
    motion threshold and a heavier centre prior keep the crop from drifting after scenery: the first
    version leaned ~100 px left on nearly every fight, because rain and light changes on the open
    side outweighed the one real mover.

Per analysed frame: residual motion inside a middle band (HUD, own weapon and teammates masked)
-> weighted centroid blended with the centre prior -> dead zone + speed limit + smoothing ->
crop x for every output frame, written as an ffmpeg sendcmd file for `crop@fol`.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np

NOWIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

W, H = 320, 180            # analysis size (1920x1080 / 6)
SCALE = 1920 / W
CROP = 1080                # crop window width in source pixels
MAX_X = 1920 - CROP        # 840: crop left edge range 0..840
FPS = 15                   # analysis rate
PRIOR = 7.0                # weight of the centre (crosshair) prior, in "fully moving columns" units
DEAD = 70                  # px (source) dead zone around the current crop centre
MAX_SPEED = 520            # px/s pan speed limit (source pixels)
SMOOTH = 0.6               # s, smoothing time constant
MOTION_T = 28              # grey levels: residual below this is rain/light flicker, not a body
TEAMMATE_DILATE = 6        # analysis px: the blue outline is thin, grow it over the body
MAX_CAM = 40               # analysis px per frame: faster camera turns are motion-blur, skip them


def decode(video: Path, ffmpeg: str) -> np.ndarray:
    r = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-vf", f"fps={FPS},scale={W}:{H}",
                        "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True,
                       creationflags=NOWIN)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, H, W, 3)


def static_mask() -> np.ndarray:
    """Where action can be: middle band, minus the HUD and the own-weapon corner."""
    m = np.zeros((H, W), bool)
    m[int(H * 0.14):int(H * 0.80), int(W * 0.08):int(W * 0.93)] = True   # compass top, health/ammo bottom
    m[int(H * 0.50):, int(W * 0.58):] = False                              # own weapon (right-hand side)
    m[int(H * 0.62):, int(W * 0.40):int(W * 0.60)] = False                 # weapon / scope bottom centre
    return m


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    step = 3
    while radius > 0:
        s = min(step, radius)
        out = (out | np.roll(out, s, 0) | np.roll(out, -s, 0)
               | np.roll(out, s, 1) | np.roll(out, -s, 1))
        radius -= s
    return out


def teammate_mask(rgb: np.ndarray) -> np.ndarray:
    """Cyan/blue teammate outlines (Hunt draws teammates with a bright blue silhouette)."""
    r, g, b = (rgb[..., i].astype(np.int16) for i in range(3))
    blue = (b > 120) & (b - r > 45) & (g - r > 10)
    if not blue.any():
        return blue
    return _dilate(blue, TEAMMATE_DILATE)  # the outline is thin, the figure inside also moves


def shift(a: np.ndarray, b: np.ndarray) -> tuple[int, int]:
    """Integer (dy, dx) that best maps frame a onto frame b (phase correlation)."""
    fa, fb = np.fft.rfft2(a), np.fft.rfft2(b)
    x = fa * np.conj(fb)
    c = np.fft.irfft2(x / (np.abs(x) + 1e-6), s=a.shape)
    dy, dx = np.unravel_index(np.argmax(c), c.shape)
    if dy > a.shape[0] // 2:
        dy -= a.shape[0]
    if dx > a.shape[1] // 2:
        dx -= a.shape[1]
    return int(dy), int(dx)


def targets(frames: np.ndarray) -> np.ndarray:
    """Desired crop-centre x (source px) per analysed frame, before smoothing."""
    gray = frames.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    base = static_mask()
    cols = (np.arange(W) + 0.5) * SCALE
    center = 960.0
    out = np.full(len(frames), center)
    win = np.hanning(H)[:, None] * np.hanning(W)[None, :]
    norm = H * 40.0  # "one fully moving column"
    for i in range(1, len(frames)):
        a, b = gray[i - 1], gray[i]
        dy, dx = shift(b * win, a * win)          # camera motion from i-1 to i
        if abs(dx) > MAX_CAM or abs(dy) > MAX_CAM:
            out[i] = np.nan                       # whip turn: no information
            continue
        prev = np.roll(np.roll(a, dy, 0), dx, 1)
        diff = np.abs(b - prev)
        m = base.copy()
        # rolled-in borders are not real pixels
        if dy > 0:
            m[:dy] = False
        elif dy < 0:
            m[dy:] = False
        if dx > 0:
            m[:, :dx] = False
        elif dx < 0:
            m[:, dx:] = False
        m &= ~teammate_mask(frames[i])
        e = np.where(m & (diff > MOTION_T), diff - MOTION_T, 0.0)
        col = e.sum(0)
        total = col.sum()
        # The prior pulls towards 960 when there is little motion; a strong compact mover wins.
        out[i] = (float((col * cols).sum()) / norm + PRIOR * center) / (total / norm + PRIOR)
    return out


def smooth(target: np.ndarray, out_fps: float, times: np.ndarray | None = None) -> np.ndarray:
    """Analysed targets -> crop-left x per output frame: gaps filled, dead zone, speed limit,
    smoothing. `times` are the merged-timeline times of every output frame (default: uniform)."""
    t_in = np.arange(len(target)) / FPS
    ok = ~np.isnan(target)
    if not ok.any():
        target = np.full(len(target), 960.0)
    else:
        target = np.interp(t_in, t_in[ok], target[ok])
    if times is None:
        n_out = max(1, int(round(len(target) / FPS * out_fps)))
        times = np.arange(n_out) / out_fps
    else:
        n_out = len(times)
    goal = np.interp(times, t_in, target)
    # centred moving average (~0.5 s) so single noisy frames don't pull
    k = max(1, int(out_fps * 0.5))
    goal = np.convolve(np.pad(goal, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    x, v = 960.0, 0.0
    dt = 1.0 / out_fps
    alpha = dt / (SMOOTH + dt)
    xs = np.empty(n_out)
    for i, g in enumerate(goal):
        err = g - x
        want = 0.0 if abs(err) < DEAD else err - np.sign(err) * DEAD
        v += alpha * (want / SMOOTH - v)
        v = float(np.clip(v, -MAX_SPEED, MAX_SPEED))
        x += v * dt
        x = float(np.clip(x, CROP / 2, 1920 - CROP / 2))
        xs[i] = x
    return np.clip(xs - CROP / 2, 0, MAX_X)


def write_sendcmd(lefts: np.ndarray, out_fps: float, path: Path, target: str = "crop@fol") -> None:
    lines = []
    last = None
    for i, x in enumerate(lefts):
        xi = int(round(x / 2) * 2)  # even offsets
        if xi != last:
            lines.append(f"{i / out_fps:.4f} {target} x {xi};")
            last = xi
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def segment_times(segs: list[tuple[float, float]], out_fps: float) -> tuple[np.ndarray, np.ndarray]:
    """Output-frame times and their merged-timeline source times for the kept segments."""
    out_t, src_t = [], []
    for a, b in segs:
        n = max(1, int(round((b - a) * out_fps)))
        out_t.extend(np.arange(n) / out_fps)
        src_t.extend(a + (np.arange(n) + 0.5) / out_fps)
    return np.array(out_t), np.array(src_t)


def build(video: Path, out: Path, ffmpeg: str, out_fps: float = 60.0,
          segs: list[tuple[float, float]] | None = None) -> dict:
    """Analyse `video` (or only the kept `segs` of it) and write the sendcmd file.
    Returns a summary for logs/info.json."""
    frames = decode(video, ffmpeg)
    tgt = targets(frames)
    # The render cuts the kept segments and resets PTS, so sample the merged-timeline targets at
    # the source time of every output frame; the sendcmd times themselves are output-timeline times.
    _, src = segment_times(segs, out_fps) if segs else (None, None)
    lefts = smooth(tgt, out_fps, src)
    write_sendcmd(lefts, out_fps, out)
    off = lefts - MAX_X / 2
    return {"frames": len(frames), "mean_offset": round(float(np.mean(off)), 1),
            "max_offset": round(float(np.max(np.abs(off))), 1),
            "off_centre_share": round(float(np.mean(np.abs(off) > 60)), 2)}
