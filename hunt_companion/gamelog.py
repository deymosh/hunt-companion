"""Read Hunt: Showdown's Game.log (+ LogBackups) into matches: map, start, end, death screens.

Hunt has no API and no longer writes match stats to attributes.xml (removed 2024), but Game.log
(read passively, no anti-cheat concern) has, per match (validated on 46 logs / 49 NVIDIA clips):
  - "Log Started at Wed Dec  9 00:27:17 2026 (UTC+1)" header: LOCAL time + UTC offset. Line stamps
    "<HH:MM:SS>" are UTC; one backwards jump per UTC midnight.
  - PrepareLevel 'levels/<map>'          map being loaded
  - eLS_Game(7) from eLS_Loading(12)     match start (in the map)
  - eLS_Leaving(10) from eLS_Game(7)     match end (extract / dead / leave); missing on alt-F4
  - death/StateMachine started            death screen: every "Has muerto" clip within 0-1 s, but also
                                          downs that got revived, and it reopens when you go back from
                                          spectating a teammate to your own body (superset of real deaths)
  - Client_OnCombatLogReceived           the server's account of your death, next to the screen it opens
Kills are NOT in the log - NVIDIA Highlights stays the kill trigger.

  python gamelog.py            # print the matches found
"""
from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

HEADER_RE = re.compile(r"Log Started at \w{3} (\w{3}) +(\d+) (\d\d):(\d\d):(\d\d) (\d{4}) \(UTC([+-]\d+)(?::(\d\d))?\)")
STAMP_RE = re.compile(rb"^<(\d\d):(\d\d):(\d\d)>")
MAP_RE = re.compile(rb"PrepareLevel 'levels/([^']+)'")
START_MARK = b"entering state eLS_Game(7) from eLS_Loading(12)"
END_MARK = b"entering state eLS_Leaving(10) from eLS_Game(7)"
DEATH_MARK = b"Starting UI state machine 'death/StateMachine'"
# Sent to you when you die, 0 to 1 s from the death screen it opens. On 292 openings with NVIDIA clips to
# compare, it came with 196 of 197 deaths and with none of the 95 re-openings (docs/internals.md).
COMBAT_LOG_MARK = b"CUIOnlineManager::Client_OnCombatLogReceived"
COMBAT_LOG_GAP = 1.0  # s
DEATH_STOP = b"Stopping UI state machine 'death/StateMachine'"
# The post-match summary screen; it opens 17-30 s after the match end (docs/internals.md).
SUMMARY_MARK = b"Starting UI state machine 'post_match_summary/StateMachine'"
SUMMARY_STOP = b"Stopping UI state machine 'post_match_summary/StateMachine'"
# Every match ends with "Client_OnDisconnect(... reasonType='X')": UserRequested (you left the mission:
# after a death, team wipe or not), MissionRequested (the server ended it: you extracted),
# GameSessionEnded, Unknown (an error, e.g.
# an EAC auth failure that kicks you out 3 s after loading in - not a real match).
DISC_RE = re.compile(rb"Client_OnDisconnect\(cause=\d+, desc='([^']*)'\) : reasonType='([^']*)'")
# Context without names: the server region (logged when the game starts) and the number of players in
# the session. In the menu that count is your party (1-3); in the match it is the lobby. The same
# lines name the players, which we never store.
REGION_RE = re.compile(rb"Found region in config: (\w+)")
SESSION_RE = re.compile(rb"UpdatePartnerPlayers: Number of players in session: (\d+)")
# The menu lobby a match was started from: its last "GotoDeepLinkingTarget(Lobby, X)" line. The same line
# also names menu pages (PostMatchSummary, TeamDetails), which aren't in MODES and are skipped.
LOBBY_RE = re.compile(rb"GotoDeepLinkingTarget\(Lobby, (\w+)\)")
MODES = {b"BountyHuntLobby": "hunt", b"BountyClashLobby": "clash", b"QuickplayLobby": "quickplay",
         b"TrainingLobby": "training", b"ShootingRangeLobby": "range"}
RANGE_MAP = "shooting"  # the shooting range's level id: it loads like a match but isn't one
# The wait before a match (see Wait).
SEARCH_MARK = b"CMatchMaking::Request response"
CANCEL_MARK = b"CMatchMaking::CancelRequest"
FOUND_MARK = b"CMatchMaking::OnResult err = 0"
READY_RE = re.compile(rb"CGameLobby::DoSetReadiness\(\).*ready=([01])")
LOADING_MARK = b"Starting UI state machine 'loading/StateMachine'"
DEATH_DEDUPE = 5.0 # s: the death screen can re-open seconds apart for one death
ABORTED_MIN = 1.0   # min: shorter with no death screen = never really played (failed join, instant leave)
SHORT_MIN = 3.0     # min: real but short (usually an early death), flagged in the UI
# s: a MissionRequested end within this long of the death UI closing is a death, not an extraction. On
# 177 MissionRequested and 312 UserRequested matches the last death UI closed 46 s or more before an
# extraction and 19 s or less before leaving dead; no MissionRequested match ended with it open.
EXTRACT_DEATH_GAP = 30.0
CACHE_VERSION = "v5"
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
# Level ids seen in logs -> map names. colorado = Mammon's Gulch is confirmed; the others are the
# commonly reported ids (not stated in the log itself).
MAP_NAMES = {"colorado": "Mammon's Gulch", "cemetery": "Stillwater Bayou", "civilwar": "Lawson Delta",
             "creek": "DeSalle"}

NOT_PLAYED = ("aborted", "range")  # Match.kind values that are listed but never counted


class Wait:
    """The wait before a match, fed the menu's log lines: from when you start searching for a team or
    ready up, whichever is first, to the loading screen. Un-readying or cancelling a search starts it
    over. The search alone (Request response to OnResult) misses most of it: 357 of 975 matches had
    one (a full party has none), and after it you still ready up and wait for the match to load."""

    def __init__(self) -> None:
        self.since: datetime | None = None
        self.cancelled = False
        self.loading: datetime | None = None

    def feed(self, line: bytes, t: datetime) -> None:
        if LOADING_MARK in line:
            self.loading = t
        elif CANCEL_MARK in line:
            self.cancelled = True  # also logged when a search succeeds, right before its OnResult
        elif FOUND_MARK in line:
            self.cancelled = False
        elif SEARCH_MARK in line:
            self._begin(t)
        elif b"DoSetReadiness" in line and (m := READY_RE.search(line)):
            if m[1] == b"1":
                self._begin(t)
            else:
                self.since = None

    def _begin(self, t: datetime) -> None:
        if self.since is None or self.cancelled:
            self.since = t
        self.cancelled = False

    def seconds(self) -> int | None:
        if self.since is None or self.loading is None or self.loading < self.since:
            return None
        return int((self.loading - self.since).total_seconds())


@dataclass
class Match:
    start: datetime
    map: str | None
    end: datetime | None = None
    death_screens: list[datetime] = field(default_factory=list)
    end_reason: str | None = None   # reasonType of the last disconnect (see DISC_RE)
    end_desc: str | None = None
    # every opening of the death UI as (start, stop); stop = match end when no stop line was logged.
    # Not deduplicated: used to confirm that a dark video run really is the death screen.
    death_ui: list[tuple[datetime, datetime]] = field(default_factory=list)
    region: str | None = None       # matchmaking region, e.g. "eu"
    squad: int | None = None        # party size when the match started (1 = solo)
    lobby: int | None = None        # most players seen in the session during the match
    mode: str | None = None         # a MODES value; None when no lobby was opened first (a reconnect)
    wait: int | None = None         # s from searching or readying up to the loading screen (see Wait)

    @property
    def map_name(self) -> str:
        return MAP_NAMES.get(self.map or "", (self.map or "unknown map").title())

    @property
    def minutes(self) -> float | None:
        return (self.end - self.start).total_seconds() / 60 if self.end else None

    @property
    def kind(self) -> str:
        """normal | short (< SHORT_MIN, counted) | aborted (error / never played: not counted) |
        range (the shooting range: not counted) | open (no end)."""
        if self.map == RANGE_MAP:
            return "range"
        if self.end is None:
            return "open"
        if self.end_reason == "Unknown" or (self.minutes < ABORTED_MIN and not self.death_screens):
            return "aborted"
        return "short" if self.minutes < SHORT_MIN else "normal"

    @property
    def outcome(self) -> str | None:
        """extracted | died | left (left alive by hand) | None (unknown: no end, not a played match, session ended).
        The server ends the mission (MissionRequested) when you extract; after a death you leave it
        yourself (UserRequested), team wipe or not. Game.log's DidPlayerDoCoopExtraction blocks can't
        tell: they are only written mid-match, so your own team is never flagged as extracted."""
        if self.end is None or self.kind in NOT_PLAYED:
            return None
        if self.end_reason == "MissionRequested":
            if self.death_ui and (self.end - self.death_ui[-1][1]).total_seconds() < EXTRACT_DEATH_GAP:
                return "died"
            return "extracted"
        if self.end_reason == "UserRequested":
            return "died" if self.death_screens else "left"
        return None

    @property
    def id(self) -> str:
        return f"{self.start:%Y-%m-%d_%H%M%S}"

    def contains(self, t: datetime, slack: float = 30.0) -> bool:
        end = self.end or (self.start + timedelta(hours=1))
        return self.start - timedelta(seconds=slack) <= t <= end + timedelta(seconds=slack)

    def to_json(self) -> dict:
        d = asdict(self)
        d.update(id=self.id, map_name=self.map_name, start=self.start.isoformat(),
                 end=self.end.isoformat() if self.end else None, kind=self.kind, outcome=self.outcome,
                 death_screens=[t.isoformat() for t in self.death_screens],
                 death_ui=[[a.isoformat(), b.isoformat()] for a, b in self.death_ui])
        return d

    @classmethod
    def from_json(cls, r: dict) -> "Match":
        return cls(datetime.fromisoformat(r["start"]), r["map"],
                   datetime.fromisoformat(r["end"]) if r["end"] else None,
                   [datetime.fromisoformat(t) for t in r["death_screens"]],
                   r.get("end_reason"), r.get("end_desc"),
                   [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in r.get("death_ui", [])],
                   r.get("region"), r.get("squad"), r.get("lobby"), r.get("mode"), r.get("wait"))

    def death_ui_at(self, t0: datetime, t1: datetime, slack: float = 1.5) -> bool:
        """True if the death UI was open at some point in [t0, t1] (+- slack seconds)."""
        s = timedelta(seconds=slack)
        return any(a - s <= t1 and t0 <= b + s for a, b in self.death_ui)


def hunt_dir() -> Path | None:
    """Hunt's USER folder, found through Steam's library list."""
    steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    libs = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    try:  # Steam may be rewriting it; the default library is still checked
        libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text("utf-8", "replace"))]
    except OSError:
        pass
    for lib in libs:
        for name in ("Hunt Showdown 1896", "Hunt Showdown"):
            d = lib / "steamapps" / "common" / name / "USER"
            if d.is_dir():
                return d
    return None


# r_WindowType in Hunt's game.cfg, measured by switching the mode in Hunt's video settings and
# reading the file (docs/internals.md, Status overlay). Only Fullscreen (3) is exclusive: Windows
# reports a D3D full-screen app then, and no other window can show over the game.
WINDOW_TYPES = {0: "Windowed", 1: "Borderless", 2: "Fullscreen borderless", 3: "Fullscreen"}
EXCLUSIVE_WINDOW_TYPE = 3
WINDOW_TYPE_RE = re.compile(r"^\s*r_WindowType\s*=\s*(\d+)", re.M)


def window_type(cfg_text: str) -> int | None:
    """Hunt's window mode (a WINDOW_TYPES key) from game.cfg's text, None if it isn't set."""
    m = WINDOW_TYPE_RE.search(cfg_text)
    return int(m.group(1)) if m else None


def hunt_window_type() -> int | None:
    """Hunt's window mode from its game.cfg (next to Game.log), None if Hunt isn't found."""
    d = hunt_dir()
    try:
        return window_type((d / "game.cfg").read_text("utf-8", "replace")) if d else None
    except OSError:
        return None


class Clock:
    """Turns '<HH:MM:SS>' UTC stamps into local datetimes, following midnight rollovers."""

    def __init__(self, header: str):
        m = HEADER_RE.search(header)
        if not m:
            raise ValueError("no 'Log Started at' header")
        mon, day, h, mi, s, y, off, off_min = m.groups()
        local = datetime(int(y), MONTHS[mon], int(day), int(h), int(mi), int(s))
        sign = -1 if off.startswith("-") else 1
        self.offset = timedelta(hours=int(off), minutes=sign * int(off_min or 0))  # UTC+1, or a half-hour zone
        utc = local - self.offset
        self.day = datetime(utc.year, utc.month, utc.day)
        self.prev = utc.hour * 3600 + utc.minute * 60 + utc.second

    def local(self, h: int, m: int, s: int) -> datetime:
        secs = h * 3600 + m * 60 + s
        # 23:59:58 -> 00:00:00. Lines are only out of order by seconds, so a drop of over an hour is a
        # new day, also after a long idle stretch (06:00 -> 00:00 the next day)
        if secs < self.prev - 3600:
            self.day += timedelta(days=1)
        self.prev = secs
        return self.day + timedelta(seconds=secs) + self.offset


DEATH_CLIP_WINDOW = (-2.0, 1.0)  # s, death screen opening minus the clip's name time. Measured on 66
                                 # clips (36 deaths): deaths at -1..0 s, the nearest kill 6 s away,
                                 # except trades (kill and death clips within a second of each other).


def _trade_rank(dt: float, idx: int, says_kill: bool) -> tuple:
    """Which of several clips near one death screen is the death (lowest rank wins). Two trades seen:
    death then kill a second later (death the lower clip number), and both in the same second (death
    the higher number). So a name that says kill loses first, then the clip nearest the screen, then
    the higher clip number."""
    return (says_kill, abs(dt), -idx)


def claim_death_screen(t: datetime, idx: int, says_kill: bool, death_screens: list[datetime]) -> int | None:
    """Live, for the overlay's counter: the index of the death screen a new clip claims (a death),
    else None (a kill). The caller removes the claimed screen, so one death screen counts one death
    even when a trade puts two clips inside its window. Clips arrive one at a time, so a name that
    says kill stays a kill and leaves the screen to the death clip. death_clips decides for finished
    matches."""
    if says_kill:
        return None
    lo, hi = DEATH_CLIP_WINDOW
    cand = [j for j, a in enumerate(death_screens) if lo <= (a - t).total_seconds() <= hi]
    if not cand:
        return None
    return min(cand, key=lambda j: _trade_rank((death_screens[j] - t).total_seconds(), idx, says_kill))


def death_clips(events: list[tuple[datetime, int]], matches: list[Match],
                says_kill: list[bool] | None = None) -> list[bool | None]:
    """Kill or death for NVIDIA clips given as (name time, clip number), from Game.log, whatever the
    language of NVIDIA's event text. NVIDIA only clips kills and deaths, so a clip is a death when a
    death screen opened at its time, else a kill. Each death screen claims one clip; in a trade
    (several clips in its window) _trade_rank picks it, with says_kill (the clip name reads as a
    kill, fights.clips.name_is_kill) as its first hint.
    True = death, False = kill, None = no finished match covers the clip (an unfinished or alt-F4'd
    match may not have logged the death screen yet; the caller falls back to the clip name)."""
    out: list[bool | None] = [None] * len(events)
    hint = says_kill or [False] * len(events)
    lo, hi = DEATH_CLIP_WINDOW
    for m in matches:
        if m.end is None:
            continue
        inside = [i for i, (t, _) in enumerate(events) if m.contains(t)]
        for i in inside:
            out[i] = False
        for a in m.death_screens:
            cand = [i for i in inside if out[i] is False and lo <= (a - events[i][0]).total_seconds() <= hi]
            if cand:
                out[min(cand, key=lambda i: _trade_rank((a - events[i][0]).total_seconds(),
                                                         events[i][1], hint[i]))] = True
    return out


def parse_lines(lines, clock: Clock) -> list[Match]:
    matches: list[Match] = []
    cur: Match | None = None
    pending_map: str | None = None
    last_t: datetime | None = None
    ui_open: datetime | None = None
    region: str | None = None
    party: int | None = None
    mode: str | None = None
    wait = Wait()
    for line in lines:
        st = STAMP_RE.match(line)
        if not st:
            continue
        t = clock.local(*map(int, st.groups()))
        last_t = t
        if b"UpdatePartnerPlayers: Number" in line and (m := SESSION_RE.search(line)):
            n = int(m[1])
            if cur is None:
                party = n if 1 <= n <= 3 else party
            else:
                cur.lobby = max(cur.lobby or 0, n)
            continue
        if b"Found region in config" in line and (m := REGION_RE.search(line)):
            region = m[1].decode("ascii", "replace")
            continue
        if cur is None:
            wait.feed(line, t)
            if b"GotoDeepLinkingTarget(Lobby" in line and (m := LOBBY_RE.search(line)):
                mode = MODES.get(m[1], mode)
                continue
        if cur and ui_open and (DEATH_STOP in line or END_MARK in line):
            cur.death_ui.append((ui_open, t))
            ui_open = None
        if b"PrepareLevel" in line:
            m = MAP_RE.search(line)
            if m:
                pending_map = m[1].decode("ascii", "replace")
        elif START_MARK in line:
            if cur and cur.end is None:  # previous match never logged an end (alt-F4/crash)
                if ui_open:
                    cur.death_ui.append((ui_open, last_t))
                matches.append(cur)
            cur = Match(t, pending_map, region=region, squad=party, mode=mode, wait=wait.seconds())
            pending_map, ui_open, mode, wait = None, None, None, Wait()
        elif END_MARK in line and cur:
            cur.end = t
            matches.append(cur)
            cur = None
        elif DEATH_MARK in line and cur:
            if not cur.death_screens or (t - cur.death_screens[-1]).total_seconds() > DEATH_DEDUPE:
                cur.death_screens.append(t)
            ui_open = ui_open or t
        elif cur and b"Client_OnDisconnect(" in line and (m := DISC_RE.search(line)):
            cur.end_reason = m[2].decode("ascii", "replace")
            cur.end_desc = re.sub(r"<ReasonType>\d+", "", m[1].decode("utf-8", "replace"))[:120]
    if cur:  # still in a match (live log) or the game was killed
        if ui_open and last_t:
            cur.death_ui.append((ui_open, last_t))
        matches.append(cur)
    return matches


def parse_file(p: Path) -> list[Match]:
    try:
        f = gzip.open(p, "rb") if p.suffix == ".gz" else open(p, "rb")
    except OSError:  # e.g. LogBackups\schematyc_legacy.log is not readable
        return []
    with f:
        try:
            head = f.read(4096).decode("utf-8", "replace")
            clock = Clock(head)
            f.seek(0)
            return parse_lines(f, clock)
        except (ValueError, OSError, EOFError):  # no header / broken gzip
            return []


# Our own records. Hunt rotates and deletes its logs (and an uninstall removes them all), so:
#   data/logs/<name>.<size>.log.gz  a compressed copy of every finished log (re-parsed when the
#                                   parser learns something new; ~10x smaller than the originals)
#   data/matches.json               every match ever seen, keyed by id; a parse updates a match but
#                                   never removes one, so stats survive even without any log file
# `data` is appdirs.Dirs.data; without one, the default app root's data folder.
def _data(data: Path | None) -> Path:
    from hunt_companion import appdirs
    return data if data is not None else appdirs.resolve().data


def _atomic_write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    # one tmp per process and thread: the app's request threads and the watcher write the same files
    tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, "utf-8")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def archive_logs(d: Path | None, data: Path | None = None) -> int:
    """Copy finished logs (LogBackups/*.log) into data/logs as .gz. Returns how many were added."""
    if not d or not (d / "LogBackups").is_dir():
        return 0
    out, n = _data(data) / "logs", 0
    out.mkdir(parents=True, exist_ok=True)
    for p in sorted((d / "LogBackups").glob("*.log")):
        try:
            size = p.stat().st_size
            dst = out / f"{p.stem}.{size}.log.gz"
            if dst.exists() or size == 0:
                continue
            tmp = dst.with_name(dst.name + ".tmp")
            with open(p, "rb") as src, gzip.open(tmp, "wb", compresslevel=6) as gz:
                shutil.copyfileobj(src, gz, 1 << 20)
            os.replace(tmp, dst)
            n += 1
        except OSError:  # locked / unreadable: try again next time
            continue
    return n


def _load_archive(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8")).get("matches", {})
    except (OSError, ValueError, AttributeError):
        return {}


def _richer(a: Match, b: Match) -> bool:
    """a says more about the match than b: an end over none, then more death screens, then a later
    end. An archived copy taken while the log was still written must not replace the full parse."""
    def rank(m: Match) -> tuple:
        return (m.end is not None, len(m.death_screens), m.end or m.start)
    return rank(a) > rank(b)


def all_matches(cache: Path | None = None, data: Path | None = None) -> list[Match]:
    """Every match we know of, newest first: Game.log, LogBackups/*.log, our archived .gz copies of
    logs Hunt has since deleted, and the data/matches.json record. Per-file parses are cached
    (keyed by name+size+mtime) because the logs total hundreds of MB."""
    d = hunt_dir()
    data = _data(data)
    archived = 0
    try:
        archived = archive_logs(d, data)
    except Exception:
        pass  # archiving must never break stats
    try:
        files = ([d / "Game.log"] + sorted((d / "LogBackups").glob("*.log"))) if d else []
        present = {(p.stem, p.stat().st_size) for p in files if p.is_file()}
    except OSError:  # a log rotated away between the listing and the stat
        files, present = [], set()
    for gz in sorted((data / "logs").glob("*.log.gz")):  # copies of logs Hunt no longer has
        stem, _, size = gz.name.removesuffix(".log.gz").rpartition(".")
        if (stem, int(size) if size.isdigit() else -1) not in present:
            files.append(gz)
    old = {}
    if cache and cache.exists():
        try:
            old = json.loads(cache.read_text("utf-8"))
        except (OSError, ValueError):
            old = {}
        if not isinstance(old, dict):
            old = {}
    new, out = {}, []
    for p in files:
        try:
            stt = p.stat()
        except OSError:
            continue
        key = f"{CACHE_VERSION}|{p.name}|{stt.st_size}|{int(stt.st_mtime)}"
        if key in old:
            raw = old[key]
        else:
            raw = [m.to_json() for m in parse_file(p)]
        new[key] = raw
        out += [Match.from_json(r) for r in raw]
    if cache and new != old:
        try:
            _atomic_write(cache, json.dumps(new))
        except OSError:
            pass  # only a cache: the next call parses again
    uniq: dict[str, Match] = {}  # Game.log may also exist as a backup copy, or as an archived snapshot
    for m in out:
        if m.id not in uniq or _richer(m, uniq[m.id]):
            uniq[m.id] = m
    # merge with our permanent record: a fresh parse wins, but nothing is ever dropped
    rec_path = data / "matches.json"
    rec = _load_archive(rec_path)
    merged = dict(rec)
    for mid, m in uniq.items():
        try:  # the record saw the end that the logs left now miss (a parser change still updates it)
            if mid in rec and m.end is None and Match.from_json(rec[mid]).end is not None:
                continue
        except (KeyError, TypeError, ValueError):
            pass
        merged[mid] = m.to_json()
    if merged != rec or archived:
        try:
            _atomic_write(rec_path, json.dumps({"version": 1, "parser": CACHE_VERSION,
                                                "updated": datetime.now().isoformat(timespec="seconds"),
                                                "matches": merged}, indent=0))
        except OSError:
            pass
    for mid, r in merged.items():
        if mid not in uniq:
            try:
                uniq[mid] = Match.from_json(r)
            except (KeyError, ValueError, TypeError):
                continue
    return sorted(uniq.values(), key=lambda m: m.start, reverse=True)


class DeathWatch:
    """Which openings of the death screen are deaths, fed a match's lines as they come: the one the combat
    log arrived with (COMBAT_LOG_MARK), and the match's first, which was a death on all 146 matches
    checked. Every other opening is a look back at your own body."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.screens = 0
        self.combat_log: datetime | None = None  # a combat log no screen has claimed yet
        self.opened: datetime | None = None      # a screen no combat log has come for yet

    def feed(self, line: bytes, t: datetime) -> datetime | None:
        """When you died, if this line is what tells."""
        near = lambda a: a is not None and abs((t - a).total_seconds()) <= COMBAT_LOG_GAP
        if COMBAT_LOG_MARK in line:
            if near(self.opened):
                died, self.opened = self.opened, None
                return died
            self.combat_log = t
        elif DEATH_MARK in line:
            self.screens += 1
            if near(self.combat_log) or self.screens == 1:
                self.combat_log = self.opened = None
                return t
            self.opened = t
        return None


class LiveLog:
    """Incremental reader for the running Game.log (rotated on every game start)."""

    def __init__(self, path: Path):
        self.path, self.pos, self.ident, self.clock = path, 0, None, None
        self.cur_map: str | None = None
        self.last_death: datetime | None = None
        self.deaths = DeathWatch()
        self.first = True  # the log that already exists at startup is read silently

    def poll(self) -> list[tuple[str, datetime, str | None]]:
        """New events since the last call: ('map'|'start'|'end'|'death'|'died'|'summary'|
        'summary_end', local time, map id). 'death' is any opening of the death screen, 'died' a real
        death (DeathWatch)."""
        try:
            stt = self.path.stat()
        except FileNotFoundError:
            return []
        if stt.st_ctime_ns != self.ident or stt.st_size < self.pos:  # new (rotated) log file
            self.ident, self.pos, self.clock, self.cur_map, self.last_death = stt.st_ctime_ns, 0, None, None, None
        with open(self.path, "rb") as f:
            if self.clock is None:
                try:
                    self.clock = Clock(f.read(4096).decode("utf-8", "replace"))
                except ValueError:
                    return []  # header not written yet
            f.seek(self.pos)
            data = f.read()
        cut = data.rfind(b"\n") + 1  # only complete lines
        self.pos += cut
        events = self._scan(data[:cut])
        if self.first:
            self.first = False
            return []
        return events

    def _scan(self, data: bytes) -> list[tuple[str, datetime, str | None]]:
        events = []
        for line in data.splitlines():
            st = STAMP_RE.match(line)
            if not st:
                continue
            t = self.clock.local(*map(int, st.groups()))
            if b"PrepareLevel" in line and (m := MAP_RE.search(line)):
                self.cur_map = m[1].decode("ascii", "replace")
                events.append(("map", t, self.cur_map))
            elif START_MARK in line:
                self.deaths.reset()
                events.append(("start", t, self.cur_map))
            elif END_MARK in line:
                events.append(("end", t, self.cur_map))
            elif DEATH_MARK in line:
                if not self.last_death or (t - self.last_death).total_seconds() > DEATH_DEDUPE:
                    events.append(("death", t, self.cur_map))
                self.last_death = t
            elif SUMMARY_MARK in line:
                events.append(("summary", t, self.cur_map))
            elif SUMMARY_STOP in line:
                events.append(("summary_end", t, self.cur_map))
            if died := self.deaths.feed(line, t):
                events.append(("died", died, self.cur_map))
        return events


def main() -> None:
    """Print every known match (Game.log, LogBackups and the archive)."""
    for m in all_matches():
        dur = f"{m.minutes:5.1f} min" if m.end else "   (no end)"
        flag = "" if m.kind == "normal" else f"  [{m.kind}{': ' + m.end_desc if m.kind == 'aborted' and m.end_desc else ''}]"
        print(f"{m.start:%Y-%m-%d %H:%M:%S}  {dur}  {m.map_name:18} {m.outcome or '-':9} "
              f"death screens: {len(m.death_screens)}{flag}")


if __name__ == "__main__":
    main()
