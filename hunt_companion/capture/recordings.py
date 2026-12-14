"""Full-match recordings (manual mode): storing, marks, and the disk-space rules.

Layout in Hunt Clips\\raw\\matches:
  <id>.rec.json     {"id", "start" (local wall time of recording second 0), "map", "log_start",
                     "parts": [{"file", "t0", "dur"}], "encoder", "quality", "trimmed"}
  <id>.rec.mkv      the recording (tracks: 1 game, 2 Discord, 3 mic), or after trimming:
  <id>.p<NNNN>.rec.mkv  parts kept around the fights; t0 = where the part starts on the original timeline
  <id>.marks.json   {"marks": [{"t": seconds on the recording timeline, "kind": "kill"|"death"}]}
<id> is the Game.log match id (start time, %Y-%m-%d_%H%M%S), so a recording maps to its match.

Rules (Settings > Capture):
  - keep_after_cut = fights: once every marked fight of a recording has a Short, the full file is
    replaced by parts around the fights (+-30 s). Stream copy at keyframes (OBS writes one every 2 s).
  - recordings without marks are deleted after keep_days.
  - beyond max_gb, the oldest recordings go first (never one from the last 24 h, never one with
    marks that have no Short yet).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from hunt_companion import shorts as hs

log = logging.getLogger("recordings")
KEEP_AROUND = 30.0      # s kept before/after each fight when trimming
GROUP_GAP = hs.OVERLAP_GAP
RECENT = 24 * 3600      # s: never auto-delete a recording younger than this


def rec_dir(base: Path) -> Path:
    return base / "raw" / hs.REC_DIR


def meta_path(base: Path, rid: str) -> Path:
    return rec_dir(base) / f"{rid}.rec.json"


def marks_path(base: Path, rid: str) -> Path:
    return rec_dir(base) / f"{rid}.marks.json"


def write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), "utf-8")
    os.replace(tmp, p)


def read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def store(base: Path, src: Path, rid: str, start: datetime, map_id: str | None, log_start: datetime | None,
          encoder: str, quality: str) -> Path:
    """Move a finished OBS recording into raw/matches and write its .rec.json.

    A second recording for the same match (OBS restarted) becomes another part of the same
    recording, starting at its wall time on the first recording's timeline, so marks and playback
    keep one timeline and the meta keeps every file."""
    d = rec_dir(base)
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{rid}.rec.mkv"
    n = 1
    while dst.exists():  # two recordings for one match id (OBS restarted): keep both
        dst, n = d / f"{rid}.{n}.rec.mkv", n + 1
    shutil.move(str(src), dst)
    try:
        dur = hs.probe_duration(dst)
    except Exception:
        dur = 0.0
    part = {"file": dst.name, "t0": 0.0, "dur": round(dur, 3)}
    meta = read_json(meta_path(base, rid))
    try:
        part["t0"] = round((start - datetime.fromisoformat(meta["start"])).total_seconds(), 4)
        meta["parts"].append(part)
    except (AttributeError, KeyError, TypeError, ValueError):  # no usable meta yet: start a new one
        meta = {"id": rid, "start": start.isoformat(timespec="milliseconds"), "map": map_id,
                "log_start": log_start.isoformat() if log_start else None,
                "parts": [part], "encoder": encoder, "quality": quality, "trimmed": False}
    write_json(meta_path(base, rid), meta)
    return dst


def size_of(rec: hs.Recording) -> int:
    return sum(p.path.stat().st_size for p in rec.parts if p.path.exists())


def mark_groups(rec: hs.Recording) -> list[list[float]]:
    """Mark times clustered into fights (same gap rule as the pipeline)."""
    out: list[list[float]] = []
    for t, _ in rec.marks:
        if out and t - out[-1][-1] < GROUP_GAP:
            out[-1].append(t)
        else:
            out.append([t])
    return out


def pending_marks(base: Path, rec: hs.Recording) -> bool:
    """True if some marked fight of this recording has no Short yet."""
    if not rec.marks:
        return False
    names = set()
    events = hs.load_events(base / "raw")
    for g in hs.group_clips(events):
        if any(c.rec is not None and c.rec.id == rec.id for c in g.clips) and any(c.kill for c in g.clips):
            names.add(g.name)
    return any(not (base / "shorts" / f"{n}.mp4").exists() for n in names)


def first_video_pts(path: Path) -> float:
    """Presentation time of the first video frame (the file's own clock)."""
    r = subprocess.run([hs.FFPROBE, "-v", "error", "-select_streams", "v:0", "-read_intervals", "%+#1",
                        "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, creationflags=hs.NOWIN)
    vals = [float(x) for x in r.stdout.replace(",", " ").split() if x.replace(".", "", 1).replace("-", "", 1).isdigit()]
    if not vals:
        raise RuntimeError(f"no video frame in {path.name}")
    return vals[0]


def trim_to_fights(base: Path, rec: hs.Recording) -> bool:
    """Replace a full recording by parts around its marked fights. Returns True if trimmed."""
    if len(rec.parts) != 1 or rec.parts[0].t0 != 0.0 or not rec.marks:
        return False
    src = rec.parts[0]
    windows: list[list[float]] = []
    for ts in mark_groups(rec):
        a, b = max(0.0, ts[0] - KEEP_AROUND), min(src.dur, ts[-1] + KEEP_AROUND)
        if windows and a <= windows[-1][1]:
            windows[-1][1] = max(windows[-1][1], b)
        else:
            windows.append([a, b])
    parts, made = [], []
    s0 = first_video_pts(src.path)
    try:
        for a, b in windows:
            # A stream-copy cut starts on a keyframe that ffmpeg picks (measured: up to one GOP before the
            # one asked for). So cut keeping the source timestamps, MEASURE where the first video frame is,
            # then remux to zero. t0 = that frame's time on the recording timeline.
            tmp = src.path.with_name(f"{rec.id}.cut.tmp.mkv")
            # -to as an INPUT option (absolute): with -copyts an output -t would count from 0 and cut everything
            hs.run([hs.FFMPEG, "-v", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b + 2:.3f}", "-i", str(src.path),
                    "-map", "0", "-c", "copy", "-copyts", str(tmp)])
            t_first = first_video_pts(tmp) - s0
            out = src.path.with_name(f"{rec.id}.p{int(t_first):05d}.rec.mkv")
            hs.run([hs.FFMPEG, "-v", "error", "-y", "-i", str(tmp), "-map", "0", "-c", "copy", str(out)])
            tmp.unlink(missing_ok=True)
            made.append(out)
            t0 = t_first - first_video_pts(out)  # out's clock: 0 = its earliest packet (audio may lead)
            parts.append({"file": out.name, "t0": round(t0, 4), "dur": round(hs.probe_duration(out), 3)})
    except Exception as e:
        for p in made:
            p.unlink(missing_ok=True)
        log.warning("trim %s failed, kept the full recording: %s", rec.id, e)
        return False
    meta = read_json(meta_path(base, rec.id))
    before = src.path.stat().st_size
    meta.update(parts=parts, trimmed=True)
    write_json(meta_path(base, rec.id), meta)
    src.path.unlink(missing_ok=True)
    after = sum(p.stat().st_size for p in made)
    log.info("recording %s trimmed to %d fight part(s): %.1f GB -> %.2f GB", rec.id, len(parts), before / 1e9, after / 1e9)
    return True


def delete(base: Path, rec: hs.Recording, why: str) -> None:
    for p in rec.parts:
        p.path.unlink(missing_ok=True)
    meta_path(base, rec.id).unlink(missing_ok=True)
    m = marks_path(base, rec.id)
    if m.exists():  # keep the marks: they are tiny and record what happened in the match
        m.rename(m.with_suffix(".orphan.json"))
    log.info("recording %s deleted (%s)", rec.id, why)


def apply_rules(base: Path, cfg: dict) -> None:
    """Disk-space rules from Settings > Capture. Safe to call often; never raises."""
    try:
        recs = hs.load_recordings(base / "raw")
    except Exception as e:
        log.warning("recordings: %s", e)
        return
    now = datetime.now()
    keep = []
    for rec in recs:
        age = (now - rec.start).total_seconds()
        if age < RECENT:
            keep.append(rec)
            continue
        if not rec.marks:
            if age > cfg["keep_days"] * 86400:
                delete(base, rec, f"no marks after {cfg['keep_days']:.0f} days")
                continue
        elif cfg["keep_after_cut"] == "fights" and not pending_marks(base, rec):
            if trim_to_fights(base, rec):
                try:  # the meta lists the cut parts now; this object points at the deleted full file
                    rec = next(r for r in hs.load_recordings(base / "raw") if r.id == rec.id)
                except Exception as e:
                    log.warning("recordings: could not reload %s after trimming: %s", rec.id, e)
        keep.append(rec)
    total = sum(size_of(r) for r in keep)
    cap = cfg["max_gb"] * 1e9
    for rec in sorted(keep, key=lambda r: r.start):
        if total <= cap:
            break
        if (now - rec.start).total_seconds() < RECENT or pending_marks(base, rec):
            continue
        total -= size_of(rec)
        delete(base, rec, f"over the {cfg['max_gb']:.0f} GB limit")
