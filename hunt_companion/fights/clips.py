"""Clips and fights: clip names (NVIDIA's highlights and our own), full-match recordings with manual marks, and grouping."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hunt_companion import gamelog
from hunt_companion.ffmpeg import probe_duration


NAME_RE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2}) - (\d{2})\.(\d{2})\.(\d{2})\.(\d+)\.(.+?)\.DVR\.mp4$", re.I)

EVENT_AFTER_END = 5.0     # NVIDIA highlight: event happens ~5s before clip end; ours are saved to match

# Clips the watcher saves from OBS's replay buffer are named like NVIDIA's, with these event texts
OBS_EVENTS = {True: "Kill (OBS)", False: "Death (OBS)"}

OVERLAP_GAP = 24.0        # clips closer than this (s) show the same fight

FPS = 60

@dataclass
class RecPart:
    path: Path
    t0: float          # where this file starts on the recording's timeline (s from the match start)
    dur: float = 0.0

@dataclass
class Recording:
    """A full-match OBS recording (manual mode): raw/matches/<id>.rec.json + its video part(s) +
    <id>.marks.json (kill/death marks the user set on the timeline, in recording seconds).
    After the fights are cut, the full file may be trimmed to parts around the fights; mark times
    keep referring to the original timeline, so trimming never moves a mark."""
    id: str
    start: datetime    # wall-clock time of recording second 0 (local)
    map: str | None
    parts: list[RecPart]
    marks: list[tuple[float, bool]] = field(default_factory=list)  # (recording s, is_kill)

    def part_at(self, t0: float, t1: float) -> RecPart | None:
        """The part that covers [t0, t1] (the whole window), else None."""
        for p in self.parts:
            if p.t0 - 0.01 <= t0 and t1 <= p.t0 + p.dur + 0.01:
                return p
        return None

    def part_near(self, t: float) -> RecPart | None:
        return next((p for p in self.parts if p.t0 <= t <= p.t0 + p.dur), None)

    def wall(self, t: float) -> datetime:
        return self.start + timedelta(seconds=t)

    def rec_time(self, wall: datetime) -> float:
        return (wall - self.start).total_seconds()

@dataclass
class Clip:
    path: Path
    time: datetime
    idx: int
    kill: bool
    dur: float = 0.0
    obs: Path | None = None  # OBS multi-track replay of the same moment, if the watcher saved one
    rec: Recording | None = None  # set for a manual mark: the recording it was set on ...
    rec_t: float = 0.0            # ... and where (s on the recording's timeline)
    own: bool = False             # saved from OBS's replay buffer: its tracks start with its picture

    @property
    def kept(self) -> bool:
        """Saved with the keep key, so the kill is anywhere in it, not EVENT_AFTER_END before its end."""
        return self.own and self.kill

    @property
    def is_mark(self) -> bool:
        return self.rec is not None and self.dur == 0.0

@dataclass
class Group:
    clips: list[Clip]
    offsets: list[float] = field(default_factory=list)  # start of each clip on the merged timeline
    pieces: list[tuple[Path, float, float]] = field(default_factory=list)  # (file, in, out)
    events: list[tuple[float, bool]] = field(default_factory=list)  # (merged time, is_kill)
    whole: list[tuple[float, float]] = field(default_factory=list)  # merged spans with no known event time (Clip.kept)
    rec: Recording | None = None   # set when the fight is cut from a full-match recording
    wall0: datetime | None = None  # wall-clock time of merged t=0 (recording groups)
    fixed_name: str | None = None  # frozen before unusable marks are dropped, so the shared clip keeps its name

    @property
    def name(self) -> str:
        if self.fixed_name:
            return self.fixed_name
        kills = sum(c.kill for c in self.clips)
        tag = {0: "death", 1: "kill", 2: "double_kill", 3: "triple_kill"}.get(kills, f"{kills}x_kill")
        return f"{self.clips[0].time:%Y-%m-%d_%H%M%S}_{tag}"

def name_is_kill(event: str) -> bool:
    """Kill or death from NVIDIA's event text, only when Game.log can't tell (see mark_deaths). The
    text is in the NVIDIA app's language; this knows Spanish ("Has matado a un cazador") and any text
    containing "kill"."""
    e = event.lower()
    return "matado" in e or "kill" in e

def obs_clip_name(t: datetime, idx: int, kill: bool) -> str:
    """File name for a clip of our own whose event was at t."""
    return f"Hunt Showdown {t:%Y.%m.%d - %H.%M.%S}.{idx:02d}.{OBS_EVENTS[kill]}.DVR.mp4"

def clip_from_name(p: Path) -> Clip | None:
    """A clip from its file name (time, clip number, kill from the name), else None."""
    m = NAME_RE.search(p.name)
    if not m:
        return None
    y, mo, d, h, mi, s, idx, ev = m.groups()
    return Clip(p, datetime(int(y), int(mo), int(d), int(h), int(mi), int(s)), int(idx), name_is_kill(ev),
                own=ev in OBS_EVENTS.values())

def name_says_kill(p: Path) -> bool:
    """The clip's file name reads as a kill (name_is_kill), a hint for trades in mark_deaths."""
    m = NAME_RE.search(p.name)
    return bool(m) and name_is_kill(m[8])

def mark_deaths(clips: list[Clip], matches: list) -> None:
    """Set kill/death from Game.log's death screens wherever a finished match covers the clip, so it
    doesn't depend on the language of the clip name (gamelog.death_clips). The name only breaks a
    trade, when one death screen has several clips near it. Our own clips were named by what saved them,
    so they stay as they are."""
    nv = [c for c in clips if not c.is_mark and not c.own]
    hint = [name_says_kill(c.path) for c in nv]
    for c, death in zip(nv, gamelog.death_clips([(c.time, c.idx) for c in nv], matches, hint)):
        if death is not None:
            c.kill = not death

def scan(raw: Path, matches: list, recordings: list[Recording]) -> list[Clip]:
    """Every clip in raw\\ and every mark, by time. Clip lengths are left out (0): reading them took
    about 25 s with 369 clips."""
    clips = []
    for p in raw.glob("*.mp4"):  # every .mp4, then by its parsed name: never select clips by glob
        if c := clip_from_name(p):
            obs = raw / "obs" / f"{p.stem}.obs.mkv"
            c.obs = obs if obs.exists() else None
            clips.append(c)
    clips.sort(key=lambda c: (c.time, c.idx))
    mark_deaths(clips, matches)
    return with_marks(clips, recordings)

def find_fight(raw: Path, name: str, matches: list) -> Group | None:
    """One fight by its id, with its clips' lengths."""
    g = next((g for g in group_clips(scan(raw, matches, load_recordings(raw))) if g.name == name), None)
    for c in g.clips if g else []:
        if not c.is_mark:
            c.dur = probe_duration(c.path)
    return g

REC_DIR = "matches"        # raw/matches: full-match recordings + marks

MARK_IDX = 1000            # pseudo clip numbers for manual marks (NVIDIA numbers stay below)

MARK_DEDUPE = 3.0          # s: a manual mark this close to an NVIDIA event of the same kind is the same event

def load_recordings(raw: Path) -> list[Recording]:
    """Full-match recordings in raw/matches (<id>.rec.json + parts + optional <id>.marks.json)."""
    out = []
    d = raw / REC_DIR
    if not d.is_dir():
        return out
    for meta in sorted(d.glob("*.rec.json")):
        try:
            m = json.loads(meta.read_text("utf-8"))
            parts = [RecPart(d / p["file"], float(p["t0"]), float(p.get("dur") or 0.0)) for p in m["parts"]]
            parts = [p for p in parts if p.path.exists()]
            for p in parts:
                if not p.dur:
                    p.dur = probe_duration(p.path)
            rec = Recording(m["id"], datetime.fromisoformat(m["start"]), m.get("map"), parts)
        except (OSError, ValueError, KeyError, RuntimeError) as e:
            print(f"  skip recording {meta.name}: {e}")
            continue
        marks_file = d / f"{rec.id}.marks.json"
        if marks_file.exists():
            try:
                rec.marks = sorted((float(x["t"]), x.get("kind") == "kill")
                                   for x in json.loads(marks_file.read_text("utf-8")).get("marks", []))
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"  bad marks file {marks_file.name}: {e}")
        out.append(rec)
    return out

def with_marks(clips: list[Clip], recordings: list[Recording]) -> list[Clip]:
    """Add manual marks as zero-length pseudo clips. A mark that repeats an NVIDIA event (same kind,
    within MARK_DEDUPE s) is dropped: the clip already has it."""
    clips = list(clips)
    n = MARK_IDX
    for rec in recordings:
        for t, kill in rec.marks:
            wall = rec.wall(t)
            if any(c.kill == kill and abs((c.time - wall).total_seconds()) < MARK_DEDUPE for c in clips if not c.rec):
                continue
            part = rec.part_near(t)
            clips.append(Clip(part.path if part else rec.parts[0].path if rec.parts else Path(rec.id),
                              wall.replace(microsecond=0), n, kill, 0.0, None, rec, t))
            n += 1
    clips.sort(key=lambda c: (c.time, c.idx))
    return clips

def group_clips(clips: list[Clip]) -> list[Group]:
    groups: list[Group] = []
    for c in clips:
        if groups and (c.time - groups[-1].clips[-1].time).total_seconds() < OVERLAP_GAP:
            groups[-1].clips.append(c)
        else:
            groups.append(Group([c]))
    return groups
