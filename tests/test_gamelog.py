"""Game.log parsing from synthetic logs only (invented placeholder names, temp dirs, no real install)."""
import gzip
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hunt_companion import gamelog


HEADER = b"Log Started at Wed Dec  9 00:27:17 2026 (UTC+1)\n"


def line(stamp: str, text: str) -> bytes:
    return f"<{stamp}>{text}\n".encode()


def parse(extra: list[bytes], header: bytes = HEADER) -> list[gamelog.Match]:
    data = header + b"".join(extra)
    return gamelog.parse_lines(data.splitlines(), gamelog.Clock(header.decode()))


FULL_MATCH = [
    line("23:10:00", "Found region in config: eu"),
    line("23:10:05", "UpdatePartnerPlayers: Number of players in session: 2"),
    line("23:39:59", "PrepareLevel 'levels/colorado'"),
    line("23:40:00", "Something entering state eLS_Game(7) from eLS_Loading(12) now"),
    line("23:45:00", "UpdatePartnerPlayers: Number of players in session: 12"),
    line("23:55:00", "Starting UI state machine 'death/StateMachine'"),
    line("23:58:00", "Stopping UI state machine 'death/StateMachine'"),
    line("00:10:00", "Client_OnDisconnect(cause=6, desc='Remote disconnected: User requested to leave mission"
                     "<ReasonType>1') : reasonType='MissionRequested'"),
    line("00:10:00", "Something entering state eLS_Leaving(10) from eLS_Game(7) now"),
]


def test_full_match_fields():
    matches = parse(FULL_MATCH)
    assert len(matches) == 1
    m = matches[0]
    assert m.map == "colorado"
    assert m.map_name == "Mammon's Gulch"
    # local time = UTC stamp + the header's UTC+1 offset
    assert m.start == datetime(2026, 12, 9, 0, 40, 0)
    assert m.end == datetime(2026, 12, 9, 1, 10, 0)
    assert m.minutes == pytest.approx(30.0)
    assert m.kind == "normal"
    assert m.end_reason == "MissionRequested"
    assert m.death_screens == [datetime(2026, 12, 9, 0, 55, 0)]
    assert m.death_ui == [(datetime(2026, 12, 9, 0, 55, 0), datetime(2026, 12, 9, 0, 58, 0))]
    assert m.region == "eu"
    assert m.squad == 2      # party size before the match
    assert m.lobby == 12     # most players in the session during the match
    assert m.id == "2026-12-09_004000"


def test_end_desc_hides_the_reason_type_tag():
    # real form: "<text><ReasonType>N" with no closing tag
    (m,) = parse(FULL_MATCH)
    assert m.end_desc == "Remote disconnected: User requested to leave mission"


def test_death_ui_is_closed_by_the_match_end_when_no_stop_line():
    lines = [
        line("23:39:59", "PrepareLevel 'levels/cemetery'"),
        line("23:40:00", "entering state eLS_Game(7) from eLS_Loading(12)"),
        line("23:50:00", "Starting UI state machine 'death/StateMachine'"),
        line("23:52:00", "entering state eLS_Leaving(10) from eLS_Game(7)"),
        line("23:52:01", "Client_OnDisconnect(cause=1, desc='') : reasonType='MissionRequested'"),
    ]
    (m,) = parse(lines)
    assert m.death_ui == [(datetime(2026, 12, 9, 0, 50, 0), datetime(2026, 12, 9, 0, 52, 0))]


ABORTED = [
    line("12:10:00", "entering state eLS_Game(7) from eLS_Loading(12)"),
    line("12:10:03", "Client_OnDisconnect(cause=9, desc='Auth failed') : reasonType='Unknown'"),
    line("12:10:03", "entering state eLS_Leaving(10) from eLS_Game(7)"),
]


def test_aborted_match_is_not_counted():
    (m,) = parse(ABORTED, header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    assert m.kind == "aborted"
    assert 0 < m.minutes < 1
    assert m.death_screens == []


def test_short_match():
    lines = [
        line("12:10:00", "entering state eLS_Game(7) from eLS_Loading(12)"),
        line("12:11:00", "Starting UI state machine 'death/StateMachine'"),
        line("12:12:00", "Client_OnDisconnect(cause=1, desc='') : reasonType='UserRequested'"),
        line("12:12:01", "entering state eLS_Leaving(10) from eLS_Game(7)"),
    ]
    (m,) = parse(lines, header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    assert m.kind == "short"
    assert m.end_reason == "UserRequested"


def test_open_match_has_no_end():
    lines = [line("12:10:00", "entering state eLS_Game(7) from eLS_Loading(12)")]
    (m,) = parse(lines, header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    assert m.end is None
    assert m.kind == "open"


def _ended(reason: str, death_at: str | None = None, stop_at: str | None = None) -> gamelog.Match:
    """A match from 12:10 to 12:30 UTC that the given reasonType ended, with an optional death UI."""
    lines = [line("12:10:00", "entering state eLS_Game(7) from eLS_Loading(12)")]
    if death_at:
        lines.append(line(death_at, "Starting UI state machine 'death/StateMachine'"))
    if stop_at:
        lines.append(line(stop_at, "Stopping UI state machine 'death/StateMachine'"))
    lines += [line("12:30:00", f"Client_OnDisconnect(cause=1, desc='') : reasonType='{reason}'"),
              line("12:30:00", "entering state eLS_Leaving(10) from eLS_Game(7)")]
    (m,) = parse(lines, header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    return m


def test_outcome_extracted_when_the_server_ends_the_mission():
    assert _ended("MissionRequested").outcome == "extracted"


def test_outcome_extracted_after_a_revive():
    # downed at 12:20, back up at 12:21, out 9 minutes later
    assert _ended("MissionRequested", "12:20:00", "12:21:00").outcome == "extracted"


def test_outcome_died_when_the_death_ui_is_open_at_the_end():
    assert _ended("MissionRequested", "12:29:50").outcome == "died"           # no stop line: open at the end
    assert _ended("MissionRequested", "12:29:00", "12:29:45").outcome == "died"  # closed 15 s before the end


def test_outcome_died_when_leaving_after_a_death():
    assert _ended("UserRequested", "12:20:00", "12:29:58").outcome == "died"


def test_outcome_left_alive():
    assert _ended("UserRequested").outcome == "left"


def test_outcome_unknown_without_a_clear_end():
    assert _ended("GameSessionEnded").outcome is None
    (m,) = parse(ABORTED, header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    assert m.outcome is None  # aborted
    (m,) = parse([line("12:10:00", "entering state eLS_Game(7) from eLS_Loading(12)")],
                 header=b"Log Started at Wed Dec  9 11:59:00 2026 (UTC+1)\n")
    assert m.outcome is None  # no end (alt-F4)


def test_outcome_is_in_the_json_and_survives_a_round_trip():
    m = _ended("MissionRequested", "12:20:00", "12:21:00")
    r = m.to_json()
    assert r["outcome"] == "extracted"
    assert gamelog.Match.from_json(r).outcome == "extracted"


def test_clock_rolls_over_utc_midnight():
    clock = gamelog.Clock("Log Started at Wed Dec  9 23:00:00 2026 (UTC+0)")
    before = clock.local(23, 59, 0)
    after = clock.local(0, 1, 0)
    assert before == datetime(2026, 12, 9, 23, 59, 0)
    assert after == datetime(2026, 12, 10, 0, 1, 0)


def test_parse_lines_ignores_unstamped_lines():
    matches = parse([b"no timestamp here\n", *FULL_MATCH])
    assert len(matches) == 1


def _write_log(p: Path, payload: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)


def test_archive_logs_and_all_matches_in_a_temp_hunt_dir(tmp_path, monkeypatch):
    hunt = tmp_path / "hunt"
    data = tmp_path / "data"
    payload = HEADER + b"".join(FULL_MATCH)
    _write_log(hunt / "Game.log", payload)
    _write_log(hunt / "LogBackups" / "Game_2026_12_09.log", payload)
    _write_log(hunt / "LogBackups" / "empty.log", b"")

    # Only finished logs (LogBackups/*.log) are archived; the running Game.log is not.
    added = gamelog.archive_logs(hunt, data)
    assert added == 1
    gz = sorted((data / "logs").glob("*.log.gz"))
    assert len(gz) == 1
    assert gzip.decompress(gz[0].read_bytes()) == payload
    assert gamelog.archive_logs(hunt, data) == 0  # already archived

    # all_matches finds the install through hunt_dir(); patch it so no real Steam folder is read.
    monkeypatch.setattr(gamelog, "hunt_dir", lambda: hunt)
    cache = data / "cache.json"
    matches = gamelog.all_matches(cache, data=data)
    assert [m.id for m in matches] == ["2026-12-09_004000"]
    assert matches[0].map == "colorado"
    assert cache.exists()
    assert (data / "matches.json").exists()

    # The permanent record survives even when the log files disappear.
    (hunt / "Game.log").unlink()
    for p in (hunt / "LogBackups").glob("*"):
        p.unlink()
    for p in (data / "logs").glob("*"):
        p.unlink()
    (data / "cache.json").unlink()
    matches = gamelog.all_matches(None, data=data)
    assert [m.id for m in matches] == ["2026-12-09_004000"]


def test_archive_logs_without_a_hunt_dir(tmp_path):
    assert gamelog.archive_logs(None, tmp_path / "data") == 0
    assert gamelog.archive_logs(tmp_path / "missing", tmp_path / "data") == 0


def test_parse_file_handles_a_missing_header_and_broken_gzip(tmp_path):
    bad = tmp_path / "bad.log"
    bad.write_bytes(b"<12:00:00>nothing useful\n")
    assert gamelog.parse_file(bad) == []

    broken = tmp_path / "broken.log.gz"
    broken.write_bytes(b"not gzip at all")
    assert gamelog.parse_file(broken) == []


def test_match_round_trips_through_json():
    (m,) = parse(FULL_MATCH)
    assert gamelog.Match.from_json(m.to_json()) == m


# ---- kill/death of NVIDIA clips from the death screens ----

def _match(death_screens, end=True):
    start = datetime(2026, 12, 8, 21, 0, 0)
    return gamelog.Match(start, "cemetery", end=datetime(2026, 12, 8, 21, 30, 0) if end else None,
                         death_screens=[datetime(2026, 12, 8, 21, *ms) for ms in death_screens])


def _t(m, s):
    return datetime(2026, 12, 8, 21, m, s)


def test_death_clips_death_screen_at_clip_time_is_a_death():
    out = gamelog.death_clips([(_t(10, 0), 1), (_t(12, 30), 2)], [_match([(12, 29)])])
    assert out == [False, True]


def test_death_clips_kill_seconds_before_a_death_stays_a_kill():
    out = gamelog.death_clips([(_t(12, 24), 1), (_t(12, 30), 2)], [_match([(12, 30)])])
    assert out == [False, True]


def test_death_clips_trade_in_one_second_gives_the_death_to_the_later_clip():
    out = gamelog.death_clips([(_t(12, 30), 73), (_t(12, 30), 74)], [_match([(12, 30)])])
    assert out == [False, True]


def test_death_clips_without_a_finished_match_is_unknown():
    events = [(_t(12, 30), 1), (datetime(2026, 12, 8, 23, 0, 0), 2)]
    assert gamelog.death_clips(events, [_match([(12, 30)], end=False)]) == [None, None]
    assert gamelog.death_clips(events, [_match([(12, 30)])]) == [True, None]


def test_mark_deaths_ignores_the_language_of_the_clip_name():
    from hunt_companion import fights as hs
    names = ["Hunt  Showdown 2026.12.08 - 21.12.24.01.Vous avez tué un chasseur.DVR.mp4",
             "Hunt  Showdown 2026.12.08 - 21.12.30.02.Vous êtes mort.DVR.mp4",
             "Hunt  Showdown 2026.12.08 - 21.14.00.03.You died.DVR.mp4"]  # name says death, log says kill
    clips = [hs.clip_from_name(Path(n)) for n in names]
    hs.mark_deaths(clips, [_match([(12, 30)])])
    assert [c.kill for c in clips] == [True, False, True]


def test_clip_from_name_falls_back_to_the_name():
    from hunt_companion import fights as hs
    assert hs.clip_from_name(Path("Hunt  Showdown 2026.12.08 - 21.22.53.36.Has matado a un cazador.DVR.mp4")).kill
    assert hs.clip_from_name(Path("Hunt  Showdown 2026.12.08 - 21.22.53.37.You killed a hunter.DVR.mp4")).kill
    assert not hs.clip_from_name(Path("Hunt  Showdown 2026.12.08 - 21.22.53.38.Has muerto.DVR.mp4")).kill
    assert hs.clip_from_name(Path("notes.txt")) is None


def test_death_clips_trade_death_then_kill_a_second_later():
    # death at the screen, then a kill one second later: the nearer clip is the death
    out = gamelog.death_clips([(_t(12, 29), 212), (_t(12, 30), 213)], [_match([(12, 29)])])
    assert out == [True, False]


def test_death_clips_trade_name_breaks_the_tie():
    events = [(_t(12, 30), 73), (_t(12, 30), 74)]
    out = gamelog.death_clips(events, [_match([(12, 30)])], says_kill=[False, True])
    assert out == [True, False]


def test_mark_deaths_trade_follows_the_spanish_names():
    from hunt_companion import fights as hs
    names = ["Hunt  Showdown 2026.12.08 - 21.12.30.73.Has muerto.DVR.mp4",
             "Hunt  Showdown 2026.12.08 - 21.12.30.74.Has matado a un cazador.DVR.mp4"]
    clips = [hs.clip_from_name(Path(n)) for n in names]
    hs.mark_deaths(clips, [_match([(12, 30)])])
    assert [c.kill for c in clips] == [False, True]


def test_claim_death_screen():
    t = datetime(2026, 12, 10, 21, 0, 0)
    deaths = [datetime(2026, 12, 10, 21, 0, 0, 500000)]
    assert gamelog.claim_death_screen(t, 1, False, deaths) == 0                 # screen 0.5 s after the name
    assert gamelog.claim_death_screen(datetime(2026, 12, 10, 20, 59, 50), 1, False, deaths) is None  # 10 s off
    assert gamelog.claim_death_screen(t, 1, False, []) is None
    assert gamelog.claim_death_screen(t, 1, True, deaths) is None              # the name says kill


def test_live_counter_counts_one_death_per_screen():
    # the overlay counter removes a claimed screen: a trade counts one death and one kill
    screens = [datetime(2026, 12, 10, 21, 0, 0)]
    kinds = []
    for t, idx in ((datetime(2026, 12, 10, 21, 0, 0), 212), (datetime(2026, 12, 10, 21, 0, 1), 213)):
        j = gamelog.claim_death_screen(t, idx, False, screens)
        kinds.append("death" if j is not None else "kill")
        if j is not None:
            del screens[j]
    assert kinds == ["death", "kill"]


def test_window_type_from_game_cfg():
    cfg = "sys_spec = 0\nr_Width = 1920\nr_Height = 1080\nr_WindowType = 3\nsys_maxfps = 0\n"
    assert gamelog.window_type(cfg) == gamelog.EXCLUSIVE_WINDOW_TYPE
    assert gamelog.window_type(cfg.replace("= 3", "= 2")) == 2
    assert gamelog.WINDOW_TYPES[2] == "Fullscreen borderless"
    assert gamelog.window_type("r_Width = 1920\n") is None


def test_clock_rolls_over_after_a_long_idle_stretch():
    c = gamelog.Clock("Log Started at Tue Dec 08 07:00:00 2026 (UTC+1)")  # 06:00 UTC
    assert c.local(0, 0, 0) == datetime(2026, 12, 9, 1, 0, 0)               # 18 h later: the next day
    assert c.local(0, 0, 1) == datetime(2026, 12, 9, 1, 0, 1)


def test_clock_keeps_the_day_for_lines_seconds_out_of_order():
    c = gamelog.Clock("Log Started at Tue Dec 08 21:00:00 2026 (UTC+1)")
    assert c.local(20, 0, 5) == datetime(2026, 12, 8, 21, 0, 5)
    assert c.local(20, 0, 3) == datetime(2026, 12, 8, 21, 0, 3)


def test_clock_reads_a_half_hour_offset():
    c = gamelog.Clock("Log Started at Tue Dec 08 21:30:00 2026 (UTC+5:30)")
    assert c.local(16, 0, 0) == datetime(2026, 12, 8, 21, 30, 0)


def test_richer_prefers_the_parse_that_saw_the_end():
    done = gamelog.Match(datetime(2026, 12, 8, 21, 0), "cemetery", end=datetime(2026, 12, 8, 21, 30))
    snapshot = gamelog.Match(datetime(2026, 12, 8, 21, 0), "cemetery", end=None)
    assert gamelog._richer(done, snapshot)
    assert not gamelog._richer(snapshot, done)
    assert not gamelog._richer(done, done)  # a tie keeps the first parse (Game.log, then backups)


# ---- the menu before a match: mode and wait -------------------------------------------------------
NOON = b"Log Started at Wed Dec  9 12:59:00 2026 (UTC+1)\n"  # 11:59 UTC
SEARCH = "[Online] CMatchMaking::Request response m_pendingRequest token = 1,2"
CANCEL = "[Online] CMatchMaking::CancelRequest"
FOUND = "[Online] CMatchMaking::OnResult err = 0 token = 1"
READY = "CGameLobby::DoSetReadiness() pLobby=1 ready=1"
UNREADY = "CGameLobby::DoSetReadiness() pLobby=1 ready=0"
LOADING = "Starting UI state machine 'loading/StateMachine'"
GAME = "entering state eLS_Game(7) from eLS_Loading(12)"
LEAVE = "entering state eLS_Leaving(10) from eLS_Game(7)"


def lobby(name: str) -> str:
    return f"GotoDeepLinkingTarget(Lobby, {name})"


def menu(*events: tuple[str, str]) -> list[gamelog.Match]:
    return parse([line(stamp, text) for stamp, text in events], header=NOON)


def test_wait_runs_from_the_search_to_the_loading_screen():
    # a search that succeeds logs CancelRequest right before its result: it isn't a cancel
    (m,) = menu(("12:00:00", lobby("BountyHuntLobby")), ("12:00:10", SEARCH), ("12:01:00", CANCEL),
                ("12:01:00", FOUND), ("12:01:05", READY), ("12:02:10", LOADING), ("12:02:30", GAME))
    assert m.wait == 120
    assert m.mode == "hunt"


def test_wait_starts_over_after_unreadying_or_a_cancelled_search():
    (m,) = menu(("12:00:00", READY), ("12:05:00", UNREADY), ("12:06:00", READY), ("12:07:00", LOADING), ("12:07:20", GAME))
    assert m.wait == 60
    (m,) = menu(("12:00:00", SEARCH), ("12:03:00", CANCEL), ("12:10:00", READY), ("12:10:30", LOADING), ("12:10:50", GAME))
    assert m.wait == 30


def test_wait_keeps_the_first_ready_when_it_is_sent_twice():
    (m,) = menu(("12:00:00", READY), ("12:00:01", READY + " - response StartSession"), ("12:00:40", READY),
                ("12:01:00", LOADING), ("12:01:20", GAME))
    assert m.wait == 60


def test_reconnecting_to_a_match_has_no_wait_and_no_mode():
    (m,) = menu(("12:00:00", LOADING), ("12:00:20", GAME))
    assert m.wait is None
    assert m.mode is None


def test_mode_is_the_last_lobby_opened_and_menu_pages_do_not_change_it():
    a, b = menu(("12:00:00", lobby("BountyHuntLobby")), ("12:00:05", lobby("BountyClashLobby")),
                ("12:00:06", lobby("TeamDetails")), ("12:01:00", GAME), ("12:09:00", LEAVE),
                ("12:09:30", lobby("PostMatchSummary")), ("12:09:40", lobby("BountyHuntLobby")), ("12:11:00", GAME))
    assert (a.mode, b.mode) == ("clash", "hunt")


def test_the_wait_of_one_match_does_not_leak_into_the_next():
    a, b = menu(("12:00:00", READY), ("12:01:00", LOADING), ("12:01:20", GAME), ("12:09:00", LEAVE), ("12:20:00", GAME))
    assert (a.wait, b.wait) == (60, None)


def test_the_shooting_range_is_not_a_match_played():
    (m,) = menu(("12:00:00", lobby("ShootingRangeLobby")), ("12:00:10", "PrepareLevel 'levels/shooting'"),
                ("12:00:30", GAME), ("12:05:00", "Starting UI state machine 'death/StateMachine'"),
                ("12:10:00", "Client_OnDisconnect(cause=1, desc='') : reasonType='UserRequested'"), ("12:10:00", LEAVE))
    assert m.kind == "range"
    assert m.outcome is None
    assert m.mode == "range"


def test_mode_and_wait_survive_the_json_round_trip():
    (m,) = menu(("12:00:00", lobby("BountyClashLobby")), ("12:00:10", READY), ("12:01:10", LOADING), ("12:01:30", GAME))
    again = gamelog.Match.from_json(m.to_json())
    assert (again.mode, again.wait) == ("clash", 60)
    old = {k: v for k, v in m.to_json().items() if k not in ("mode", "wait")}  # a record of an older parser
    assert gamelog.Match.from_json(old).wait is None


COMBAT_LOG = "[old multiplayer] Calling Schematyc2::UIFlow::CUIOnlineManager::Client_OnCombatLogReceived Line 1823"
DEATH = "Starting UI state machine 'death/StateMachine'"


def deaths(*lines):
    """When DeathWatch says you died, over (seconds, text) lines."""
    t0 = datetime(2026, 12, 9, 1, 0, 0)
    w = gamelog.DeathWatch()
    found = [w.feed(text.encode(), t0 + timedelta(seconds=s)) for s, text in lines]
    return [(t - t0).total_seconds() for t in found if t]


def test_a_death_is_a_screen_that_comes_with_the_combat_log():
    assert deaths((0, COMBAT_LOG), (0, DEATH), (100, COMBAT_LOG), (101, DEATH)) == [0, 101]
    assert deaths((0, DEATH), (100, DEATH), (101, COMBAT_LOG)) == [0, 100]  # the log a second later


def test_looking_back_at_your_body_is_not_a_death():
    assert deaths((0, COMBAT_LOG), (0, DEATH), (6, DEATH), (60, DEATH)) == [0]


def test_the_first_screen_is_a_death_without_a_combat_log():
    assert deaths((0, DEATH), (30, DEATH)) == [0]
    assert deaths((0, DEATH), (1, COMBAT_LOG), (9, DEATH)) == [0]  # one death, its log came after


def test_live_log_reports_every_screen_and_which_are_deaths(tmp_path):
    p = tmp_path / "Game.log"
    p.write_bytes(HEADER)
    live = gamelog.LiveLog(p)
    assert live.poll() == []
    start = "Something entering state eLS_Game(7) from eLS_Loading(12) now"
    with open(p, "ab") as f:
        f.writelines([line("23:40:00", start), line("23:50:00", COMBAT_LOG), line("23:50:00", DEATH), line("23:50:09", DEATH),
                      line("23:59:00", start), line("23:59:30", DEATH)])
    assert [(k, f"{t:%H:%M:%S}") for k, t, _ in live.poll()] == [
        ("start", "00:40:00"), ("death", "00:50:00"), ("died", "00:50:00"), ("death", "00:50:09"),
        ("start", "00:59:00"), ("death", "00:59:30"), ("died", "00:59:30")]
