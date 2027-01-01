"""The app's state and actions behind the HTTP API: clips, fights, matches, stats, loadouts, settings."""
from __future__ import annotations

import ctypes
import json
import logging
import logging.handlers
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from hunt_companion import __version__
from hunt_companion import appdirs, config
from hunt_companion import gamelog
from hunt_companion import maps
from hunt_companion import processes
from hunt_companion import summary
from hunt_companion import fights as hs
from hunt_companion import stats
from hunt_companion import steam
from hunt_companion import updates
from hunt_companion.capture import obs as oc
from hunt_companion.capture.watcher import nvidia_status

from hunt_companion.paths import ROOT, SCRIPTS, command, kind, program
from hunt_companion.app import startup
from hunt_companion.app.winshell import NO_WINDOW, copy_files, dir_size, mutex_exists, recycle, reveal
from hunt_companion.app.records import JsonSet, LOADOUT_SLOTS, Records

log = logging.getLogger("app")
CACHES = ("thumbs", "posters", "obs", "copy")  # folders in the app cache, all made again when needed
UPDATE_RETRY = 3600.0  # s before a failed background update check is tried again


def setup_logging(logs: Path) -> None:
    """logs\\app.log in the app root. Under pythonw there is no console, so without this every error vanished."""
    logs.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(logs / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    handlers: list[logging.Handler] = [fh]
    if sys.stderr and getattr(sys.stderr, "isatty", lambda: False)():
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)
    logging.getLogger("pywebview").setLevel(logging.WARNING)
    sys.excepthook = lambda t, v, tb: log.critical("uncaught", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.error("thread %s crashed", a.thread.name if a.thread else "?",
                                               exc_info=(a.exc_type, a.exc_value, a.exc_traceback))

class Cached:
    """Value recomputed at most every `ttl` seconds (in a background thread if `background`)."""

    def __init__(self, fn, ttl: float, default=None, background: bool = False, name: str = ""):
        self.fn, self.ttl, self.value, self.t, self.bg = fn, ttl, default, 0.0, background
        self.name = name or getattr(fn, "__name__", "cached")
        self.lock = threading.Lock()
        self.busy = False
        self.last_error = None

    def get(self):
        if time.time() - self.t >= self.ttl:
            if self.bg:
                with self.lock:
                    if not self.busy:
                        self.busy = True
                        threading.Thread(target=self._refresh, daemon=True, name=self.name).start()
            else:
                with self.lock:  # requests that arrive during a slow refresh wait for it, not repeat it
                    if time.time() - self.t >= self.ttl:
                        self._refresh()
        return self.value

    def invalidate(self):
        self.t = 0.0

    def _refresh(self):
        try:
            self.value = self.fn()
            self.last_error = None
        except Exception as e:  # keep the old value, but say why (once per distinct error)
            if repr(e) != self.last_error:
                log.exception("%s failed", self.name)
                self.last_error = repr(e)
        finally:
            self.t, self.busy = time.time(), False

class App:
    def __init__(self, dirs: appdirs.Dirs):
        self.dirs = dirs
        self.base = dirs.base  # config.load/save: None = the default app root
        self.raw, self.work = dirs.raw, dirs.work
        self.cache = dirs.app_cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self.procs = Cached(processes.names, 2.0, set(), name="processes")
        self.obs = Cached(self._obs_status, 3.0, {"connected": False, "replay_active": False, "profile": None},
                          background=True, name="obs status")
        self.nvidia = Cached(self._nvidia_status, 30.0, {"highlights_enabled": None}, background=True,
                             name="nvidia status")
        self.matches = Cached(lambda: gamelog.all_matches(dirs.log_cache, dirs.data), 30.0, [], name="Game.log")
        self.recordings = Cached(self._recordings, 10.0, [], name="recordings")
        self.window_type = Cached(gamelog.hunt_window_type, 5.0, None, name="game.cfg")
        self.steam_minutes = Cached(steam.playtime_minutes, 300.0, None, name="steam playtime")
        self.disk = Cached(self._disk, 20.0, None, background=True, name="disk usage")
        self.favorites = JsonSet(self.cache / "favorites.json")
        self.deleted = JsonSet(self.cache / "deleted.json")  # NVIDIA names the watcher must not backfill
        self.data_dir = dirs.data
        self.records = Records(self.data_dir / "records.json")
        self.maps_dir = self.data_dir / "maps"
        self.map_points = maps.MapPoints(self.data_dir / "map_points.json")
        self._items: tuple[float, dict] | None = None
        self.making: dict | None = None  # the clip being made for the clipboard (copy_clip)
        self.making_lock = threading.Lock()
        self.gen_locks: dict[str, threading.Lock] = {}
        self.gen_lock = threading.Lock()
        self._update_lock = threading.Lock()  # one background update check at a time
        self._update_tried = 0.0  # last background check: offline, retry after UPDATE_RETRY s
        self.video_probe: dict[tuple, bool] = {}  # OBS replay -> has a video stream
        self.obs_client = None
        self.window = None
        self.opener = None  # opens the window the first time (--tray starts without one)
        self.hwnd = 0
        self.tray = None
        self.quitting = False
        self.url = ""
        self.procs.get(), self.obs.get(), self.nvidia.get()  # warm up so the first status is real

    @property
    def cfg(self) -> dict:
        return config.load(self.base)

    # ---- status -------------------------------------------------------------------------------
    def _nvidia_status(self) -> dict:
        st = nvidia_status()
        if st is None:  # unreachable / rate limited: keep the last known answer for a while
            old = self.nvidia.value or {}
            if old.get("highlights_enabled") is not None and time.time() - old.get("at", 0) < 600:
                return {**old, "stale": True}
            return {"highlights_enabled": None}
        return {"highlights_enabled": st.get("highlightsEnabled"), "at": time.time()}

    def _obs_status(self) -> dict:
        st = {"connected": False, "replay_active": False, "profile": None}
        if "obs64.exe" not in self.procs.get():
            self.obs_client = None
            return st
        try:
            if self.obs_client is None:
                self.obs_client = oc.connect(timeout=2)
            cl = self.obs_client
            if cl:
                st["replay_active"] = bool(cl.send("GetReplayBufferStatus", raw=True).get("outputActive"))
                st["profile"] = cl.send("GetProfileList", raw=True).get("currentProfileName")
                st["connected"] = True
        except Exception:
            self.obs_client = None
        return st

    def watcher_log(self, n: int = 60) -> list[str]:
        p = self.dirs.logs / "watcher.log"
        if not p.exists():
            return []
        with open(p, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 32768))
            return f.read().decode("utf-8", "replace").splitlines()[-n:]

    def watcher_running(self) -> bool:
        return mutex_exists("Global\\hunt-companion-watcher")

    def _hunt_window(self) -> dict | None:
        """Hunt's window mode from game.cfg: {'type', 'name', 'exclusive'}, None if unknown."""
        t = self.window_type.get()
        if t is None:
            return None
        return {"type": t, "name": gamelog.WINDOW_TYPES.get(t), "exclusive": t == gamelog.EXCLUSIVE_WINDOW_TYPE}

    def status(self) -> dict:
        procs = self.procs.get()
        return {
            "version": __version__,
            "hunt_running": oc.HUNT_EXE.lower() in procs,
            "hunt_window": self._hunt_window(),
            "watcher": {"running": self.watcher_running(), "log": self.watcher_log()},
            "obs": self.obs.get(),
            "nvidia": self.nvidia.get(),
            "copy": self.making,
            "paths": {"base": str(self.dirs.media), "app": str(self.dirs.app), "config": str(self.dirs.config),
                      "raw": str(self.raw)},
        }

    # ---- library ------------------------------------------------------------------------------
    def clips(self) -> list[hs.Clip]:
        return hs.scan(self.raw, self.matches.get(), self.recordings.get())

    def _recordings(self) -> list[hs.Recording]:
        return hs.load_recordings(self.raw)

    def find_group(self, gid: str) -> hs.Group | None:
        return next((g for g in hs.group_clips(self.clips()) if g.name == gid), None)

    def groups(self) -> dict:
        clips = self.clips()
        matches = self.matches.get()
        res = []
        for g in hs.group_clips(clips):
            m = next((m for m in matches if m.contains(g.clips[0].time)), None)
            # sidebar sections: the match (from Game.log), else the day
            session = f"{m.start:%a %d %b · %H:%M} · {m.map_name}" if m else f"{g.clips[0].time:%Y-%m-%d}"
            # a mark's "file" is the whole match recording: not counted as this fight's size
            size = sum(c.path.stat().st_size + (c.obs.stat().st_size if c.obs else 0) for c in g.clips
                       if not c.is_mark and c.path.exists())
            rec_ids = sorted({c.rec.id for c in g.clips if c.rec})
            res.append({
                "id": g.name, "time": g.clips[0].time.isoformat(), "session": session,
                "kills": sum(c.kill for c in g.clips), "deaths": sum(not c.kill for c in g.clips),
                "thumb_url": f"/media/thumb/{q(g.name)}.jpg",
                "weapon": self.records.data["fights"].get(g.name),
                "favorite": g.name in self.favorites.items,
                "has_obs": any(c.obs for c in g.clips), "all_obs": all(c.obs for c in g.clips),
                "size": size,
                "match": {"id": m.id, "map": m.map, "map_name": m.map_name, "start": m.start.isoformat(),
                          "end": m.end.isoformat() if m.end else None, "kind": m.kind} if m else None,
                "recordings": rec_ids,
                "clips": [self.mark_json(c) if c.is_mark else {
                    "idx": c.idx, "name": c.path.name, "time": c.time.isoformat(), "kill": c.kill, "own": c.own,
                    "raw_url": f"/media/raw/{q(c.path.name)}",
                    "poster_url": f"/media/poster/{q(c.path.stem)}.jpg",
                    # audio-only replays (video dropped by the watcher) are ~3 MB, full ones ~150 MB
                    "obs": {"video_url": f"/media/obs/{q(c.path.stem)}/video.mp4",
                            "audio_only": c.obs.stat().st_size < 20_000_000,
                            "tracks": [{"name": n, "url": f"/media/obs/{q(c.path.stem)}/track{i}.m4a"}
                                       for i, n in enumerate(("Game", "Discord", "Mic"), 1)]} if c.obs else None,
                } for c in g.clips],
            })
        res.reverse()
        return {"groups": res}

    # ---- full-match recordings (manual mode) ---------------------------------------------------
    def mark_json(self, c: hs.Clip) -> dict:
        """A manual mark shown like a clip: its 'raw' video is the recording part around the mark."""
        rec, part = c.rec, c.rec.part_near(c.rec_t)
        local = c.rec_t - part.t0 if part else 0.0
        a, b = max(0.0, local - 20.0), local + 5.0  # like an NVIDIA clip: 20 s before, 5 s after
        return {"idx": c.idx, "name": f"Mark at {fmt_clock(c.rec_t)} in the {rec.id[11:13]}:{rec.id[13:15]} match recording",
                "time": c.time.isoformat(), "kill": c.kill,
                "raw_url": f"/media/rec/{q(part.path.name)}#t={a:.2f},{b:.2f}" if part else None,
                "poster_url": f"/media/recframe/{q(rec.id)}/{int(c.rec_t * 1000)}.jpg",
                "obs": None, "mark": {"recording": rec.id, "t": round(c.rec_t, 3)}}

    def find_recording(self, rid: str) -> hs.Recording | None:
        return next((r for r in self.recordings.get() if r.id == rid), None)

    def recording_list(self) -> dict:
        matches = self.matches.get()
        cap = self.cfg["capture"]
        out = []
        for rec in sorted(self.recordings.get(), key=lambda r: r.start, reverse=True):
            m = next((m for m in matches if m.id == rec.id), None) or next(
                (m for m in matches if m.contains(rec.start)), None)
            out.append({
                "id": rec.id, "start": rec.start.isoformat(), "map": rec.map,
                "map_name": gamelog.MAP_NAMES.get(rec.map or "", (rec.map or "Unknown map").title()),
                "duration": round(max((p.t0 + p.dur for p in rec.parts), default=0.0), 2),
                "kept": round(sum(p.dur for p in rec.parts), 2), "trimmed": len(rec.parts) > 1 or
                (bool(rec.parts) and rec.parts[0].t0 > 0),
                "size": sum(p.path.stat().st_size for p in rec.parts if p.path.exists()),
                "kills": sum(1 for _, k in rec.marks if k), "deaths": sum(1 for _, k in rec.marks if not k),
                "match": {"id": m.id, "kind": m.kind, "minutes": round(m.minutes, 1) if m.minutes else None,
                          "end": m.end.isoformat() if m.end else None} if m else None,
            })
        return {"recordings": out, "capture": cap,
                "gb_per_hour": oc.QUALITY_GB_PER_HOUR.get(cap["quality"])}

    def recording_detail(self, rid: str) -> dict:
        rec = self.find_recording(rid)
        if not rec:
            return {"error": "unknown recording"}
        matches = self.matches.get()
        m = next((m for m in matches if m.id == rec.id), None) or next(
            (m for m in matches if m.contains(rec.start)), None)
        end = max((p.t0 + p.dur for p in rec.parts), default=0.0)
        # Game.log death-UI openings = SUGGESTED deaths only (also revived downs and returning from spectating)
        sugg = []
        if m:
            for a, b in m.death_ui:
                t = rec.rec_time(a)
                if 0 <= t <= end and not any(abs(t - s["t"]) < 5 for s in sugg):
                    sugg.append({"t": round(t, 2), "until": round(rec.rec_time(b), 2), "kind": "death"})
        # clips inside this recording (already events; shown so you don't mark them twice)
        nv = [{"t": round(rec.rec_time(c.time), 2), "kind": "kill" if c.kill else "death", "idx": c.idx}
              for c in self.clips() if not c.rec and 0 <= rec.rec_time(c.time) <= end]
        groups = []
        for g in hs.group_clips(self.clips()):
            if any(c.rec is rec or (c.rec and c.rec.id == rec.id) for c in g.clips):
                groups.append({"id": g.name, "kills": sum(c.kill for c in g.clips)})
        return {
            "id": rec.id, "start": rec.start.isoformat(), "duration": round(end, 3), "map": rec.map,
            "map_name": gamelog.MAP_NAMES.get(rec.map or "", (rec.map or "Unknown map").title()),
            "parts": [{"t0": p.t0, "dur": p.dur, "url": f"/media/rec/{q(p.path.name)}"} for p in rec.parts],
            "marks": [{"t": round(t, 3), "kind": "kill" if k else "death"} for t, k in rec.marks],
            "suggested": sugg, "nvidia": nv, "groups": groups,
            "loudness": self.loudness(rec),
            "match": {"id": m.id, "kind": m.kind, "start": m.start.isoformat(),
                      "end": m.end.isoformat() if m.end else None} if m else None,
        }

    def loudness(self, rec: hs.Recording, step: float = 0.5) -> dict:
        """Game-track (track 1) loudness every `step` s, for the timeline strip. Cached per recording."""
        f = self.cache / "rec" / rec.id / "loudness.json"
        key = [[p.path.name, p.path.stat().st_size if p.path.exists() else 0] for p in rec.parts]
        try:
            d = json.loads(f.read_text("utf-8"))
            if d.get("key") == key:
                return d
        except (OSError, ValueError):
            pass
        end = max((p.t0 + p.dur for p in rec.parts), default=0.0)
        n = int(end / step) + 1
        vals = [0.0] * n
        sr = 2000
        for p in rec.parts:
            try:
                a = hs.rec_audio(p.path, 0.0, p.dur + 1.0, sr=sr)
            except Exception as e:
                log.warning("loudness %s: %s", p.path.name, e)
                continue
            hop = int(step * sr)
            k = len(a) // hop
            if not k:
                continue
            rms = (a[: k * hop].reshape(k, hop) ** 2).mean(axis=1) ** 0.5
            first = int(round(p.t0 / step))
            for i, v in enumerate(rms):
                if 0 <= first + i < n:
                    vals[first + i] = float(v)
        peak = max(vals) or 1.0
        # dB-ish scale 0..1 (-48 dB .. 0 dB of the loudest moment): gunfire stands out, footsteps barely
        import math
        norm = [round(max(0.0, 1 + 20 * math.log10(max(v / peak, 1e-6)) / 48), 3) for v in vals]
        d = {"key": key, "step": step, "values": norm,
             "kept": [[p.t0, p.t0 + p.dur] for p in rec.parts]}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(d), "utf-8")
        return d

    def save_marks(self, rid: str, marks: list) -> dict:
        from hunt_companion.capture import recordings
        rec = self.find_recording(rid)
        if not rec:
            return {"error": "unknown recording"}
        end = max((p.t0 + p.dur for p in rec.parts), default=0.0)
        clean = []
        for x in marks if isinstance(marks, list) else []:
            try:
                t, kind = float(x["t"]), str(x["kind"])
            except (KeyError, TypeError, ValueError):
                return {"error": "each mark needs t (seconds) and kind"}
            if kind not in ("kill", "death") or not 0 <= t <= end + 0.01:  # the UI rounds to 0.01 s
                return {"error": f"bad mark {x}"}
            clean.append({"t": round(min(t, end), 3), "kind": kind})
        clean.sort(key=lambda x: x["t"])
        recordings.write_json(recordings.marks_path(self.dirs.media, rid),
                                 {"marks": clean, "updated": datetime.now().isoformat(timespec="seconds")})
        self.recordings.invalidate()
        log.info("marks saved for %s: %d kill(s), %d death(s)", rid, sum(x["kind"] == "kill" for x in clean),
                 sum(x["kind"] == "death" for x in clean))
        return {"ok": True, "marks": clean}

    def rec_frame(self, rid: str, ms: str) -> Path | None:
        rec = self.find_recording(rid)
        if not rec or not ms.isdigit():
            return None
        t = int(ms) / 1000.0
        part = rec.part_near(t)
        if not part:
            return None
        return self.generate(self.cache / "rec" / rid / f"f{ms}.jpg",
                             ["-ss", f"{t - part.t0:.3f}", "-i", str(part.path), "-frames:v", "1", "-vf", "scale=960:-2",
                              "-q:v", "3"])

    def match_stats(self) -> dict:
        """Per-match stats from Game.log, NVIDIA clips and the summary screens read (summary.py).
        A match's kills come from its summary screen when it was read, else from its kill clips."""
        clips = self.clips()
        groups = hs.group_clips(clips)
        summaries = summary.load(self.data_dir)
        out = []
        totals = {"matches": 0, "kills": 0, "death_screens": 0, "deaths": 0, "minutes": 0.0, "maps": {},
                  "aborted": 0, "short": 0, "extracted": 0, "died": 0, "xp": 0, "dollars": 0, "summaries": 0}
        for m in self.matches.get():
            mc = [c for c in clips if m.contains(c.time)]
            kills, deaths = sum(c.kill for c in mc), sum(not c.kill for c in mc)
            read = {k: v for k, v in summaries.get(m.id, {}).items() if k in summary.FIELDS}
            if "kills" in read:
                kills = read["kills"]
            mins = m.minutes
            gids = [g.name for g in groups if m.contains(g.clips[0].time) and any(c.kill for c in g.clips)]
            out.append({**m.to_json(), "minutes": round(mins, 1) if mins is not None else None, "kills": kills,
                        "deaths": deaths, "groups": gids, "has_clips": bool(mc), "summary": read or None})
            if m.kind in gamelog.NOT_PLAYED:  # a failed join or the shooting range: not a match you played
                totals["aborted"] += m.kind == "aborted"
                continue
            totals["short"] += m.kind == "short"
            totals["matches"] += 1
            if read:
                totals["summaries"] += 1
                totals["xp"] += read.get("xp_total", read.get("xp", 0))
                totals["dollars"] += read.get("dollars", 0)
            totals["kills"] += kills
            totals["deaths"] += deaths
            totals["death_screens"] += len(m.death_screens)
            totals["minutes"] += mins or 0
            mp = totals["maps"].setdefault(m.map_name, {"matches": 0, "kills": 0, "deaths": 0, "minutes": 0.0,
                                                        "extracted": 0, "died": 0})
            if m.outcome in ("extracted", "died"):  # unknown and left-alive stay out of the rate
                totals[m.outcome] += 1
                mp[m.outcome] += 1
            mp["matches"] += 1
            mp["kills"] += kills
            mp["deaths"] += deaths
            mp["minutes"] = round(mp["minutes"] + (mins or 0), 1)
        totals["minutes"] = round(totals["minutes"], 1)
        stats.mark_captured(out)
        sessions: dict[str, dict] = {}
        for m in stats.played(out):
            night = stats.night_of(datetime.fromisoformat(m["start"]))
            s = sessions.setdefault(night, {"night": night, "first": m["start"], "last": m["end"] or m["start"],
                                            "matches": 0, "kills": 0, "deaths": 0, "minutes": 0.0,
                                            "short": 0, "maps": {}, "extracted": 0, "died": 0,
                                            "summaries": 0, "dollars": 0, "xp": 0, "blood_bonds": 0})
            if m["summary"]:
                s["summaries"] += 1
                for key in ("dollars", "xp", "blood_bonds"):
                    s[key] += stats.summary_value(m["summary"], key) or 0
            s["matches"] += 1
            s["kills"] += m["kills"]
            s["deaths"] += m["deaths"]
            s["minutes"] = round(s["minutes"] + (m["minutes"] or 0), 1)
            s["short"] += m["kind"] == "short"
            if m["outcome"] in ("extracted", "died"):
                s[m["outcome"]] += 1
            s["first"] = min(s["first"], m["start"])
            s["last"] = max(s["last"], m["end"] or m["start"])
            s["maps"][m["map_name"]] = s["maps"].get(m["map_name"], 0) + 1
        for s in sessions.values():
            s["kd"] = round(s["kills"] / s["deaths"], 2) if s["deaths"] else None
            s["maps"] = sorted(s["maps"], key=s["maps"].get, reverse=True)  # type: ignore[arg-type]
        first_clip = clips[0].time.isoformat() if clips else None
        return {"matches": out, "totals": totals, "sessions": sorted(sessions.values(), key=lambda s: s["night"]),
                "clips_since": first_clip,
                "coverage": stats.coverage(out, first_clip),
                "summary_stats": stats.summary_stats(out),
                "map_summary": stats.map_summary(out),
                "map_kd": stats.clip_window_kd(out, first_clip),
                "extraction_trend": stats.extraction_trend(out),
                "extract_window": stats.EXTRACT_WINDOW,
                "waits": stats.wait_stats(out),
                "modes": stats.mode_stats(out),
                "mode_summary": stats.map_summary(stats.by_mode(out)),
                "mode_kd": stats.clip_window_kd(stats.by_mode(out), first_clip),
                "records": stats.records(out),
                "steam_minutes": self.steam_minutes.get(),
                "note": "Kills come from the summary screen when it was read, else from your clips; "
                        "deaths come from the clips. Failed joins and the shooting range are listed but not counted."}

    # ---- generated media (cached) -------------------------------------------------------------
    def generate(self, out: Path, cmd: list[str]) -> Path | None:
        if out.exists():
            return out
        with self.file_lock(out):
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name("tmp_" + out.name)
                r = subprocess.run([hs.FFMPEG, "-v", "error", "-y", *cmd, str(tmp)], capture_output=True,
                                   creationflags=NO_WINDOW)
                if r.returncode != 0 or not tmp.exists():
                    log.warning("ffmpeg failed for %s: %s", out.name, r.stderr.decode("utf-8", "replace")[-300:])
                    tmp.unlink(missing_ok=True)
                    return None
                tmp.replace(out)
        return out

    def thumb(self, gid: str) -> Path | None:
        g = self.find_group(gid)
        if not g:
            return None
        c = next((c for c in reversed(g.clips) if c.kill), g.clips[-1])
        if c.is_mark:  # frame at the mark in the match recording
            part = c.rec.part_near(c.rec_t)
            if not part:
                return None
            return self.generate(self.cache / "thumbs" / f"{gid}.jpg",
                                 ["-ss", f"{c.rec_t - part.t0:.3f}", "-i", str(part.path), "-frames:v", "1",
                                  "-vf", "scale=480:-2", "-q:v", "4"])
        # the event is ~5 s before the clip end
        return self.generate(self.cache / "thumbs" / f"{gid}.jpg",
                             ["-sseof", "-5.5", "-i", str(c.path), "-frames:v", "1", "-vf", "scale=480:-2",
                              "-q:v", "4"])

    def poster(self, stem: str) -> Path | None:
        """Video poster for a raw clip: the frame at the event (~5.5 s before the end), 960 px wide."""
        src = self.raw / f"{stem}.mp4"
        if not hs.NAME_RE.search(src.name) or not src.exists():
            return None
        return self.generate(self.cache / "posters" / f"{stem}.jpg",
                             ["-sseof", "-5.5", "-i", str(src), "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "3"])

    def obs_has_video(self, src: Path) -> bool:
        st = src.stat()
        key = (str(src), st.st_size, int(st.st_mtime))
        if key not in self.video_probe:
            r = subprocess.run([hs.FFPROBE, "-v", "error", "-select_streams", "v", "-show_entries", "stream=index",
                                "-of", "csv=p=0", str(src)], capture_output=True, text=True, creationflags=NO_WINDOW)
            self.video_probe[key] = bool(r.stdout.strip())
        return self.video_probe[key]

    def file_lock(self, out: Path) -> threading.Lock:
        """One lock per cached file: the page asks for a clip's tracks and its level all at once."""
        with self.gen_lock:
            return self.gen_locks.setdefault(str(out), threading.Lock())

    def obs_clip_info(self, stem: str, src: Path) -> dict | None:
        """Where the NVIDIA clip starts inside its OBS replay, its duration, the alignment's correlation
        and the level gain (align.mix_gain), cached per replay."""
        f = self.cache / "obs" / stem / "offset.json"
        with self.file_lock(f):
            return self._obs_clip_info(f, stem, src)

    def _obs_clip_info(self, f: Path, stem: str, src: Path) -> dict | None:
        try:
            d = json.loads(f.read_text("utf-8"))
            if {"offset", "dur", "gain"} <= d.keys():
                return d
        except (OSError, ValueError, AttributeError):
            pass
        raw = self.raw / f"{stem}.mp4"
        c = hs.clip_from_name(raw)
        if c is None or not raw.exists():
            return None
        c.dur, c.obs = hs.probe_duration(raw), src
        off, rho, _, track = hs.obs_offset(c)
        gain = hs.mix_gain(hs.audio_mono(raw), track, off) if rho >= hs.OBS_MIN_CORR else 1.0
        d = {"offset": off, "dur": c.dur, "corr": rho, "gain": round(gain, 3)}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), "utf-8")
        os.replace(tmp, f)
        return d

    def obs_level(self, stem: str) -> dict:
        """Gain that brings the OBS Game and Discord tracks to the NVIDIA clip's level (1 when unknown)."""
        src = self.raw / "obs" / f"{stem}.obs.mkv"
        if Path(stem).name != stem or not src.exists():
            return {"error": "no OBS replay for that clip"}
        try:
            info = self.obs_clip_info(stem, src)
        except Exception as e:  # unreadable replay: play at its own level
            log.warning("OBS level %s: %s", stem, e)
            info = None
        return {"gain": info["gain"] if info else 1.0}

    def obs_media(self, stem: str, name: str) -> Path | None:
        src = self.raw / "obs" / f"{stem}.obs.mkv"
        if not src.exists():
            return None
        m = re.fullmatch(r"track([123])\.m4a", name)
        if name != "video.mp4" and not m:
            return None
        if self.obs_has_video(src):
            out = self.cache / "obs" / stem / name
            if name == "video.mp4":
                return self.generate(out, ["-i", str(src), "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart"])
            return self.generate(out, ["-i", str(src), "-map", f"0:a:{int(m[1]) - 1}", "-c", "copy",
                                       "-movflags", "+faststart"])
        # Audio-only replay (watcher.keep_obs_video off): show the NVIDIA clip's picture and cut each
        # OBS track to the clip's span, so all of them start together at t=0.
        out = self.cache / "obs" / stem / ("nv_" + name)
        if name == "video.mp4":
            raw = self.raw / f"{stem}.mp4"
            return self.generate(out, ["-i", str(raw), "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart"])
        info = self.obs_clip_info(stem, src)
        if not info:
            return None
        off, dur = info["offset"], info["dur"]
        return self.generate(out, ["-ss", f"{max(off, 0):.3f}", "-i", str(src), "-t", f"{dur:.3f}",
                                   "-map", f"0:a:{int(m[1]) - 1}", "-c", "copy", "-movflags", "+faststart"])

    def media(self, kind: str, rest: str) -> Path | None:
        parts = [urllib.parse.unquote(p) for p in rest.split("/")]
        # decoded parts must be plain file names (an encoded "..%2F" must not escape the folder)
        if any(p in ("", ".", "..") or Path(p).name != p or any(ch in p for ch in "/\\:") for p in parts):
            return None
        one = len(parts) == 1
        if kind == "raw" and one:
            p = self.raw / parts[0]
        elif kind == "thumb" and one and parts[0].endswith(".jpg"):
            return self.thumb(parts[0][:-4])
        elif kind == "poster" and one and parts[0].endswith(".jpg"):
            return self.poster(parts[0][:-4])
        elif kind == "obs" and len(parts) == 2:
            return self.obs_media(parts[0], parts[1])
        elif kind == "rec" and one and parts[0].endswith(".rec.mkv"):
            p = self.raw / hs.REC_DIR / parts[0]
        elif kind == "recframe" and len(parts) == 2 and parts[1].endswith(".jpg"):
            return self.rec_frame(parts[0], parts[1][:-4])
        elif kind == "map" and one:
            return maps.map_image(self.maps_dir, Path(parts[0]).stem)
        else:
            return None
        return p if p.is_file() else None

    # ---- library management -------------------------------------------------------------------
    def set_favorite(self, gid: str, on: bool) -> dict:
        if on:
            self.favorites.update(add=[gid])
        else:
            self.favorites.update(remove=[gid])
        return {"ok": True, "favorite": on}

    def delete(self, gid: str) -> dict:
        """A whole fight: its clips and OBS replays go to the Recycle Bin (undoable)."""
        if not gid or Path(gid).name != gid or gid in (".", ".."):
            return {"error": "unknown fight"}  # a fight id names files in the caches, never a path
        if self.making and self.making["state"] == "running" and self.making["group"] == gid:
            return {"error": "wait until this fight's clip is copied"}
        g = self.find_group(gid)
        if not g:
            return {"error": "unknown fight"}
        paths = [self.work / gid, self.cache / "thumbs" / f"{gid}.jpg", self.cache / "copy" / f"{gid}.mp4"]
        for c in g.clips:
            if c.is_mark:
                continue  # a mark's file is the whole match recording: only the mark goes (below)
            paths += [c.path, self.cache / "posters" / f"{c.path.stem}.jpg", self.cache / "obs" / c.path.stem]
            if c.obs:
                paths.append(c.obs)
        # remember the names: the watcher backfills raw\ from NVIDIA's temp folder on startup
        self.deleted.update(add=[c.path.name for c in g.clips if not c.is_mark])
        recycle([p for p in paths if p.exists()])
        for rec in {c.rec.id: c.rec for c in g.clips if c.is_mark}.values():
            gone = {round(c.rec_t, 3) for c in g.clips if c.is_mark and c.rec.id == rec.id}
            keep = [{"t": round(t, 3), "kind": "kill" if k else "death"} for t, k in rec.marks if round(t, 3) not in gone]
            self.save_marks(rec.id, keep)
        self.favorites.update(remove=[gid])
        self.disk.invalidate()
        log.info("deleted fight %s (%d clips)", gid, len(g.clips))
        return {"ok": True}

    def _disk(self) -> dict:
        def sz(p: Path) -> int:
            return dir_size(p) if p.is_dir() else 0
        work_groups = sum(dir_size(Path(e.path)) for e in os.scandir(self.work)
                          if e.is_dir() and not e.name.startswith("_")) if self.work.is_dir() else 0
        obs = sz(self.raw / "obs")
        recs = sz(self.raw / hs.REC_DIR)
        parts = {
            "clips": sz(self.raw) - obs - recs, "obs": obs, "recordings": recs,
            "work": work_groups,
            "app_cache": sum(sz(self.cache / d) for d in CACHES),
        }
        free = shutil.disk_usage(self.dirs.media if self.dirs.media.exists() else self.dirs.media.anchor)
        return {"parts": parts, "total": sum(parts.values()), "free": free.free, "disk": free.total}

    def clean(self, what: str) -> dict:
        """Delete regenerable caches. app_cache: thumbnails, posters, OBS remuxes and copied clips;
        work: the per-fight folders that versions with Shorts left behind."""
        if self.making and self.making["state"] == "running":
            return {"error": "wait until the clip is copied"}
        before = self._disk()["parts"]
        if what == "app_cache":
            for d in CACHES:
                shutil.rmtree(self.cache / d, ignore_errors=True)
        elif what == "work":
            for e in os.scandir(self.work):
                if e.is_dir() and not e.name.startswith("_"):
                    shutil.rmtree(e.path, ignore_errors=True)
        else:
            return {"error": "unknown cache"}
        self.disk.invalidate()
        after = self._disk()
        self.disk.value = after
        freed = before.get(what, 0) - after["parts"].get(what, 0)
        log.info("cleaned %s: %d bytes", what, freed)
        return {"ok": True, "freed": freed, "disk": after}

    # ---- items and loadouts --------------------------------------------------------------------
    def items(self) -> dict:
        """Buyable items from data/items.json (tools/hunt_items.py, wiki data under CC BY-SA 4.0)."""
        p = self.data_dir / "items.json"
        try:
            mt = p.stat().st_mtime
        except OSError:
            return {"items": [], "missing": True}
        if self._items and self._items[0] == mt:
            return self._items[1]
        try:
            d = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return {"items": [], "missing": True}
        keep = ("id", "name", "category", "type", "slot", "price", "base", "wiki_url")
        out = {"items": [{k: i.get(k) for k in keep} for i in d.get("items", [])
                         if i.get("category") in LOADOUT_SLOTS and i.get("price") is not None],
               "attribution": d.get("attribution"), "licence": d.get("licence"), "licence_url": d.get("licence_url"),
               "source": d.get("source"), "game_version": d.get("game_version"), "fetched_at": d.get("fetched_at"),
               "price_changes": d.get("price_changes") or {"since": None, "items": []}}
        self._items = (mt, out)
        return out

    def known_items(self) -> dict:
        return {i["id"]: i["category"] for i in self.items()["items"]}

    def loadouts(self) -> dict:
        return {"loadouts": self.records.data["loadouts"], "nights": self.records.data["nights"]}

    # ---- map layer ----------------------------------------------------------------------------
    def maps_info(self) -> dict:
        """The maps with their image (if downloaded), point counts and match counts."""
        shared = maps.load_shared()
        played: dict[str, int] = {}
        for m in self.matches.get():
            if m.map:
                played[m.map] = played.get(m.map, 0) + 1
        out = []
        for m in maps.MAPS:
            img = maps.map_image(self.maps_dir, m["id"])
            src = {}
            try:
                src = json.loads((self.maps_dir / f"{m['id']}.source.json").read_text("utf-8"))
            except (OSError, ValueError):
                pass
            out.append({**m, "image_url": f"/media/map/{img.name}?v={int(img.stat().st_mtime)}" if img else None,
                        "source_page": src.get("source_page") if img and img.suffix == ".png" else None,
                        "shared": len(shared["maps"][m["id"]]), "mine": len(self.map_points.maps[m["id"]]),
                        "matches": played.get(m["id"], 0)})
        return {"maps": out, "categories": maps.CATEGORIES, "groups": maps.GROUPS, "links": maps.LINKS,
                "shared_licence": shared["licence"], "download": getattr(self, "_map_dl", None)}

    def map_detail(self, mid: str) -> dict:
        if mid not in maps.MAP_IDS:
            return {"error": "unknown map"}
        return {"map": mid, "shared": maps.load_shared()["maps"][mid], "mine": self.map_points.maps[mid],
                "export": maps.shared_export(self.map_points.maps[mid])}

    def map_point(self, body: dict) -> dict:
        mid = str(body.get("map", ""))
        if body.get("delete"):
            return self.map_points.delete(mid, str(body["delete"]))
        return self.map_points.put(mid, body.get("point") or {})

    def maps_download(self) -> dict:
        """Download the blank map images (tools/map_images.py) into data\\maps, in the background."""
        st = getattr(self, "_map_dl", None)
        if st and st.get("running"):
            return {"download": st}
        self._map_dl = st = {"running": True, "error": None}

        def run():
            try:
                r = subprocess.run([sys.executable, str(ROOT / "tools" / "map_images.py"), "--dest", str(self.maps_dir)],
                                   cwd=ROOT, capture_output=True, text=True, timeout=600,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                if r.returncode:
                    lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
                    st["error"] = next((l for l in lines if l.startswith("failed")), lines[-1] if lines else
                                       f"exit code {r.returncode}")
                    log.warning("map images: %s", r.stdout[-2000:] + r.stderr[-2000:])
            except Exception as e:
                st["error"] = str(e)
            finally:
                st["running"] = False

        threading.Thread(target=run, daemon=True).start()
        return {"download": st}

    def open_link(self, key: str) -> dict:
        """Open a known external page (maps.LINKS, or "release": the latest release's page from the
        update cache, only when it is on this repo's GitHub) in the default browser."""
        if key == "release":
            url = updates.cached_info(self.data_dir / "update.json", __version__).get("url") or ""
            if not url.startswith(f"https://github.com/{updates.REPO}/"):
                url = ""
        else:
            url = maps.LINKS.get(key)
        if not url:
            return {"error": "unknown link"}
        import webbrowser
        webbrowser.open(url)
        return {"ok": True}

    # ---- settings -----------------------------------------------------------------------------
    def settings(self) -> dict:
        """The config for the Settings tab, with Windows' answer on whether we start at sign-in: the
        player can switch that off in Windows, where config.json doesn't hear about it."""
        cfg = self.cfg
        cfg["app"]["start_at_logon"] = startup.enabled()
        return cfg

    def save_config(self, body: dict) -> dict:
        cfg = config.save(body, self.base)
        if cfg["app"]["start_at_logon"] != startup.enabled():
            try:
                startup.set_enabled(cfg["app"]["start_at_logon"])
            except Exception as e:
                log.exception("startup shortcut")
                return {"config": cfg, "warning": f"could not change the Startup shortcut: {e}"}
        return {"config": cfg}

    # ---- updates ------------------------------------------------------------------------------
    def update_info(self, force: bool = False) -> dict:
        """This build against the latest GitHub release (updates.check, cached in data\\update.json
        for 24 h). An answer is served from the cache immediately; when that is stale the network
        check starts in a background thread, so opening the app never waits on GitHub. force waits
        for a fresh answer. check_updates off means no request at all (force still checks)."""
        info = {"current": __version__, "kind": kind()}
        if not force and not self.cfg["app"]["check_updates"]:
            return {**info, "disabled": True, "git": (ROOT / ".git").exists()}
        cache = self.data_dir / "update.json"
        if force:
            res = updates.check(cache, __version__, force=True)
        else:
            if not updates.is_fresh(cache):
                self._refresh_updates(cache)
            res = updates.cached_info(cache, __version__)
        return {**res, "kind": info["kind"], "git": (ROOT / ".git").exists()}

    def _refresh_updates(self, cache: Path) -> None:
        """Refresh the cache off the request thread; a check already running is left alone. A failed
        check doesn't touch the cache, so without the retry delay every request would start one."""
        if time.time() - self._update_tried < UPDATE_RETRY or not self._update_lock.acquire(blocking=False):
            return
        self._update_tried = time.time()

        def run():
            try:
                res = updates.check(cache, __version__)
                if res.get("newer"):
                    log.info("update available: %s (running %s)", res.get("latest"), __version__)
                elif res.get("error"):
                    log.info("update check: %s", res["error"])
            except Exception:
                log.exception("update check")
            finally:
                self._update_lock.release()

        threading.Thread(target=run, daemon=True, name="update check").start()

    def update_install(self) -> dict:
        """Install the newest cached release. An installed copy runs the release's installer. A checkout runs
        scripts\\update.ps1 in a console of its own (CREATE_NEW_CONSOLE keeps the progress visible). Both stop
        the app and the watcher and start them again, so they must outlive us. A portable copy has nothing
        to run: the player unzips the new one."""
        if self.making and self.making["state"] == "running":
            return {"error": "wait until the clip is copied"}
        info = updates.cached_info(self.data_dir / "update.json", __version__)
        latest = info.get("latest")
        if not latest or not updates.is_newer(latest, __version__):
            return {"error": "no newer release to install"}
        if not re.fullmatch(r"v\d+\.\d+\.\d+", str(latest)):
            return {"error": f"unexpected release tag {latest}"}
        if kind() == "portable":
            return {"error": "a portable copy is updated by unzipping the new release over it"}
        if kind() == "installed":
            return self._run_installer(info.get("installer"), str(latest))
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(SCRIPTS / "update.ps1"), "-Tag", str(latest)],
                         cwd=ROOT,
                         creationflags=subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP)
        log.info("update: started scripts\\update.ps1 for %s", latest)
        return {"ok": True, "tag": latest}

    def _run_installer(self, asset: dict | None, tag: str) -> dict:
        if not asset:
            return {"error": "this release has no installer; open What's new to download it"}
        if not self._update_lock.acquire(blocking=False):
            return {"error": "already checking or downloading"}
        try:
            exe = updates.download_installer(asset, self.work / "_update")
        except Exception as e:
            log.warning("update: %s", e)
            return {"error": str(e) or type(e).__name__}
        finally:
            self._update_lock.release()
        # /SILENT shows its progress and asks nothing; /TOOLS and /OPEN are ours (installer/HuntCompanion.iss)
        subprocess.Popen([str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TOOLS=0", "/OPEN=1"],
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        log.info("update: started the installer of %s", tag)
        return {"ok": True, "tag": tag}

    # ---- actions ------------------------------------------------------------------------------
    def copy_clip(self, gid: str) -> dict:
        """Put a small video of the fight on the clipboard (fights/export.py), ready to paste in a
        chat. It is made once and kept in the cache. Returns {"copy": ...}, the state the page polls."""
        if not gid or not self.find_group(gid):
            return {"error": "unknown fight"}
        with self.making_lock:
            if self.making and self.making["state"] == "running":
                return {"error": "another clip is being made"}
            self.making = made = {"id": uuid.uuid4().hex[:8], "group": gid, "state": "running", "size": None,
                                  "game_sound": None, "error": None}
        threading.Thread(target=self._copy_clip, args=(made,), daemon=True, name="copy clip").start()
        return {"copy": made}

    def _copy_clip(self, made: dict) -> None:
        out = self.cache / "copy" / f"{made['group']}.mp4"
        note = out.with_suffix(".json")
        try:
            if not (out.exists() and note.exists()):
                r = subprocess.run([sys.executable, "-m", "hunt_companion", "clip", *self.dirs.base_args(),
                                    "--group", made["group"], "--out", str(out)], cwd=ROOT, capture_output=True,
                                   text=True, encoding="utf-8", errors="replace",
                                   creationflags=NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
                line = next((l for l in r.stdout.splitlines() if l.startswith("@@clip ")), None)
                if r.returncode or not line:
                    log.warning("clip %s: %s", made["group"], (r.stdout + r.stderr)[-2000:])
                    last = [l for l in r.stderr.splitlines() if l.strip()]
                    raise RuntimeError(last[-1] if last else "the clip could not be made")
                note.write_text(line[len("@@clip "):], "utf-8")
            made["game_sound"] = json.loads(note.read_text("utf-8"))["game_sound"]
            made["size"] = out.stat().st_size
            copy_files([out])
            made["state"] = "done"
            if self.tray and not self.window_visible():
                self.tray.notify("Clip copied", "Paste it in a chat with Ctrl+V.", payload=made["group"])
        except Exception as e:
            log.warning("copy clip %s: %s", made["group"], e)
            made["error"], made["state"] = str(e), "failed"

    def watcher(self, action: str) -> dict:
        if action == "start":
            subprocess.Popen(command("watcher", *self.dirs.base_args(), python=program()),
                             cwd=ROOT, creationflags=subprocess.DETACHED_PROCESS)
        elif action == "stop":
            subprocess.run(["cmd", "/c", str(SCRIPTS / "stop_watcher.bat")], capture_output=True, creationflags=NO_WINDOW)
        else:
            return {"error": "action must be start or stop"}
        return {"ok": True}

    def open(self, kind: str, name: str | None) -> dict:
        folder = {"raw": self.raw, "base": self.dirs.media, "app": self.dirs.app,
                  "obs": self.raw / "obs", "maps": self.maps_dir}.get(kind)
        if folder is None:
            return {"error": "bad kind"}
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / Path(name).name if name else None
        if target and target.exists():
            reveal(target)
        else:
            os.startfile(folder)
        return {"ok": True}

    # ---- window / tray ------------------------------------------------------------------------
    def focus(self, group: str | None = None):
        w = self.window
        if not w and self.opener:
            self.opener(group)
        elif w:
            try:
                w.show()
                w.restore()
            except Exception:
                log.exception("show window")
            if self.hwnd:  # bring to front even when another app has the focus
                u = ctypes.windll.user32
                u.ShowWindow(self.hwnd, 9)  # SW_RESTORE
                u.SetForegroundWindow(self.hwnd)
            if group:
                w.evaluate_js(f"window.HC && HC.openGroup({json.dumps(group)})")
        elif self.url:
            import webbrowser
            webbrowser.open(self.url + (f"#group={urllib.parse.quote(group)}" if group else ""))

    def window_visible(self) -> bool:
        u = ctypes.windll.user32
        return bool(self.hwnd and u.IsWindowVisible(self.hwnd) and u.GetForegroundWindow() == self.hwnd)

    def quit(self, stop_watcher: bool = False):
        self.quitting = True
        if stop_watcher:
            self.watcher("stop")
        if self.tray:
            self.tray.stop()
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass
        else:
            os._exit(0)

    def tray_menu(self) -> list:
        st = self.status()
        w_on = st["watcher"]["running"]
        hunt = "running" if st["hunt_running"] else "not running"
        obs = st["obs"]
        obs_txt = ("replay buffer on" if obs["replay_active"] else "connected") if obs["connected"] else "not running"
        items = [
            ("Open Hunt Companion", lambda: self.focus(), {"default": True}),
            None,
            (f"Watcher: {'running' if w_on else 'stopped'}", None),
            (f"Hunt: {hunt}", None),
            (f"OBS: {obs_txt}", None),
        ]
        items += [
            None,
            ("Stop watcher" if w_on else "Start watcher", lambda: (self.watcher("stop" if w_on else "start"),
                                                                     time.sleep(1.5), self.update_tray())),
            ("Open clips folder", lambda: self.open("raw", None)),
            None,
            ("Quit (watcher keeps capturing)" if w_on else "Quit", lambda: self.quit()),
        ]
        if w_on:
            items.append(("Quit and stop watcher", lambda: self.quit(stop_watcher=True)))
        return items

    def update_tray(self):
        if not self.tray:
            return
        st = self.status()
        w_on = st["watcher"]["running"]
        if not w_on:
            state, tip = "off", "Hunt Companion - watcher stopped (no capture)"
        elif st["hunt_running"] and not st["obs"]["replay_active"] and self.cfg["watcher"]["use_obs"]:
            state, tip = "warn", "Hunt Companion - Hunt running, OBS replay buffer off"
        elif st["nvidia"].get("highlights_enabled") is False and not self.cfg["capture"]["moments"]:
            state, tip = "warn", "Hunt Companion - NVIDIA Highlights is off"
        else:
            state = "ok"
            tip = "Hunt Companion - watcher running" + (" · Hunt running" if st["hunt_running"] else "")
        self.tray.set_state(state, tip)

    def background(self):
        """Keep the tray's state fresh."""
        while not self.quitting:
            try:
                self.update_tray()
            except Exception:
                log.exception("background loop")
            time.sleep(4)

def q(s: str) -> str:
    return urllib.parse.quote(s, safe="")

def fmt_clock(t: float) -> str:
    t = int(max(0.0, t))
    return f"{t // 60}:{t % 60:02d}"
