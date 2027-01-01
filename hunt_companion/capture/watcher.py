"""Watch NVIDIA Highlights for new Hunt clips and keep each one with its separate sound.

For every new clip in %LOCALAPPDATA%\\Temp\\Highlights\\Hunt  Showdown:
  1. immediately ask OBS to save its replay buffer (obs-websocket SaveReplayBuffer), so the same
     moment is captured with separate tracks: 1 = Hunt only, 2 = Discord, 3 = mic
  2. copy the NVIDIA clip to Hunt Clips\\raw, move the OBS replay to raw\\obs\\<clip stem>.obs.mkv

Without Highlights it makes clips of its own from the replay buffer (capture.moments: every death, and
the last 45 s on a key), or records whole matches (capture.record_matches). After each match it reads
the summary screen.

While Hunt (HuntGame.exe) is running, OBS is started (minimised to tray) with the replay buffer on;
the buffer is stopped when Hunt exits. Logs go to %LOCALAPPDATA%\\HuntCompanion\\logs\\watcher.log.

  venv\\Scripts\\python.exe -m hunt_companion watcher          # normal use (scripts\\start_watcher.bat)
"""
from __future__ import annotations

import argparse
import atexit
import ctypes
import json
import logging
import logging.handlers
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hunt_companion import config
from hunt_companion.paths import ROOT
from hunt_companion import appdirs, gamelog, processes, summary
from hunt_companion.capture import hotkey, ocr, screenshot
from hunt_companion.capture import obs as oc
from hunt_companion.fights import FFMPEG, NAME_RE, NOWIN, audio_streams, obs_clip_name
from hunt_companion.fights.clips import EVENT_AFTER_END, name_is_kill

NV_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Temp" / "Highlights" / "Hunt  Showdown"
NV_MCP = "http://127.0.0.1:13508/mcp"
POLL = 0.5             # s between folder scans
GAME_POLL = 5.0        # s between HuntGame.exe checks
ERROR_LOG_EVERY = 60.0 # s: a poll step that keeps failing logs once a minute, not every POLL
STABLE = 3.0           # NVIDIA file must keep the same size this long before it is copied
SHARE_WINDOW = 3.0     # clips detected this close together share one OBS replay (e.g. kill + death)
SAVE_TIMEOUT = 30.0
MOMENT_LATE = 15.0     # s: a death read this late from Game.log is no longer worth a replay (PC was asleep)
CLOSE_WAIT = 8.0       # s to let a running save finish before the buffer stops with Hunt
# Our clips get the sound NVIDIA's have: game and Discord in one track without the mic, at the level
# NVIDIA records them (x4.3-4.7 louder than OBS, see fights.align.mix_gain).
MIX_GAIN = 4.5
REC_TAIL = 8.0         # s a match recording keeps running after Game.log's match end
# The summary page animates in for more than 12 s after an extraction (docs/internals.md), so in
# auto mode the watcher looks at it once a second, in memory, until it is drawn, and reads that
# frame once. If it never finishes, the last frame is read when the page closes or after this long.
SUMMARY_STEP = 1.0
SUMMARY_WAIT = 60.0
log = logging.getLogger("watcher")


def clip_time(name: str) -> datetime:
    y, mo, d, h, mi, s = map(int, NAME_RE.search(name).groups()[:6])
    return datetime(y, mo, d, h, mi, s)


def strip_video(p: Path) -> None:
    """Keep only the audio tracks of an OBS replay (~146 MB -> ~3 MB). Only the audio is used
    (track 1 = clean game); the app shows the NVIDIA clip's picture with these tracks instead.
    Any failure keeps the full file."""
    tmp = p.with_name(p.name + ".audio.tmp.mkv")
    try:
        r = subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(p), "-map", "0:a", "-c", "copy", str(tmp)],
                           capture_output=True, text=True, creationflags=NOWIN, timeout=120)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 10_000:
            raise RuntimeError(r.stderr.strip()[-200:] or "empty output")
        before = p.stat().st_size
        os.replace(tmp, p)
        log.info("  OBS video dropped (audio only): %.0f MB -> %.1f MB", before / 1e6, p.stat().st_size / 1e6)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        log.warning("  could not drop the OBS video (kept the full replay): %s", e)


def hard_link(src: Path, dst: Path) -> None:
    """A second name for one file, or a copy on a drive that has no hard links."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def make_clip(replay: Path, clip: Path, tracks: Path) -> None:
    """A clip of our own from an OBS replay: the picture with one mixed sound (`clip`, like NVIDIA's), and
    the separate tracks beside it (`tracks`). latency=true takes back the limiter's 5 ms look-ahead, so the
    mix lines up with the tracks to the sample and its level can be read from them. The picture is copied, not encoded. The clip appears last
    and complete, so the app never lists half of one."""
    n = audio_streams(replay)
    if not n:
        raise RuntimeError("the replay has no sound")
    heard = min(n, 2)  # game and Discord
    mix = "".join(f"[0:a:{i}]" for i in range(heard)) + (f"amix=inputs={heard}:normalize=0," if heard > 1 else "")
    tmp_clip, tmp_tracks = clip.with_suffix(".tmp.mp4"), tracks.with_suffix(".tmp.mkv")
    try:
        r = subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(replay), "-filter_complex",
                            f"{mix}volume={MIX_GAIN},alimiter=limit=0.95:level=false:latency=true[m]",
                            "-map", "0:v:0", "-map", "[m]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                            "-movflags", "+faststart", str(tmp_clip),
                            "-map", "0:a", "-c", "copy", str(tmp_tracks)],
                           capture_output=True, text=True, creationflags=NOWIN, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[-200:] or f"ffmpeg exit {r.returncode}")
        os.replace(tmp_tracks, tracks)
        os.replace(tmp_clip, clip)
    finally:
        tmp_clip.unlink(missing_ok=True)
        tmp_tracks.unlink(missing_ok=True)


def single_instance() -> bool:
    ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\hunt-companion-watcher")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def obs_cost(a: dict, b: dict) -> str:
    """What OBS did between two GetStats answers, as text. OBS restarting resets its counters."""
    def diff(key: str) -> int:
        return max(int(b.get(key) or 0) - int(a.get(key) or 0), 0)
    drawn, sent = diff("renderTotalFrames"), diff("outputTotalFrames")
    share = lambda n, total: f"{n} of {total} ({n / total:.2%})" if total else "no frames"
    return (f"drawn late {share(diff('renderSkippedFrames'), drawn)}, dropped by the encoder "
            f"{share(diff('outputSkippedFrames'), sent)}, {b.get('averageFrameRenderTime') or 0:.1f} ms a frame, "
            f"{b.get('cpuUsage') or 0:.1f} % CPU")


class NvidiaMCP:
    """Client for the NVIDIA app's MCP server. The server allows only a few sessions at once and
    never frees abandoned ones ("Too many active sessions", HTTP 503), so ONE session is reused
    for the life of the process and closed (HTTP DELETE) at exit. A fresh session per call (the
    old code) used up the limit after a few polls, after which every caller got nothing."""

    def __init__(self, url: str = NV_MCP):
        self.url, self.sid, self.last_error = url, None, None
        self.lock = threading.Lock()
        self.log = logging.getLogger("nvidia")
        atexit.register(self.close)

    def _post(self, body: dict | None, method: str = "POST") -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url, data, h, method=method)
        # no proxy: the server is on localhost
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3) as r:
            txt = r.read().decode("utf-8", "replace")
            self.sid = r.headers.get("Mcp-Session-Id", self.sid)
        for line in txt.splitlines():  # plain JSON or SSE "data: {...}"
            line = line.removeprefix("data:").strip()
            if line.startswith("{"):
                return json.loads(line)
        return {}

    def _init(self):
        self.sid = None
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "hunt-companion", "version": "1"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool: str, args: dict | None = None) -> dict:
        with self.lock:
            for attempt in (0, 1):
                if not self.sid:
                    self._init()
                try:
                    res = self._post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                      "params": {"name": tool, "arguments": args or {}}})
                except urllib.error.HTTPError as e:
                    if e.code in (400, 404) and attempt == 0:  # session expired on the server: new one
                        self.sid = None
                        continue
                    raise
                if "error" in res:
                    raise RuntimeError(res["error"].get("message", res["error"]))
                r = res.get("result", {})
                return r.get("structuredContent") or json.loads(r["content"][0]["text"])
        raise RuntimeError("unreachable")

    def status(self) -> dict | None:
        """Overlay status ({'highlightsEnabled': ...}) or None; failures are logged once per reason."""
        try:
            st = self.call("nvapp_overlay_get_status")
        except Exception as e:
            msg = describe_http_error(e)
            if msg != self.last_error:
                self.log.warning("NVIDIA app MCP (%s): %s", self.url, msg)
                self.last_error = msg
            return None
        if self.last_error:
            self.log.info("NVIDIA app MCP reachable again")
            self.last_error = None
        return st

    def close(self):
        if self.sid:
            try:
                self._post(None, method="DELETE")
            except Exception:
                pass
            self.sid = None


def describe_http_error(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            body = ""
        return f"HTTP {e.code} {body}".strip()
    if isinstance(e, urllib.error.URLError):
        return f"not reachable ({e.reason})"
    return f"{type(e).__name__}: {e}"


_nvidia: NvidiaMCP | None = None


def nvidia_status() -> dict | None:
    """NVIDIA app MCP server (best effort): is Highlights on? Returns the status dict or None."""
    global _nvidia
    if _nvidia is None:
        _nvidia = NvidiaMCP()
    return _nvidia.status()


@dataclass
class Copy:
    src: Path
    size: int = -1
    since: float = 0.0


@dataclass
class Save:
    requested: float
    prev: str | None
    stems: list[str] = field(default_factory=list)
    own: bool = False  # clips of our own (stems name them), not the sound for an NVIDIA clip
    path: Path | None = None
    size: int = -1
    since: float = 0.0


class Watcher:
    def __init__(self, a):
        self.a = a
        self.raw = a.dirs.raw
        self.obs_dir = self.raw / "obs"
        self.obs_dir.mkdir(parents=True, exist_ok=True)
        self.seen: set[str] = set()
        self.copies: list[Copy] = []
        self.saves: list[Save] = []
        self.last_save: tuple[float, Path] | None = None  # (time, stored file) of the last finished save
        self.game_on = False
        self.cl = None
        hd = gamelog.hunt_dir()
        self.live = gamelog.LiveLog(hd / "Game.log") if hd else None
        self.match_start = None
        self.in_match: bool | None = None  # None = unknown (no live Game.log yet)
        self.match_ended = 0.0
        self.cfg_mtime = None
        full = config.load(a.base)
        self.cfg, self.cap, self.sum_cfg, self.ov_cfg = full["watcher"], full["capture"], full["summary"], full["overlay"]
        self.highlights_ok: bool | None = None  # NVIDIA Highlights usable? (None = unknown)
        self.rec: dict | None = None        # full-match recording in progress
        self.rec_stop_at = 0.0
        self.watch: dict | None = None      # the summary page being watched until it is drawn
        self.hk: hotkey.Hotkey | None = None
        self.hk_failed: str | None = None    # hotkey another program owns (warned once)
        self.hk_use = "summary"              # what the held key does: "summary" or "keep"
        self.keys: queue.SimpleQueue[str] = queue.SimpleQueue()  # presses, as the use the key had then
        self.deaths_due: list[datetime] = []  # deaths whose clip is saved once EVENT_AFTER_END has passed
        self.own_idx = 0
        self.obs_stats: dict | None = None   # OBS's frame counters at match start
        self.summary_busy = False
        self.overlay: subprocess.Popen | None = None
        self.kd = {"kills": 0, "deaths": 0, "session_kills": 0, "session_deaths": 0}
        self.death_times: list[datetime] = []  # this match's death screens (for the live counter)
        self.counter_shown = False
        self.step_errors: dict[str, float] = {}  # poll step -> when its failure was last logged
        self.reload_config()

    # ---- settings (config.json, CLI flags win) --------------------------------------------------
    def reload_config(self):
        try:
            m = config.path(self.a.base).stat().st_mtime
        except OSError:
            m = None
        if m == self.cfg_mtime:
            return
        first = self.cfg_mtime is None and m is not None
        self.cfg_mtime = m
        full = config.load(self.a.base)
        self.cfg, self.cap, self.sum_cfg, self.ov_cfg = full["watcher"], full["capture"], full["summary"], full["overlay"]
        if not first:
            log.info("settings reloaded: OBS %s", "off" if self.no_obs else "on")

    @property
    def no_obs(self) -> bool:
        return self.a.no_obs or not self.cfg["use_obs"]

    @property
    def keep_buffer(self) -> bool:
        return self.a.keep_buffer or self.cfg["keep_buffer"]

    # ---- OBS -----------------------------------------------------------------------------------
    def client(self):
        if self.cl is not None:
            try:
                self.cl.send("GetReplayBufferStatus", raw=True)
                return self.cl
            except Exception:
                self.cl = None
        self.cl = oc.connect()
        return self.cl

    def archive_matches(self):
        """Keep our own match record + compressed log copies (Hunt rotates and deletes its logs)."""
        def work():
            try:
                gamelog.all_matches(self.a.dirs.log_cache, self.a.dirs.data)
            except Exception as e:
                log.warning("match archive: %s", e)
        threading.Thread(target=work, daemon=True).start()

    @property
    def record_matches(self) -> bool:
        """Record whole matches (manual mode)? auto = only when nothing else makes clips."""
        mode = self.cap["record_matches"]
        return mode == "on" or (mode == "auto" and self.highlights_ok is False and not self.moments)

    @property
    def moments(self) -> bool:
        """Make clips of our own from the replay buffer? Never next to NVIDIA's: each death would be there twice."""
        return self.cap["moments"] and not self.no_obs and self.highlights_ok is False

    def game_started(self):
        log.info("Hunt is running")
        self.kd = dict.fromkeys(self.kd, 0)  # a session is one run of Hunt
        self.archive_matches()  # Hunt has just moved the previous Game.log into LogBackups
        st = nvidia_status()
        # no NVIDIA app (AMD/Intel GPU) or Highlights off -> clips can't come from NVIDIA
        self.highlights_ok = bool(st and st.get("highlightsEnabled", True))
        if st and not st.get("highlightsEnabled", True):
            log.warning("NVIDIA Highlights is OFF in the NVIDIA app - no clips from NVIDIA")
        if self.moments:
            log.info("clips from OBS's replay buffer: every death, kills with %s", self.cap["keep_key"] or "no key set")
        if self.record_matches:
            log.info("full-match recording is on (%s, %s quality): mark kills in the app's match timeline",
                     self.cap["record_matches"], self.cap["quality"])
        if self.no_obs and not self.record_matches:
            return
        try:
            self.cl = oc.ensure_running(start_replay=not self.no_obs)
        except Exception as e:
            log.error("OBS: %s", e)

    # ---- full-match recording (manual mode) ---------------------------------------------------
    def start_recording(self, log_start: datetime, map_id: str | None):
        if not self.record_matches or self.rec:
            return
        cl = self.client()
        try:
            if cl is None:
                cl = self.cl = oc.ensure_running(start_replay=not self.no_obs)
            if cl.send("GetRecordStatus", raw=True).get("outputActive"):
                log.warning("OBS is already recording (started by hand?) - not touching it")
                return
            cl.send("StartRecord", raw=True)
            # second 0 of the file ~ now; the app's audio alignment absorbs the small start delay
            self.rec = {"id": f"{log_start:%Y-%m-%d_%H%M%S}", "wall": datetime.now(), "log_start": log_start,
                        "map": map_id}
            log.info("recording the match (OBS StartRecord)")
            self.show("Recording the match", "info")
        except Exception as e:
            log.error("could not start the match recording: %s", e)

    def stop_recording(self, why: str):
        rec, self.rec, self.rec_stop_at = self.rec, None, 0.0
        if not rec:
            return
        try:
            out = self.client().send("StopRecord", raw=True).get("outputPath")
        except Exception as e:
            log.error("could not stop the match recording: %s", e)
            return
        log.info("match recording stopped (%s)", why)
        self.show("Recording stopped", "info", why)
        if out:
            threading.Thread(target=self._store_recording, args=(Path(out), rec), daemon=True).start()

    def _store_recording(self, src: Path, rec: dict):
        from hunt_companion.capture import recordings
        size, since = -1, time.time()
        for _ in range(120):  # OBS finishes writing (mkv) a moment after StopRecord returns
            s = src.stat().st_size if src.exists() else -1
            if s != size:
                size, since = s, time.time()
            elif s > 0 and time.time() - since > 2:
                break
            time.sleep(0.5)
        try:
            dst = recordings.store(self.a.dirs.media, src, rec["id"], rec["wall"], rec["map"], rec["log_start"],
                                      oc.OBS_ENCODERS.get(oc.gpu_vendor(), "?"), self.cap["quality"])
            log.info("  recording -> raw\\matches\\%s (%.2f GB)", dst.name, dst.stat().st_size / 1e9)
        except Exception as e:
            log.error("  could not store the recording %s: %s", src, e)
        recordings.apply_rules(self.a.dirs.media, self.cap)

    def game_stopped(self):
        log.info("Hunt closed")
        self.in_match = None
        self.archive_matches()
        self.stop_recording("Hunt closed")
        self.finish_moments()
        if self.no_obs or self.keep_buffer:
            return
        cl = self.client()
        try:
            if cl and cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
                cl.send("StopReplayBuffer", raw=True)
                log.info("replay buffer stopped")
        except Exception as e:
            log.warning("could not stop replay buffer: %s", e)

    def request_save(self, stem: str):
        now = time.time()
        for s in self.saves:  # a save is already on its way: share it
            if now - s.requested < SHARE_WINDOW:
                s.stems.append(stem)
                return
        if self.last_save and now - self.last_save[0] < SHARE_WINDOW:
            self.store_obs(self.last_save[1], stem, link=True)
            return
        if self.no_obs:
            return
        cl = self.client()
        try:
            if not cl or not cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
                log.warning("  OBS replay buffer not running - NVIDIA clip only")
                return
            try:
                prev = cl.send("GetLastReplayBufferReplay", raw=True).get("savedReplayPath")
            except Exception:
                prev = None
            cl.send("SaveReplayBuffer", raw=True)
            self.saves.append(Save(now, prev, [stem]))
            log.info("  OBS SaveReplayBuffer sent")
        except Exception as e:
            log.error("  OBS save failed: %s", e)

    def poll_saves(self):
        now = time.time()
        for s in list(self.saves):
            if now - s.requested > SAVE_TIMEOUT:
                log.error("  OBS replay never appeared for %s", ", ".join(s.stems))
                self.saves.remove(s)
                continue
            if s.path is None:
                try:
                    p = self.client().send("GetLastReplayBufferReplay", raw=True).get("savedReplayPath")
                except Exception:
                    continue
                if not p or p == s.prev:
                    continue
                s.path = Path(p)
            size = s.path.stat().st_size if s.path.exists() else -1
            if size != s.size or size <= 0:
                s.size, s.since = size, now
                continue
            if now - s.since < 1.0:
                continue
            if s.own:
                self.saves.remove(s)
                # a thread: ffmpeg takes about a second, and Game.log and the keys are read meanwhile
                threading.Thread(target=self._store_own, args=(s.path, s.stems), daemon=True).start()
                continue
            first = self.store_obs(s.path, s.stems[0], link=False)
            if not self.cfg["keep_obs_video"]:
                strip_video(first)  # before linking, so every linked name gets the small file
            for stem in s.stems[1:]:
                self.store_obs(first, stem, link=True)
            self.last_save = (s.requested, first)
            self.saves.remove(s)

    def store_obs(self, src: Path, stem: str, link: bool) -> Path:
        dst = self.obs_dir / f"{stem}.obs.mkv"
        if dst.exists():
            log.info("  OBS replay already stored: %s", dst.name)
            return dst
        if link:
            hard_link(src, dst)
        else:
            shutil.move(str(src), dst)
        log.info("  OBS replay -> raw\\obs\\%s", dst.name)
        return dst

    # ---- our own clips (capture.moments) --------------------------------------------------------
    def save_moment(self, t: datetime, kill: bool) -> bool:
        """Save the replay buffer as a clip whose event was at t. False when OBS can't."""
        self.own_idx += 1
        stem = Path(obs_clip_name(t, self.own_idx, kill)).stem
        for s in self.saves:  # OBS saves one replay at a time and only tells us the last one
            if s.own:
                s.stems.append(stem)
                return True
        cl = self.client()
        try:
            if not cl or not cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
                log.warning("  OBS replay buffer not running - no clip")
                return False
            try:
                prev = cl.send("GetLastReplayBufferReplay", raw=True).get("savedReplayPath")
            except Exception:
                prev = None
            cl.send("SaveReplayBuffer", raw=True)
        except Exception as e:
            log.error("  OBS save failed: %s", e)
            return False
        self.saves.append(Save(time.time(), prev, [stem], own=True))
        log.info("  OBS SaveReplayBuffer sent")
        return True

    def _store_own(self, replay: Path, stems: list[str]):
        first = self.raw / f"{stems[0]}.mp4"
        tracks = self.obs_dir / f"{stems[0]}.obs.mkv"
        try:
            make_clip(replay, first, tracks)
            for stem in stems[1:]:  # two moments in one replay: a name each, one copy on disk
                hard_link(tracks, self.obs_dir / f"{stem}.obs.mkv")
                hard_link(first, self.raw / f"{stem}.mp4")
            if self.cfg["keep_obs_video"]:
                shutil.move(replay, tracks)
            else:
                replay.unlink()
        except Exception as e:  # the replay stays in obs_buffer
            log.error("  could not make a clip from %s: %s", replay.name, e)
            self.show("Clip not saved", "warn", str(e)[:80])
            return
        log.info("  OBS replay -> raw\\%s (%.0f MB)", first.name, first.stat().st_size / 1e6)
        self.show("Clip saved", "info", "kill" if any(name_is_kill(s) for s in stems) else "death")

    def on_death(self, t: datetime):
        if not self.moments:
            return
        self.count("deaths")
        if (datetime.now() - t).total_seconds() < MOMENT_LATE:
            self.deaths_due.append(t)

    def poll_moments(self, force: bool = False):
        """Save the deaths whose aftermath is in the buffer, so they end like NVIDIA's clips."""
        ready = timedelta(seconds=EVENT_AFTER_END)
        for t in [t for t in self.deaths_due if force or datetime.now() - t >= ready]:
            self.deaths_due.remove(t)
            self.save_moment(t, kill=False)

    def on_keep_key(self):
        # named as if the kill was EVENT_AFTER_END before the clip's end, where NVIDIA's clips have it
        if self.save_moment(datetime.now() - timedelta(seconds=EVENT_AFTER_END), kill=True):
            log.info("keep key")
            self.count("kills")
        else:
            self.show("Nothing saved", "warn", "OBS's replay buffer isn't running")

    def finish_moments(self):
        """Hunt closed: save what is due and let OBS finish, before the buffer stops."""
        self.poll_moments(force=True)
        until = time.time() + CLOSE_WAIT
        while any(s.own for s in self.saves) and time.time() < until:
            self.poll_saves()
            time.sleep(POLL)

    def log_obs_cost(self, started: bool):
        """One line per match with what OBS says it cost: frames it drew late (the GPU had no time left)
        and frames its encoder dropped."""
        before, self.obs_stats = self.obs_stats, None
        if self.no_obs or self.cl is None:
            return
        try:
            st = self.cl.send("GetStats", raw=True)
        except Exception as e:
            log.info("OBS stats: %s", e)
            return
        if started:
            self.obs_stats = st
        elif before:
            log.info("OBS in this match: %s", obs_cost(before, st))

    # ---- NVIDIA clips --------------------------------------------------------------------------
    def remove_original(self, src: Path) -> None:
        """With watcher.remove_nvidia_original on, delete NVIDIA's file once raw\\ holds a copy of the same
        size. Permanent (not the Recycle Bin): the clip itself stays in raw\\. Clips deleted in the app
        have no copy in raw\\, so their NVIDIA file is never touched."""
        if not self.cfg.get("remove_nvidia_original"):
            return
        dst = self.raw / src.name
        try:
            if dst.is_file() and dst.stat().st_size == src.stat().st_size > 0:
                src.unlink()
                log.info("  removed NVIDIA's copy: %s", src.name)
        except OSError as e:  # NVIDIA may still hold it; the next start tries again
            log.warning("  could not remove NVIDIA's copy of %s: %s", src.name, e)

    def deleted_in_app(self) -> set[str]:
        """Clips the user deleted in the app: don't copy them back from NVIDIA's temp folder."""
        try:
            return set(json.loads((self.a.dirs.app_cache / "deleted.json").read_text("utf-8")))
        except (OSError, ValueError):
            return set()

    def scan(self, initial=False):
        if not self.a.watch_dir.exists():
            return
        for p in self.a.watch_dir.iterdir():
            if p.name in self.seen or not p.is_file():
                continue
            self.seen.add(p.name)
            if not NAME_RE.search(p.name):  # never select clips by glob, see CLAUDE.md
                continue
            if initial:
                if not (self.raw / p.name).exists() and p.name not in self.deleted_in_app():
                    log.info("backfill (missing from raw): %s", p.name)
                    self.copies.append(Copy(p))
                else:
                    self.remove_original(p)
                continue
            log.info("new clip: %s", p.name)
            self.count_clip(p.name)
            self.request_save(p.stem)
            self.copies.append(Copy(p))

    def poll_copies(self):
        now = time.time()
        for c in list(self.copies):
            try:
                size = c.src.stat().st_size
            except FileNotFoundError:
                log.warning("  clip vanished before it could be copied: %s", c.src.name)
                self.copies.remove(c)
                continue
            if size != c.size or size == 0:
                c.size, c.since = size, now
                continue
            if now - c.since < STABLE:
                continue
            dst = self.raw / c.src.name
            try:
                if not dst.exists():
                    shutil.copy2(c.src, dst)
                    if dst.stat().st_size != size:
                        raise OSError("size mismatch after copy")
                    log.info("  copied -> raw\\%s", dst.name)
                    m = NAME_RE.search(c.src.name)
                    self.show("Clip saved", "info", m[8] if m else None)
                self.remove_original(c.src)
            except OSError as e:  # NVIDIA may still hold the file; try again later
                log.warning("  copy failed (%s), retrying", e)
                dst.unlink(missing_ok=True)
                c.size = -1
                continue
            self.copies.remove(c)

    # ---- Game.log (match context) ---------------------------------------------------------------
    def poll_log(self):
        if not self.live:
            return
        for kind, t, mp in self.live.poll():
            name = gamelog.MAP_NAMES.get(mp or "", mp or "?")
            if kind == "start":
                self.match_start = t
                self.in_match = True
                log.info("match started: %s", name)
                self.show("Match started", "info", name)
                self.kd.update(kills=0, deaths=0)
                self.death_times = []
                self.set_counter(True)
                if self.rec:  # previous match never logged an end
                    self.stop_recording("next match started")
                self.start_recording(t, mp)
                self.log_obs_cost(started=True)
            elif kind == "end":
                mins = (t - self.match_start).total_seconds() / 60 if self.match_start else 0
                log.info("match ended: %s (%.1f min)", name, mins)
                self.match_start = None
                self.in_match = False
                self.match_ended = time.time()
                self.log_obs_cost(started=False)
                if self.rec:  # keep the moments right after the end (extraction, death aftermath)
                    self.rec_stop_at = time.time() + REC_TAIL
            elif kind == "death":
                log.info("death screen (%s)", name)
                self.death_times.append(t)
            elif kind == "died":
                log.info("died (%s)", name)
                self.on_death(t)
            elif kind == "summary":
                lag = (datetime.now() - t).total_seconds()
                log.info("summary screen (seen %.1f s after Game.log's line)", lag)
                if self.summary_done():
                    log.info("summary: already read for this match")
                elif self.sum_cfg["mode"] == "auto":
                    if self.watch is None:
                        self.watch = {"next": time.time(), "until": time.time() + SUMMARY_WAIT, "frames": []}
                elif self.sum_cfg["hotkey"]:
                    self.show(f"Press {self.sum_cfg['hotkey']} to read the summary", "key",
                              "XP, Hunt Dollars and kills")
            elif kind == "summary_end":
                if self.watch is not None:
                    self.finish_watch("the summary closed before it finished drawing")
                self.set_counter(False)  # back in the menus
        self.sync_hotkey()

    # ---- hotkey: keep the last 45 s in a match, read the summary outside one ---------------------
    def sync_hotkey(self):
        """Hold the key that is useful right now: a held key is taken from every program. In a match that
        is the keep key, and only with moments on; else the summary key while Hunt runs."""
        if self.game_on and self.in_match is None and self.live:
            # started while Hunt runs: the live log reads the existing file silently, so ask it once.
            # Independent of the hotkey: without one the counter still needs the match state.
            ms = gamelog.parse_file(self.live.path)
            self.in_match = bool(ms) and ms[-1].end is None
            if self.in_match:
                self.match_start = ms[-1].start
                self.death_times = list(ms[-1].death_screens)
                self.set_counter(True)
        use = "keep" if self.in_match else "summary"
        key = (self.cap["keep_key"] if self.moments else "") if use == "keep" else self.sum_cfg["hotkey"]
        want = key if key and self.game_on else None
        self.hk_use = use  # both may be the same key, which then stays registered
        if self.hk is None:
            if want is None:
                return
            self.hk = hotkey.Hotkey(lambda: self.keys.put(self.hk_use))
        if want == self.hk.current:
            return
        if self.hk.set(want) or not want:
            self.hk_failed = None
            if want:
                log.info("%s hotkey %s ready", use, want)
        elif self.hk_failed != want:
            self.hk_failed = want
            log.warning("%s hotkey %s is taken by another program: pick another one in Settings", use, want)

    # ---- post-match summary (hotkey + OCR) -----------------------------------------------------

    def grab(self) -> tuple[bytes, str, datetime] | None:
        shot = screenshot.grab(None if self.no_obs else self.client())
        return (shot[0], shot[1], datetime.now()) if shot else None

    def step_watch(self, now: float):
        """One look at the summary page being watched: read it once it is drawn."""
        w = self.watch
        w["next"] = now + SUMMARY_STEP
        if self.in_match:  # a new match started: the summary is gone
            self.watch = None
            return
        shot = self.grab()
        if shot:
            w["frames"] = (w["frames"] + [shot])[-2:]  # the newest two, in memory only
            if len(w["frames"]) == 2 and summary.ready(shot[0], w["frames"][0][0]):
                self.finish_watch(None)
                return
        if now >= w["until"]:
            self.finish_watch(f"not drawn after {SUMMARY_WAIT:.0f} s")

    def summary_done(self) -> bool:
        """The match on the summary screen already has its core values saved (summary.complete)."""
        if not self.live:
            return False
        match = summary.pick_match(datetime.now(), gamelog.parse_file(self.live.path))
        return match is not None and summary.complete(summary.load(self.a.dirs.data).get(match.id))

    def finish_watch(self, why: str | None):
        frames = self.watch["frames"] if self.watch else []
        self.watch = None
        if why:
            log.info("summary: %s", why)
        if frames:
            self.start_read(frames)

    def on_summary_key(self):
        """Hotkey: read the summary page now (with the frame before it, if it was being watched)."""
        self.poll_log()
        if self.in_match:
            self.show("Not on the summary screen", "warn", "the match is still running")
            return
        frames = self.watch["frames"][-1:] if self.watch else []
        self.watch = None
        shot = self.grab()
        if not shot:
            log.warning("summary: no screenshot (Hunt's window not found or black)")
            self.show("No screenshot", "warn", "Hunt's window wasn't found")
            return
        self.start_read(frames + [shot])

    def start_read(self, frames: list):
        if self.summary_busy:
            return
        self.summary_busy = True
        # the screenshots are in memory from here on, so the player can leave the summary screen
        self.show("Summary captured", "info", "you can leave the screen, reading it now")
        threading.Thread(target=self._read_summary, args=(frames,), daemon=True).start()

    def _ocr_lang(self) -> str:
        lang = ""
        if self.live:
            with open(self.live.path, "rb") as f:
                lang = summary.OCR_LANG.get(summary.game_language(f.read(1 << 20)) or "", "")
        if lang and lang not in ocr.available_languages():
            lang = ""  # fall back to the user's profile languages
        return lang

    def _read_summary(self, frames: list):
        """OCR the newest frame (and, when it isn't fully drawn, the one before it to confirm the
        counting numbers), then store the values with their match."""
        image, source, taken = frames[-1]
        try:
            lang, t0, n = self._ocr_lang(), time.time(), 0

            def read(img: bytes) -> dict:
                nonlocal n, lang
                res = ocr.read(img, lang, summary.OCR_SCALES, norm_height=1080)
                if res:
                    for part, x, y, h in summary.crops(img):
                        res += summary.shifted(ocr.read(part, lang, (2.0,)), x, y, h, res[0].width, res[0].height)
                n += sum(len(r.lines) for r in res)
                lang = res[0].lang if res else lang
                return summary.parse(res, img)  # the OCR words (names included) end here

            drawn = summary.ready(image)
            values = read(image)
            if not drawn:
                before = read(frames[-2][0]) if len(frames) > 1 else {}
                values = summary.settled(values, before)
            frames.clear()
            del image
            glog = self.live.path if self.live else None
            match = summary.pick_match(taken, gamelog.parse_file(glog)) if glog else None
            log.info("summary: %s screenshot%s, %s OCR %.1fs, %d lines -> %s", source,
                     "" if drawn else " (still drawing)", lang, time.time() - t0, n,
                     ", ".join(f"{k} {v}" for k, v in values.items()) or "nothing")
            if not values:
                key = self.sum_cfg["hotkey"]
                self.show("Nothing read", "warn", f"on the summary page, press {key} to try again" if key
                          else "is the summary screen open?")
            elif match is None:
                log.warning("summary: no finished match before %s", taken)
                self.show("No match to add it to", "warn", "no finished match in Game.log")
            else:
                summary.save(self.a.dirs.data, match.id, values, taken)
                self.show("Summary saved", "ok", summary.describe(values))
                if not self.in_match:  # the counter still holds this match
                    self.kd = summary.correct_counter(self.kd, values)
                    self.send_counter()
        except Exception as e:
            log.error("summary: %s", e)
            self.show("Couldn't read the summary", "warn", str(e)[:80])
        finally:
            self.summary_busy = False

    # ---- status overlay --------------------------------------------------------------------------
    def sync_overlay(self):
        want = self.game_on and (self.ov_cfg["notes"] or self.ov_cfg["counter"])
        alive = self.overlay is not None and self.overlay.poll() is None
        if want and not alive:
            try:
                self.overlay = subprocess.Popen([sys.executable, "-m", "hunt_companion", "overlay"], cwd=ROOT,
                                                stdin=subprocess.PIPE, creationflags=NOWIN)
                log.info("status overlay on")
            except OSError as e:
                log.warning("status overlay: %s", e)
                self.overlay = None
            self.send_counter()  # a restarted overlay gets the counter back
        elif not want and alive:
            self.close_overlay()
        elif alive and self.counter_shown and not self.ov_cfg["counter"]:
            self.send({"counter": None})  # switched off in Settings

    def count_clip(self, name: str):
        """A new NVIDIA clip during a match: a death when it claims a death screen that opened with
        it (one screen, one death, so both clips of a trade don't count as deaths), else a kill."""
        if not self.in_match and not (self.match_ended and time.time() - self.match_ended < 30):
            return
        m = NAME_RE.search(name)
        j = gamelog.claim_death_screen(clip_time(name), int(m[7]), name_is_kill(m[8]), self.death_times)
        death = j is not None
        if death:
            del self.death_times[j]
        self.count("deaths" if death else "kills")

    def count(self, what: str):
        self.kd[what] += 1
        self.kd["session_" + what] += 1
        self.send_counter()

    def set_counter(self, on: bool):
        self.counter_shown = on
        self.send_counter()

    def send_counter(self):
        if self.counter_shown and self.ov_cfg["counter"]:
            self.send({"counter": dict(self.kd)})
        else:
            self.send({"counter": None})

    def close_overlay(self):
        ov, self.overlay = self.overlay, None
        if ov and ov.poll() is None:
            try:
                ov.stdin.close()  # the overlay exits when its stdin closes
            except OSError:
                pass

    def show(self, text: str, kind: str = "info", sub: str | None = None):
        """One note on the status overlay (when notes are on)."""
        if self.ov_cfg["notes"]:
            self.send({"text": text, "kind": kind, "sub": sub})

    def send(self, msg: dict):
        ov = self.overlay
        if not ov or ov.poll() is not None:
            return
        try:
            ov.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            ov.stdin.flush()
        except (OSError, ValueError):  # ValueError: close_overlay closed stdin first
            self.overlay = None

    # ---- poll loop -------------------------------------------------------------------------------
    def run_step(self, step: str, fn, *args):
        """Run one step of the poll loop. An exception is logged (once a minute per step) and the
        loop keeps going, so a replay OBS still holds or a malformed config can't end the watcher."""
        try:
            return fn(*args)
        except Exception as e:
            self.step_failed(step, e)
            return None

    def step_failed(self, step: str, e: Exception) -> None:
        now = time.time()
        if now - self.step_errors.get(step, 0.0) < ERROR_LOG_EVERY:
            return
        self.step_errors[step] = now
        log.error("%s: %s", step, e, exc_info=True)

    def run(self):
        log.info("watching %s", self.a.watch_dir)
        log.info("output    %s (app files in %s)", self.a.dirs.media, self.a.dirs.app)
        self.run_step("backfill scan", self.scan, True)
        if not processes.running(oc.HUNT_EXE):
            self.archive_matches()  # after an update this reads every log again: do it before Hunt starts
        last_game = 0.0
        while True:
            now = time.time()
            # while Hunt runs, Game.log is read every POLL: the summary screen may only stay open
            # for a few seconds (4 s measured), and reading the new bytes costs a stat and a read
            if self.game_on or now - last_game >= GAME_POLL:
                self.run_step("Game.log", self.poll_log)
            if now - last_game >= GAME_POLL:
                last_game = now
                self.run_step("settings", self.reload_config)
                try:
                    on = self.a.assume_game or processes.running(oc.HUNT_EXE)
                except Exception as e:
                    self.step_failed("Hunt process", e)
                    on = None
                if on is not None:
                    if on and not self.game_on:
                        self.game_on = True
                        self.run_step("Hunt start", self.game_started)
                    elif not on and self.game_on:
                        self.game_on = False
                        self.run_step("Hunt stop", self.game_stopped)
                self.run_step("overlay", self.sync_overlay)
                self.run_step("hotkey", self.sync_hotkey)
            while not self.keys.empty():
                if self.keys.get() == "keep":
                    self.run_step("keep key", self.on_keep_key)
                else:
                    self.run_step("summary key", self.on_summary_key)
            self.run_step("deaths", self.poll_moments)
            if self.watch and now >= self.watch["next"]:
                self.run_step("summary", self.step_watch, now)
            if self.rec_stop_at and now >= self.rec_stop_at:
                self.run_step("recording", self.stop_recording, "match ended")
            self.run_step("scan", self.scan)
            self.run_step("OBS saves", self.poll_saves)
            self.run_step("copies", self.poll_copies)
            time.sleep(POLL)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch-dir", type=Path, default=NV_DIR, help="NVIDIA Highlights folder")
    ap.add_argument("--base", type=Path, help="one folder holding everything (test instances); default: "
                                              "Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion")
    # defaults come from config.json (Settings in the app); these flags override it
    ap.add_argument("--no-obs", action="store_true",
                    help="don't use OBS at all (NVIDIA clips only, with voices)")
    ap.add_argument("--keep-buffer", action="store_true", help="leave the replay buffer on when Hunt closes")
    ap.add_argument("--assume-game", action="store_true", help=argparse.SUPPRESS)  # testing without Hunt
    a = ap.parse_args()

    a.dirs = appdirs.resolve(a.base)
    a.dirs.logs.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = logging.handlers.RotatingFileHandler(a.dirs.logs / "watcher.log", maxBytes=2_000_000, backupCount=3,
                                              encoding="utf-8")
    handlers: list[logging.Handler] = [fh]
    if sys.stdout:  # None under pythonw
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        handlers.append(logging.StreamHandler(sys.stdout))
    for h in handlers:
        h.setFormatter(fmt)
    logging.basicConfig(level=logging.INFO, handlers=handlers)

    if not single_instance():
        log.info("watcher already running - exiting")
        return
    processes.stay_out_of_the_way()
    try:
        Watcher(a).run()
    except KeyboardInterrupt:
        log.info("stopped")
    except Exception:
        log.exception("watcher crashed")
        raise


if __name__ == "__main__":
    main()
