"""The clip command: one fight as one small video, ready to paste in a chat.

  1. Merge the fight's clips on one timeline (a double kill, a kill then a death), or cut the window
     from a full-match recording.
  2. Keep the action: from PRE_ROLL before the first kill to POST_ROLL after the last event, without
     the death screen (dark, static, confirmed by Game.log) and the encoder black at the end.
  3. Sound: the game alone (OBS track 1, aligned to the clip). A fight without that track keeps its
     original sound, voices included.
  4. Encode it under LIMIT.

  python -m hunt_companion clip --group ID --out FILE.mp4
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from hunt_companion import appdirs, gamelog
from hunt_companion.ffmpeg import FFMPEG, probe_duration, require_tools, run
from hunt_companion.fights.align import obs_game_track
from hunt_companion.fights.clips import Group, find_fight, load_recordings
from hunt_companion.fights.cuts import POST_ROLL, PRE_ROLL, confirm_deaths, death_runs, frame_stats, keep_segments, select_expr, trim_black_tail
from hunt_companion.fights.merge import attach_recording, build_rec_timeline, build_timeline, render_merged, render_rec_merged

LIMIT = 10_000_000   # bytes: Discord's upload limit without Nitro is 10 MB
TARGET = 9_500_000   # aimed at, so the container and a busy scene still fit under the limit
AUDIO_KBPS = 128
# (video kbit/s needed, height, fps): the first one the budget covers. Fewer, sharper pixels beat
# 1080p60 smeared by a low bitrate.
STEPS = ((6000, 1080, 60), (2500, 720, 60), (1200, 720, 30), (0, 540, 30))
MIN_LENGTH = 2.0     # s: shorter than this nothing of the fight is left


def plan(length: float) -> tuple[int, int, int]:
    """(video kbit/s, height, fps) that put `length` seconds at TARGET bytes."""
    kbps = max(100, int(TARGET * 8 / 1000 / length) - AUDIO_KBPS)
    height, fps = next((h, f) for need, h, f in STEPS if kbps >= need)
    return kbps, height, fps


def encode(merged: Path, segs, out: Path, track: int, work: Path) -> None:
    """Cut `merged` to `segs` with its audio stream `track`, in two passes so the size is predictable."""
    length = sum(b - a for a, b in segs)
    keep = select_expr(segs)
    kbps, height, fps = plan(length)
    video = (f"[0:v]select='{keep}',setpts=N/FRAME_RATE/TB,scale=-2:{height}:flags=lanczos,"
             f"fps={fps},format=yuv420p[v]")
    audio = f"[0:a:{track}]aselect='{keep}',asetpts=N/SR/TB,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    head = [FFMPEG, "-v", "error", "-y", "-i", str(merged), "-filter_complex"]
    for _ in range(3):
        x264 = ["-map", "[v]", "-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k",
                "-passlogfile", str(work / "pass")]
        run([*head, video, *x264, "-pass", "1", "-an", "-f", "null", "-"])
        run([*head, f"{video};{audio}", *x264, "-pass", "2", "-map", "[a]", "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k",
             "-ar", "48000", "-t", f"{length:.3f}", "-movflags", "+faststart", str(out)])
        size = out.stat().st_size
        print(f"  {length:.1f} s, {height}p{fps} at {kbps} kbit/s: {size / 1e6:.1f} MB")
        if size <= LIMIT:
            return
        kbps = int(kbps * TARGET / size * 0.97)  # two passes land within a few percent: rarely needed
    raise RuntimeError("the clip didn't fit under 10 MB")


def export(g: Group, out: Path, work: Path, matches: list, recordings: list) -> bool:
    """Write the fight to `out`. True when its sound is the game alone, False with the original sound."""
    if attach_recording(g, recordings, PRE_ROLL, POST_ROLL):
        build_rec_timeline(g, PRE_ROLL, POST_ROLL)
    else:
        g.clips = [c for c in g.clips if not c.is_mark]  # a mark needs its recording
        if not g.clips:
            raise RuntimeError("the match recording of this fight is gone")
        build_timeline(g)
    merged = work / "merged.mkv"
    if g.rec:  # one file, the game track built in: no replay to align
        clean = render_rec_merged(g, merged)
    else:
        wavs = {c.path: work / f"game_{i}.wav" for i, c in enumerate(g.clips)}
        bad = next((why for c in g.clips if (why := obs_game_track(c, wavs[c.path]) if c.obs else "no OBS replay")), None)
        if bad:
            print(f"  original sound: {bad}")
        clean = not bad
        render_merged(g, merged, wavs if clean else None)
    stats = frame_stats(merged)
    # Confirm deaths on the real events first: the kill guard must not protect a death screen.
    deaths, _ = confirm_deaths(g, death_runs(stats), matches)
    if not any(k for _, k in g.events):  # only a death, or a kill at an unknown time: the clip is about that
        g.events = [(t, True) for t, _ in g.events]
    segs = trim_black_tail(keep_segments(g, probe_duration(merged), deaths), stats)
    if sum(b - a for a, b in segs) < MIN_LENGTH:
        raise RuntimeError("nothing of the fight is left after cutting the death screen")
    encode(merged, segs, out, 1 if clean else 0, work)
    return clean


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, help="one folder holding everything instead of Videos\\Hunt Clips + "
                                              "%%LOCALAPPDATA%%\\HuntCompanion")
    ap.add_argument("--group", required=True, help="the fight, by id (e.g. 2026-12-09_011625_kill)")
    ap.add_argument("--out", required=True, type=Path, help="the .mp4 to write")
    a = ap.parse_args()
    require_tools()
    dirs = appdirs.resolve(a.base)
    try:  # Game.log decides kill/death and confirms death screens; a missing log only means less certainty
        matches = gamelog.all_matches(dirs.log_cache, dirs.data)
    except Exception as e:
        print(f"! Game.log not readable ({e}): kill/death from the clip names, death screens from the video only")
        matches = []
    g = find_fight(dirs.raw, a.group, matches)
    if not g:
        sys.exit(f"no fight {a.group}")
    recordings = [c.rec for c in g.clips if c.rec] or load_recordings(dirs.raw)
    dirs.work.mkdir(parents=True, exist_ok=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="_clip_", dir=dirs.work) as tmp:  # the merged video is ~200 MB
        part = Path(tmp) / "clip.mp4"
        try:
            clean = export(g, part, Path(tmp), matches, recordings)
        except RuntimeError as e:
            sys.exit(str(e))
        part.replace(a.out)
    print("@@clip " + json.dumps({"game_sound": clean}), flush=True)  # read by the app


if __name__ == "__main__":
    main()
