"""What to keep: death-screen runs (confirmed with Game.log), the black tail, and the kept segments."""
from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from hunt_companion.ffmpeg import FFMPEG, run
from hunt_companion.shorts.clips import Group


PRE_ROLL = 14.0           # seconds kept before the first kill

POST_ROLL = 3.5           # seconds kept after the last event

DEATH_YAVG = 40.0         # death screen: dark ...

DEATH_YDIF = 2.0          # ... and static ...

DEATH_SAT = 2.5           # ... and grey (death screen SATAVG ~1; dark scoped gameplay was ~4.6)

DEATH_MIN_RUN = 1.0       # seconds

DEATH_BRIDGE = 1.0        # merge dark runs separated by less than this

MIN_SEGMENT = 1.5         # drop kept fragments shorter than this (avoids flash cuts)

DEATH_LOG_SLACK = 2.0     # s: a dark run counts as the death screen only if Game.log's death UI was open

                          # within this of it (true runs measured <= 0.2 s outside the UI interval)
KILL_GUARD = (2.0, 1.0)   # s before/after a kill event that is never cut as a death screen

BLACK_YAVG = 16.0         # frames at the very end darker than this are encoder black, not gameplay

BLACK_MIN_TAIL = 0.15     # s of black before the tail is trimmed

def frame_stats(video: Path, rate: int = 4) -> tuple[list[float], list[float], list[float]]:
    """Per-frame (YAVG, YDIF, SATAVG) at `rate` fps, for death-screen and black-tail detection."""
    r = run([FFMPEG, "-hide_banner", "-i", str(video), "-an", "-vf",
             f"fps={rate},scale=320:-1,signalstats,metadata=print:key=lavfi.signalstats.YAVG,"
             f"metadata=print:key=lavfi.signalstats.YDIF,metadata=print:key=lavfi.signalstats.SATAVG",
             "-f", "null", "-"])
    yavg = [float(x) for x in re.findall(r"YAVG=([\d.]+)", r.stderr)]
    ydif = [float(x) for x in re.findall(r"YDIF=([\d.]+)", r.stderr)]
    sat = [float(x) for x in re.findall(r"SATAVG=([\d.]+)", r.stderr)]
    return yavg, ydif, sat

def death_runs(stats: tuple[list[float], list[float], list[float]], rate: int = 4) -> list[tuple[float, float]]:
    yavg, ydif, sat = stats
    flags = [ya < DEATH_YAVG and yd < DEATH_YDIF and s < DEATH_SAT for ya, yd, s in zip(yavg, ydif, sat)]
    raw, start = [], None
    for i, f in enumerate(flags + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            raw.append((start / rate, i / rate))
            start = None
    merged: list[tuple[float, float]] = []
    for a, b in raw:  # bridge flicker (e.g. "being revived" banner) between dark runs
        if merged and a - merged[-1][1] < DEATH_BRIDGE:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return [(a, b) for a, b in merged if b - a >= DEATH_MIN_RUN]

def confirm_deaths(g: Group, runs: list[tuple[float, float]], matches: list) -> tuple[list, list]:
    """Keep only dark runs that really are the death screen. (kept, rejected)
    Dark scoped aiming can look exactly like the death screen (it once cut a kill shot), so when
    Game.log covers the fight a run must overlap an opening of the death UI. Without a log (old
    clips) the video heuristic alone decides. Either way, the moments around a kill are never cut."""
    if not runs:
        return [], []
    t_ev, c0 = g.events[0][0], g.clips[0]
    if g.wall0 is not None:  # recording: merged t=0 has a known wall-clock time
        wall = lambda t: g.wall0 + timedelta(seconds=t)
    else:
        wall = lambda t: c0.time + timedelta(seconds=t - t_ev)  # the filename time is the event time
    cover = [m for m in matches if m.contains(c0.time)]
    kept, rejected = [], []
    for a, b in runs:
        if cover and not any(m.death_ui_at(wall(a), wall(b), DEATH_LOG_SLACK) for m in cover):
            rejected.append((a, b))
            continue
        pieces = [(a, b)]
        for t, k in g.events:
            if not k:
                continue
            lo, hi = t - KILL_GUARD[0], t + KILL_GUARD[1]
            pieces = [p for x, y in pieces for p in ((x, min(y, lo)), (max(x, hi), y)) if p[1] - p[0] > 0.05]
        if pieces != [(a, b)]:
            rejected.append((a, b))
        kept += pieces
    return kept, rejected

def trim_black_tail(segs: list[tuple[float, float]], stats, rate: int = 4) -> list[tuple[float, float]]:
    """Drop encoder black at the very end of the merged clip (the last frames of NVIDIA clips)."""
    yavg, ydif, _ = stats
    n = len(yavg)
    i = n
    while i > 0 and yavg[i - 1] < BLACK_YAVG and ydif[i - 1] < DEATH_YDIF:
        i -= 1
    if i >= n or (n - i) / rate < BLACK_MIN_TAIL:
        return segs
    black_start = i / rate
    out = list(segs)
    a, b = out[-1]
    if a < black_start < b:
        out[-1] = (a, max(a, black_start - 0.05))
    return [(a, b) for a, b in out if b - a >= MIN_SEGMENT]

def keep_segments(g: Group, total: float, deaths: list[tuple[float, float]], pre_roll: float = PRE_ROLL,
                  post_roll: float = POST_ROLL) -> list[tuple[float, float]]:
    kills = [t for t, k in g.events if k]
    start = max(0.0, min(kills) - pre_roll)
    end = min(total, max(t for t, _ in g.events) + post_roll)
    segs = [(start, end)]
    for d0, d1 in deaths:
        new = []
        for s0, s1 in segs:
            if d1 <= s0 or d0 >= s1:
                new.append((s0, s1))
                continue
            if d0 > s0:
                new.append((s0, d0))
            if d1 < s1:
                new.append((d1, s1))
        segs = new
    return [(a, b) for a, b in segs if b - a >= MIN_SEGMENT]

def select_expr(segs: list[tuple[float, float]]) -> str:
    return "+".join(f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in segs)

def output_time(t: float, segs: list[tuple[float, float]]) -> float | None:
    """Merged-timeline time -> time in the cut (concatenated) Short, or None if it was trimmed."""
    acc = 0.0
    for a, b in segs:
        if a <= t < b:
            return acc + (t - a)
        acc += b - a
    return None
