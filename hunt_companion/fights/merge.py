"""One continuous video per fight: overlapping clips (or a recording window) merged on a shared timeline."""
from __future__ import annotations

import subprocess
from pathlib import Path
import numpy as np

from hunt_companion.ffmpeg import FFMPEG, run
from hunt_companion.fights.clips import EVENT_AFTER_END, FPS, Group, Recording
from hunt_companion.fights.align import OBS_MIN_CORR, OBS_MIN_RMS, OBS_SEARCH, audio_mono, audio_streams, find_offset, lowpass, rec_audio


def build_timeline(g: Group) -> None:
    first = g.clips[0]
    g.offsets = [0.0]
    g.pieces = [(first.path, 0.0, first.dur)]
    end = first.dur
    for prev, c in zip(g.clips, g.clips[1:]):
        gap = (c.time - prev.time).total_seconds()
        expected = gap + (prev.dur - c.dur)  # both clips have the event ~5s before their end
        rel = find_offset(prev.path, c.path, expected)
        off = min(g.offsets[-1] + rel, end)  # a gap is not in the concatenation (ffmpeg trims from 0)
        g.offsets.append(off)
        if off + c.dur > end + 0.1:  # only append what is new
            g.pieces.append((c.path, end - off, c.dur))
            end = off + c.dur
    # a kept clip's kill isn't at its name time: the whole clip is the fight, and nothing in it is guarded
    g.events = [(off + c.dur - EVENT_AFTER_END, c.kill and not c.kept) for off, c in zip(g.offsets, g.clips)]
    g.whole = [(off, off + c.dur) for off, c in zip(g.offsets, g.clips) if c.kept]

def attach_recording(g: Group, recordings: list[Recording], pre_roll: float, post_roll: float) -> bool:
    """Use a full-match recording for this fight when one covers it. Sets g.rec. A recording is
    preferred over NVIDIA clips: one continuous file (no merging), track 1 = exact game audio, and
    the lead-in isn't limited to the ~20 s inside an NVIDIA clip."""
    marks = [c for c in g.clips if c.rec]
    cands = [marks[0].rec] if marks else recordings
    for rec in cands:
        ts = [c.rec_t if c.rec is rec else rec.rec_time(c.time) for c in g.clips]
        if rec.part_at(min(ts) - 1.0, max(ts) + 1.0):
            g.rec = rec
            return True
    return False

def build_rec_timeline(g: Group, pre_roll: float, post_roll: float, sr: int = 4000) -> None:
    """Merged timeline for a recording fight: one window cut from one recording part. NVIDIA clip
    events are placed by aligning the clip's audio to the recording's game track (wall clocks are
    only good to ~1 s); manual marks are used as set."""
    rec = g.rec
    times, whole = [], []
    for c in g.clips:
        if c.rec is rec:
            times.append((c.rec_t, c.kill))
            continue
        t_ev = rec.rec_time(c.time)  # NVIDIA: filename time = event time
        part = rec.part_near(t_ev)
        if part and c.dur:
            exp_start = t_ev - (c.dur - EVENT_AFTER_END)  # clip start on the recording timeline
            w0 = max(part.t0, exp_start - OBS_SEARCH)
            try:
                track = lowpass(rec_audio(part.path, w0 - part.t0, c.dur + 2 * OBS_SEARCH, sr), sr)
                nv = lowpass(audio_mono(c.path, sr), sr)
                off = find_offset(track, nv, exp_start - w0, search=OBS_SEARCH, sr=sr)
                k = int(round(off * sr))
                n = max(min(len(track) - k, len(nv)), 0)
                rho = float(track[k:k + n] @ nv[:n] / (np.linalg.norm(track[k:k + n]) * np.linalg.norm(nv[:n]) + 1e-12)) if n else 0.0
                if rho >= OBS_MIN_CORR:
                    t_ev = w0 + off + c.dur - EVENT_AFTER_END
                    print(f"    #{c.idx:02d} placed on the recording by audio (corr {rho:.2f})")
            except (subprocess.CalledProcessError, ValueError):
                pass
        times.append((t_ev, c.kill and not c.kept))
        if c.kept:  # the kill is somewhere in the clip, which ends EVENT_AFTER_END after its name time
            whole.append((t_ev + EVENT_AFTER_END - c.dur, t_ev + EVENT_AFTER_END))
    kills = [t for t, k in times if k] or [t for t, _ in times]
    part = rec.part_near(min(t for t, _ in times)) or rec.parts[0]
    lo = max(part.t0, min([min(kills) - pre_roll - 1.0, *(a for a, _ in whole)]))
    hi = min(part.t0 + part.dur, max([max(t for t, _ in times) + post_roll + 1.0, *(b for _, b in whole)]))
    g.pieces = [(part.path, lo - part.t0, hi - part.t0)]
    g.offsets = [t - lo for t, _ in times]
    g.events = sorted((t - lo, k) for t, k in times)
    g.whole = [(max(a - lo, 0.0), b - lo) for a, b in whole]
    g.wall0 = rec.wall(lo)

def render_rec_merged(g: Group, out: Path) -> bool:
    """Cut the fight window from the recording: video + a:0 all tracks mixed (for 'keep voices') +
    a:1 track 1 = game only. Returns False when there is no separate game track (fewer than 2 audio
    streams: a:1 would be the mix) or track 1 is silent (game audio not captured)."""
    path, t0, t1 = g.pieces[0]
    n = audio_streams(path)
    mix = (f"{''.join(f'[0:a:{i}]' for i in range(n))}amix=inputs={n}:normalize=0,aresample=44100[a]"
           if n > 1 else "[0:a:0]aresample=44100[a]")
    run([FFMPEG, "-v", "error", "-y", "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(path), "-filter_complex",
         f"[0:v]setpts=PTS-STARTPTS,fps={FPS},scale=1920:1080,format=yuv420p[v];{mix};"
         "[0:a:0]asetpts=PTS-STARTPTS,aresample=44100[g]",
         "-map", "[v]", "-map", "[a]", "-map", "[g]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14",
         "-c:a", "pcm_s16le", str(out.with_suffix(".mkv"))])
    if n < 2:  # a:1 would be the same mix: nothing separates the game track from the voices
        return False
    game = audio_mono(out.with_suffix(".mkv"), track=1)
    return bool(len(game)) and float(np.sqrt(np.mean(game ** 2))) >= OBS_MIN_RMS

def render_merged(g: Group, out: Path, game_wavs: dict[Path, Path] | None = None) -> None:
    """Merged video + mixed audio (a:0). With game_wavs (NVIDIA clip -> aligned OBS game track),
    the clean game audio is cut identically and stored as a second audio stream (a:1)."""
    n = len(g.pieces)
    cmd = [FFMPEG, "-v", "error", "-y"]
    for p, _, _ in g.pieces:
        cmd += ["-i", str(p)]
    if game_wavs:
        for p, _, _ in g.pieces:
            cmd += ["-i", str(game_wavs[p])]
    parts, labels = [], ""
    for i, (_, t0, t1) in enumerate(g.pieces):
        parts.append(f"[{i}:v]trim={t0:.3f}:{t1:.3f},setpts=PTS-STARTPTS,fps={FPS},scale=1920:1080,format=yuv420p[v{i}]")
        parts.append(f"[{i}:a]atrim={t0:.3f}:{t1:.3f},asetpts=PTS-STARTPTS,aresample=44100[a{i}]")
        labels += f"[v{i}][a{i}]"
        if game_wavs:
            parts.append(f"[{n + i}:a]atrim={t0:.3f}:{t1:.3f},asetpts=PTS-STARTPTS,aresample=44100[g{i}]")
            labels += f"[g{i}]"
    na = 2 if game_wavs else 1
    outs = "[v][a][g]" if game_wavs else "[v][a]"
    parts.append(f"{labels}concat=n={n}:v=1:a={na}{outs}")
    maps = ["-map", "[v]", "-map", "[a]"] + (["-map", "[g]"] if game_wavs else [])
    cmd += ["-filter_complex", ";".join(parts), *maps,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14", "-c:a", "pcm_s16le", str(out.with_suffix(".mkv"))]
    run(cmd)
