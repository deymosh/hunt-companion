# How Hunt Companion works

The design and the measurements behind each threshold. `README.md` covers what the user
sees; this file covers why the code does what it does. Numbers are measured on real
captures unless marked otherwise.

## Where files live (`appdirs.py`)

Two roots, resolved in one place (`appdirs.resolve`) by the app, the watcher, the renderer and
the tools:

- **Media**, `Videos\Hunt Clips`: what the player browses (`raw`, `shorts`, `music`,
  `obs_buffer`). The Videos folder comes from Windows (`SHGetKnownFolderPath`,
  FOLDERID_Videos): its folder on disk is `Videos` in every language, but the player can move
  it to another drive or OneDrive.
- **App**, `%LOCALAPPDATA%\HuntCompanion`: `config.json`, `data`, `work`, `logs`.
  Caches and logs stay out of the video library and its backups.

`--base DIR` makes one flat root holding both parts, for test instances. A process started
with it passes it on (`Dirs.base_args`) to the render child and to a watcher the app starts;
without it, every process resolves the same two defaults, so the app and the watcher always
agree. There is no automatic move from the older single-folder layout (one user had it, and
moved the files by hand; `docs/guide.md` lists what to move).

## What the game gives us

Hunt has no public API. Overwolf dropped Hunt in 2023, and `attributes.xml` lost its match stats
in 2024. Third-party apps can't subscribe to NVIDIA's highlight events. That leaves:

- **NVIDIA Highlights clips**, the kill trigger. Hunt reports exactly two events to NVIDIA:
  downing a hunter ("Has matado a un cazador") and dying ("Has muerto"). Each clip is about
  25 s of 1080p60 H.264 (one was 120 fps, so output is normalised to 60) with a single
  stereo AAC track: game, mic and Discord mixed. NVIDIA's only audio split is mic vs.
  everything else. The event happens about 5 s before the clip ends. The filename time is
  the event time, and the file is written about 5 s later. Unsaved highlights live in
  `%LOCALAPPDATA%\Temp\Highlights\Hunt  Showdown` (two spaces) and can be cleaned by
  NVIDIA, so the watcher copies them to `raw\`.
  The event text in the name is in the NVIDIA app's language, so kill or death comes from
  Game.log (`gamelog.death_clips`): NVIDIA only clips those two events, so a clip is a death
  when a death screen opened at its time, else a kill. On 66 clips (36 deaths) the death
  screen opened 0 to 1 s before the name time of every death clip, and at least 6 s away
  from every kill except in trades. Each death screen claims one clip
  (`gamelog._trade_rank`). Two trades seen: kill and death in the same second with the death
  the higher clip number, and a death followed by a kill a second later (the death the lower
  number). So a clip whose name reads as a kill loses first (Spanish or English names), then
  the clip nearest the screen wins, then the higher number. On 195 clips the result matches
  every Spanish name. Only a finished match is trusted (a live or alt-F4'd
  match may not have logged the death yet); without one the name decides ("matado" or
  "kill").
- **Game.log** (`<Steam>\steamapps\common\Hunt Showdown 1896\USER`, plus `LogBackups\`):
  match start and end, map, death screens, region, party and lobby size, and when the
  post-match summary opens. **It never logs kills, XP or Hunt Dollars.** Line stamps are UTC, and the header holds local time and its offset.
- **OBS** captures, for clean per-app audio.
- **The post-match summary screen**, read with the Windows OCR: XP, Hunt Dollars, kills,
  bounty, monsters and the other rewards (see Post-match summary).
- The NVIDIA app's MCP server (`http://127.0.0.1:13508/mcp`): status
  (`highlightsEnabled`), current game and save instant replay, but no highlight events.
  The watcher only uses it to warn when Highlights is off. It lives in `nvcontainer.exe`
  (plugin `AIUser`). Killing only that process is safe: it respawns in 3 s, and the
  overlay and Highlights run in the SPUser container.

## Game.log semantics (`gamelog.py`)

- Validated on 46 logs: 29/29 death clips fall within 1 s of a death-screen line.
- **Death screens are a timing marker, never a death count.** The death UI also opens for
  downs that get revived, and again when you switch from spectating a teammate back to
  your own body (one DeSalle match: 4 death-UI openings, 2 real deaths). K/D comes from
  the NVIDIA clips.
- Every match ends with `Client_OnDisconnect(... reasonType='X')`. `Unknown` means an error
  (e.g. an EAC auth failure 3 s after load), and so does a match under 1 min with no death
  screen: both are `aborted` (listed, not counted). A match under 3 min is `short`; one with
  no end is `open`.
- **Extracted or died** (`Match.outcome`) comes from how the match ends. Measured on 47 logs
  (498 matches): every `UserRequested` end (312) had a death screen, and the death UI closed
  at most 19 s before the end. You left after dying, whether or not the team was wiped, solo
  included. In every `MissionRequested` end (177) you were alive: 88 had no death screen,
  and in the other 89 the death UI closed 46 s to 37 min before the end. In all 89 the aim
  line `[Cursor Info] No scopes active` shows up after that close. That line appeared in 85 %
  of alive stretches and in none of 26 stretches with the death UI open, so you were back up.
  The rule: `MissionRequested` is extracted unless the death UI closed less than 30 s before
  the end (`EXTRACT_DEATH_GAP`, never seen); `UserRequested` is died, or left (alive) without
  a death screen (never seen). `GameSessionEnded` (3), no end (alt-F4 or crash) and aborted
  matches have no result, and the extraction rate leaves them out. On an extraction the
  mission bag is dumped (`CMetaMissionBag state: ContentsDumped`) at the end and the leave
  follows about 8 s later; when you leave, the leave comes first.
- **`DidPlayerDoCoopExtraction` can't say whether you extracted.** It is a block of
  `numPlayers: N` lines, each followed by N `player: <name> <0|1>` lines, written in pairs next
  to a `CMetaMissionBag state: MissionStarted` line. On 47 logs: 191 blocks, all 6 to 42 min
  into a match and none at the end, listing 1 to 8 teams, never every team. Only 108 of 500
  matches have one, the player's own team is often missing, and its flag was never 1:
  nothing is logged once you're out. Other teams turn 1 together after they extract. The
  parser doesn't read these lines, so no player names are involved.
- `region` comes from "Found region in config". `squad` is the "players in session" count
  in the menu at match start, which is the party (1 = solo). `lobby` is the highest count
  during the match. Only build 58+ logs have these lines.
- **The map is all Game.log says about place.** On 106 logs (Game.log, LogBackups and the
  archive) the only level ids were `cemetery` (348 loads), `civilwar` (270), `colorado` (225),
  `creek` (224) and `shooting` (the shooting range, 2). There are no compound names,
  coordinates or bosses; every `position = [x, y]` line (509) is a UI widget at `[0, 0]`, and
  words like "clue" or "boss" only appear in chat lines, which carry player names and are
  never read.
- **Game mode** (`Match.mode`) is the last lobby opened in the menu before the match:
  `GotoDeepLinkingTarget(Lobby, BountyHuntLobby)`, or `BountyClashLobby`, `QuickplayLobby`,
  `TrainingLobby`, `ShootingRangeLobby`. The same line names menu pages (`PostMatchSummary`,
  `TeamDetails`), which are skipped. On 975 matches: 946 Bounty Hunt, 23 Bounty Clash, 2 shooting
  range, and 4 with no lobby line (a reconnect after restarting Hunt), whose mode is unknown.
  The shooting range (level `shooting`) loads like a match and can even end as "died", so
  `Match.kind` calls it `range` and nothing counts it.
- **The wait before a match** (`gamelog.Wait`) runs from the first search for a team
  (`CMatchMaking::Request response`) or ready-up (`CGameLobby::DoSetReadiness() ... ready=1`) to the
  loading screen, and starts over after un-readying or a cancelled search. A `CancelRequest`
  followed by `OnResult err = 0` is a search that succeeded. The search alone is no measure: only
  357 of 975 matches had one, and after it you still ready up and wait for the match to load. 971 of 975
  matches have a wait: median 108 s, one in ten over 226 s, longest 718 s. It includes the time
  your teammates take to ready up, which the log doesn't separate.
- The wait depends on the hour: a median of 84 s at 18:00 (58 matches) against 156 s at 04:00
  (30), so the Stats tab draws it per hour. Hours with under 10 waits show no median.
- **A carried bounty** (`stats.BOUNTY_CARRIED`, 300): on 142 Bounty Hunt summaries a death never showed
  more than 275 (clues and cash), and extractions with a token started at 358. Without that limit the
  quickest extraction on record was a 1.2 min walk to the exit for 20 XP.
- **Steam's playtime** (`steam.py`) is read from `userdata\<account>\config\localconfig.vdf`, minutes
  under app `594650`. It counts menus and every PC (479 h against 273 h in matches since 31 Oct), so it
  stands next to the match hours, never in their place. Steam is never contacted.
- Stats group matches by "night" (06:00 to 06:00), because calendar days split sessions.
- **Stats sources start on different dates**, so every number names its source and start
  (`stats.coverage`). Measured on this archive: Game.log covers 542 played matches from 31 Oct;
  NVIDIA clips (kills and deaths) 84 matches from 8 Dec; summary screens 34 matches from 11 Dec,
  and a value read later (Judgment Marks, 9 matches) has its own count. Deaths exist only in
  clips, so K/D per map counts only matches since clip capture began (`stats.clip_window_kd`),
  and its tooltip gives that match count, not the map's matches since 31 Oct beside it.
- **A night without a single clip is unknown, not zero** (`stats.mark_captured`): the watcher or NVIDIA
  Highlights was off. Its matches show a dash for kills and deaths and stay out of K/D, and the clip
  dates end ("8 Dec to 17 Dec") once the newest clip is over 3 days old.
- **Rolling extraction rate over 30 finished matches** (`stats.EXTRACT_WINDOW`). On 33 nights a
  night held 4 to 32 finished matches (median 14). At the overall rate (36 %) the binomial
  standard error of one median night is +-13 points, more than the night-to-night change worth
  seeing; 30 matches (about two nights) brings it to +-9. Each night's own rate is still drawn,
  faintly, next to the rolling line.
- Not charted, for lack of data on that archive: squad size (81 trio, 2 solo, no duo), lobby
  size (11 or 12 in 79 of 83 matches), net dollars after loadout cost (no loadouts recorded),
  fight positions (no fight marks) and region (all EU).
- Hunt rotates its logs and an uninstall deletes them, so `archive_logs` keeps a gzip copy
  of every finished log in `data\logs`, and `data\matches.json` keeps every match ever
  seen. A parse updates matches but never removes one.

## Capture (`capture/`)

- When `HuntGame.exe` starts, the watcher launches OBS (HuntCompanion profile, minimized to
  the tray) with a replay buffer. When an NVIDIA clip appears, it calls `SaveReplayBuffer`,
  so the same moment exists with separate tracks: **1 = Hunt only** (Application Audio
  Capture on `HuntGame.exe`), **2 = Discord**, **3 = mic**. Measured: track 1 is
  uncorrelated with tracks 2 and 3. Desktop Audio and Mic/Aux are disabled in OBS, because
  global devices go to every track and would leak voices into track 1.
- The replay length is set to 45 s, because OBS trims to keyframes (40 s gave 36 s).
- Replays are stored audio-only by default: `strip_video` remuxes `-map 0:a -c copy` right
  after the save (147 MB to 2.5 MB, offsets identical). The comparison that justified it:
  NVIDIA ~13 Mbps VFR vs OBS ~26 Mbps CQP 23, 34–39 dB PSNR between aligned frames during
  motion, detail ratio 0.95–1.08, so OBS video brings no visible gain. Stripped video
  cannot be restored: turn on `watcher.keep_obs_video` before relying on it.
- The obs-websocket password stays in OBS's own config, and the watcher reads it from there.
- **Encoders:** `gpu_vendor()` reads `Win32_VideoController`, and `sync_encoder()` writes
  `recordEncoder.json` and `[AdvOut] RecEncoder` (NVENC / AMF / QuickSync / x264) only when
  they change and only while OBS is closed. Render encoders are tried in order h264_nvenc,
  h264_amf, h264_qsv, each with a test frame, then libx264. AMD and Intel are untested on
  real hardware.
- **Manual mode** (`capture/recordings.py`): without Highlights (`capture.record_matches`
  auto/on/off), the watcher records whole matches between Game.log start and end. Marks set
  in the Matches tab become pseudo clips (index ≥ `MARK_IDX` 1000). A mark within 3 s of a
  same-kind NVIDIA event is the same event. Trimming keeps ±30 s around each fight (stream
  copy; OBS writes a keyframe every 2 s), and mark times keep referring to the original
  timeline.
- Render scheduling (`watcher.render_when`): `manual` (default) never renders on its own;
  the companion is the main job, and Shorts are made when the user asks. `between_matches` renders new fights 10 s
  after a logged match end, at IDLE priority on a thread (a blocking render would miss OBS
  saves). Progress lines
  `@@progress {json}` feed the app's stage display.
- Duplicate clips: with `watcher.remove_nvidia_original`, NVIDIA's file is deleted only once
  `raw\` holds a file of the same size (permanently: the clip itself stays in `raw\`). A clip
  deleted in the app has no copy in `raw\`, so its NVIDIA file is never touched.

## Cost while you play (`processes.py`)

The companion runs while Hunt does, so everything periodic is measured. CPU time over one minute on
a 12-core desktop (i7-12700KF), nothing happening:

| | CPU s per minute |
|---|---|
| Watcher (the process check every 5 s, folder scan and timers every 0.5 s) | 0.12 |
| App hidden in the tray, WebView2 loaded | 0.56 |
| Overlay with the counter on, redrawn once a second | 0.22 |

- **Process checks** use a Toolhelp snapshot (5 ms). `tasklist` took 108 ms and two new processes each
  time; with it the hidden app used 4.39 s per minute and the watcher 0.34.
- **Priority.** The watcher runs below normal priority and in Windows' efficiency mode (EcoQoS).
  Its children inherit the priority but not the efficiency mode (checked with
  `GetProcessInformation`), so OBS is started at normal priority on purpose: below it, it would drop frames.
- **Hidden page.** In the tray `document.hidden` is true and the page polls 20 times less often: one
  status request in 60 s. Showing the window refreshes at once.
- **Old logs** are read again only when `CACHE_VERSION` changes (30 to 40 s of CPU for 153 logs). The app and
  the watcher share one cache (`Dirs.log_cache`), and the watcher fills it when it starts without
  Hunt, so that read doesn't land in a match.
- Not measured here: what OBS itself costs the GPU during a match.

## Post-match summary (`summary.py`, `capture/ocr.py`, `capture/hotkey.py`)

Game.log never logs XP, Hunt Dollars or kills (no line in the 13 minutes around a summary
screen carries them), so the summary page is read from a screenshot.

- **When.** Game.log writes `Starting UI state machine 'post_match_summary/StateMachine'` when
  the summary opens (17 to 30 s after the match end on 6 matches; it can open a second time a
  few seconds later) and `Stopping ...` when the player leaves it, which can be 4 s later.
  While Hunt runs the watcher reads Game.log every 0.5 s (the line arrived 0.4 to 1.1 s after
  its stamp). A screenshot belongs to the last match that ended before it, at most 15 min
  earlier and with no newer match started (`summary.pick_match`).
- **Drawing time.** The page animates in. Measured on one extraction (frames 0.5 to 12 s after
  the line): it fades in for about 1 s, the grid appears with its final numbers at about
  1.5 s, the hunter and bloodline XP count up (hunter XP read 7898, then 19586, 2 s apart),
  and the total rewards row was still empty after 12 s; its slots then fade in one by one.
  So `summary.mode = auto` looks at the page once a second (BMP from OBS, in memory, the
  newest two frames kept) until it is drawn (`summary.ready`: the grid's "+" signs, the XP
  reward slot lit, and the rewards row's mean brightness within 2 % of the frame before), then
  reads that frame once: 14 s after the line on the next extraction. If the page closes
  first, the last frame is read: the grid numbers are kept, and a counting number only when
  the frame before read the same (`summary.settled`). The hotkey (`summary.hotkey`, default
  F8) reads the page now, or the first time in `hotkey` mode. Going back to the summary
  screen of a match whose kills, XP and Hunt Dollars are already saved (`summary.complete`)
  starts no read and no prompt: a read merges into the saved values, and a half-drawn page
  could overwrite a good one. The hotkey still reads it on request.
- **Hotkey.** `RegisterHotKey` takes the key from every program, so the watcher holds it only
  while Hunt runs and no match is being played: in a match the key stays Hunt's. F8 has no
  default in Hunt that we know of (Hunt's own bindings are in its encrypted paks; the user
  profile only lists changes), and NVIDIA's shortcuts all use Alt (Alt+F1 screenshot, Alt+F10
  replay, Alt+Z overlay). Steam's screenshot key is F12.
- **Screenshot.** OBS `GetSourceScreenshot` of the game capture source, as BMP: 0.13 s against
  0.97 s for PNG, and the pixel checks below need raw pixels. Without OBS, a GDI copy of
  Hunt's window (borderless only; exclusive fullscreen gives black, which is rejected).
- **OCR.** Windows' own engine through Windows PowerShell 5.1 (`powershell.exe`, which can call
  WinRT; Python can't without extra packages). The image goes in on stdin, and the words and
  their boxes come back as JSON on stdout, with UTF-8 forced (the console code page garbled
  "Botín"). The recognizer follows Hunt's text language from Game.log ("set user preferred
  language 'spanish'" -> es-ES), else the user's profile languages.
- **Layout, measured on 5 screenshots (1920x1080, Spanish; 3 deaths, 2 extractions).** Two
  tabs: the summary page and "team details" (names, mission points, badges; no numbers we
  want). Neither shows assists. The summary page has:
  - a 2x2 grid: bounty, hunters killed, monsters, bounty tokens, each "+N" right-aligned;
  - after an extraction, a hunter progress row (hunter XP at its right) where a death shows
    "you died" and the hunter's name;
  - the bloodline row (player name, bloodline XP at the right), in the same place either way;
  - the total rewards row: six slots 132 px apart, in this order: bounty, XP (hunter plus
    bloodline: 3156 + 2642 = 5798; after a death it equals the bloodline XP), Hunt Dollars
    (1166 against a bounty of 409 on one extraction), Blood Bonds, battle pass points,
    Judgment Marks. A reward the match didn't give leaves its slot empty and the others stay
    in place.
  The labels change with the language and the positions don't, so values are taken by
  position (`summary.CELLS`, scaled by the screen height).
- **OCR accuracy.** Windows OCR reads "+" as "*" or "4" and drops short numbers:
  - Each scale missed different values (1x read all five on the first screenshot; 2.5x lost
    the kills), so the image is read at 1, 1.5 and 2 times a 1080p-high copy and the passes
    vote (ties go to a value read with its "+", then to the smaller one).
  - The hunter XP row ("+3156") was missed by every full-frame pass on one extraction and read
    at every scale once cropped, and the rewards row read "+12" as "412" until cropped. So the
    two XP rows (right of the names, so the crops hold no names) and the rewards row are also
    read on their own at 2x (`summary.CROPS`). Word heights on such small crops drift by up to
    14 px between scales, so each crop's words are put on its row's centre line.
  - A lone "+0" was never read, at any scale or contrast, so a grid cell OCR missed is checked
    by shape: a "+" and one glyph with a single centred hole is a 0 (`capture/bitmap.py`).
  - An empty reward slot (0 bright pixels against 150+ with an icon) means 0 of that reward,
    once the row is drawn. The grid's "+" signs also tell the summary page from any other
    screen. Values past `summary.BOUNDS` are dropped.
  - Judgment Marks are small grey digits (luma peaking at 152 on a background under 30). No OCR
    pass read "+2", "+4", "+7" or "+9" in them, at any scale, thresholded, cropped and enlarged
    4x, or repeated three times on a line. The battle pass points (orange, peak 204) read
    fine. On three more summaries (no Blood Bonds in any) OCR also once dropped "+775" (XP).
    The first summary with Blood Bonds ("+2", an extraction) read 2, with every other value
    right; the log doesn't say whether OCR or the shape reader found it.
  - So a rewards row value OCR missed is read by shape (`summary.shape_value`): the "+", then
    the run of 15 px glyphs after it (the next slot's icon is 31 px tall), thresholded at 55% of
    the brightest pixel near the "+". Each glyph is classified by `bitmap.digit`: the holes tell
    8 (two), 0 (one, nearly full height), 9 (top), 4 (middle) and 6 (bottom), and without a hole
    a 1 is narrow (4 px wide against 7-11), a 5 has a stroke down the left of its upper part, a 7
    no ink at the bottom right, a 2 ink in the left half of its lower part, and the rest are 3.
    On the three summaries every value of the rewards row (all ten digits) read right by shape,
    also resized to 1440p and 2160p. Resized to 900p and 720p it misread a digit (4 as 6, 2 as
    5), so below 1080p shape reading is off.
  With all of this the five screenshots read right (e.g. 409 bounty, 0 kills, 15 monsters,
  3156 hunter XP, 2642 bloodline XP, 5798 XP, $1166, 111 battle pass points), about 2 s per read.
- **Resolution.** The first screenshot resized to 1600x900, 2560x1440 and 3840x2160 read the
  same values. Resized to 1280x720 the "+" turns into a 4 (2 kills read as 42, dropped by the
  bounds). Ultrawide and 16:10 screens are untested: the layout is assumed to stay centred.
- **Privacy.** The OCR words include player names. They stay inside `_read_summary`: only the
  numbers leave it, and the log line says how many lines were read, never what they said.
  `data\summaries.json` holds the numbers per match id. The frames only live in memory.

## Status overlay (`overlay.py`)

- A separate process (`python -m hunt_companion overlay`) with two Tk windows, started by the
  watcher while Hunt runs and `overlay.notes` or `overlay.counter` is on. Messages arrive as
  JSON lines on its stdin; it exits when stdin closes. Notes show for 4 s and fade out over
  0.6 s. The counter stays from match start until Game.log closes the summary screen.
- **Placement.** Hunt's HUD keeps the top-right corner free (compass top centre, bounty and
  clues top left, timers bottom left, health bottom centre, ammo bottom right), and NVIDIA's
  performance overlay (FPS, latency) sits in that corner, about 60 px high at 1080p. The
  counter starts 96 px down (scaled with the screen height), right-aligned, and the notes go
  under it. The counter has no box: its window's background is a see-through colour key, so
  only the tally marks and words cover the game, each with a dark rim for snow and sky.
- **Counter.** A new NVIDIA clip during the match (or up to 30 s after its end) is a death when
  it claims a death screen that opened within `DEATH_CLIP_WINDOW` of its name time
  (`gamelog.claim_death_screen`), else a kill. A claimed screen is used up, so a trade counts
  one death and one kill, and a clip whose name reads as a kill stays a kill. The session is
  one run of Hunt.
- Win32 styles make it click-through and focus-free (`WS_EX_LAYERED | WS_EX_TRANSPARENT |
  WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`). `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`
  leaves it out of desktop captures: a GDI copy of the screen under it came back without it,
  and the NVIDIA Highlights clips of three matches played with it on don't show it.
  OBS's game capture reads the game's frames, so it never sees the window.
- **After an alt-tab.** Hunt sets `WS_EX_TOPMOST` on its window when it gets the focus and
  clears it when it loses it, so on the way back it lands above the overlay. Raising the
  overlay with `SetWindowPos(HWND_TOPMOST)` put it back in front in the z-order, but in
  borderless it stayed invisible over the game. Redrawing it (same content) and showing it
  again brought it back, and so did hiding and showing it, without taking the focus from Hunt. So once a second the
  overlay redraws, shows and raises its windows.
- **Window modes.** Switching the mode in Hunt's video settings and reading `game.cfg` (next to
  Game.log) gave `r_WindowType` 0 Windowed (a title bar, 1936x1100 outer at 1080p), 1
  Borderless and 2 Fullscreen borderless (both a 1920x1080 `WS_POPUP` window), 3 Fullscreen.
  Only 3 is exclusive: there `SHQueryUserNotificationState` says
  `QUNS_RUNNING_D3D_FULL_SCREEN` (3), against `QUNS_BUSY` (2) in the others, and the window
  isn't a popup. No other window shows over exclusive fullscreen, so Settings > In game reads
  `r_WindowType` (`gamelog.hunt_window_type`) and says so when it is 3.
- **Terms (checked December 2026).** The Hunt EULA (updated December 2026) bans cheats,
  bots, scripts and getting around anti-cheat, and doesn't mention overlays, screenshots or
  OCR. Crytek's general Terms of Service list as possible violations "tools meant to replace
  or supplement the CRYTEK's interfaces" and software that "intercepts or collects
  information in connection with the CRYTEK Services". That wording is broad enough to cover
  an overlay, the summary reader and reading Game.log. No ban for a non-injected overlay is
  on record, and Crytek support has called similar tools "use at your own risk". The overlay
  stays off by default, shows nothing the player can't see, and never touches the game.

## Building a Short (`shorts/`)

- **Grouping:** clips less than 24 s apart show the same fight and are merged by audio
  cross-correlation. The offsets matched the filename gaps to within about 0.3 s.
- **Game audio:** OBS track 1 is aligned to the NVIDIA clip by normalised
  cross-correlation (vectorised; the old `corr/sqrt(overlap)` was overlap-biased).
  The correct lag scores 0.31–0.69, wrong lags < 0.05, and the threshold is
  `OBS_MIN_CORR = 0.25`. Game-vs-mix correlation stays modest because the NVIDIA mix is often
  dominated by Discord voices. Summing the three tracks cancelled shared content (0.69 fell
  to 0.19), so only track 1 is used. Inside a full recording, both signals are low-passed
  at 500 Hz first (0.14 raw vs 0.34 filtered at the same lag).
- **Fallback:** without a usable track 1 (missing, low correlation, too short, or silent
  because the game wasn't hooked), the Short keeps NVIDIA's mix with Discord and the
  mic (`voices.audio_source`); Music only is the player's choice to leave voices out. There
  is no voice separation: Demucs `htdemucs_ft` also removes
  hunter screams, takes about 35 s per clip on the CPU and needs PyTorch, while the OBS
  track covers almost every fight (see the roadmap's "Decided against").
- **Death-screen cuts:** the death screen is dark, static and nearly grey (YAVG 24–29, YDIF
  < 1, SATAVG 0.8–1.0 at 320 px), while gameplay has YDIF ≥ 10. Runs with YAVG < 40,
  YDIF < 2 and SATAVG < 2.5, lasting ≥ 1 s (gaps < 1 s merged), are candidates. Dark
  scoped aiming in a barn passes all three, so **a run is cut only when Game.log shows the
  death UI open within 2 s of it**, and the window [kill − 2 s, kill + 1 s] is never cut.
  Validated on 29 merged fights: 10/10 real death runs cut, 3 dark-aiming false positives
  kept. Without a log, the video check alone decides. Cutting also hides the other
  players' names shown on the death screen.
- **Black tail:** `frame_stats` (one signalstats pass) also trims YAVG < 16 for > 0.15 s at the end.
- **Follow layout** (`shorts/follow.py`, default): a 1080×1080 crop that stays near the centre
  and pans towards strong motion. Highlighted silhouettes in Hunt are teammates, not
  enemies, so they are masked out. Tuned on 19 fights (motion threshold 28, centre prior 7,
  teammate mask dilation 6): mean |offset| 102 → 66 px, frames > 60 px off-centre
  66 % → 44 %. Driven by `work\<group>\follow.cmd` through `sendcmd` + `crop@fol`, rendered
  with `cwd` = the group's work dir.
- **Kill banner:** Georgia Bold brass "KILL / DOUBLE KILL / TRIPLE KILL" at y = 250, fading
  in and out over 2.2 s at the first kill.
- **Music:** `music_features` caches RMS, tempo and first-beat offset in `work\_music.json`.
  Tempo is log-spectral flux, then an autocorrelation weighted by a log-normal prior around
  120 BPM, then a fine search (±3 %) for the period and phase that put the most onset
  strength on the grid. A plain argmax made octave errors on the starter pack (64.7 / 125 /
  187.5 BPM where the beat grid fits 130 / 83 / 96). The autocorrelation period alone is off
  by ~0.3 %, which drifts the grid by over 100 ms across a track. The flux sees an onset
  88.6 ms early (std 2.6 ms, synthetic clicks), and `ONSET_LAG` corrects that. On synthetic
  click tracks the first beat lands within ±4 ms. `pick_music` targets 85 BPM + 25 per extra kill and prefers louder
  tracks. `beat_start` starts on `beat0 + k · period` within the first 30 s.

## App (`app/`, `ui/`)

- A stdlib `ThreadingHTTPServer` on 127.0.0.1 checks Host (DNS rebinding) and Origin
  (cross-site POSTs). The UI is shown in pywebview (WebView2). Caches live in `work\_app`
  in the app root (thumbnails, OBS remuxes, offsets).
- Window chrome: AUMID `HuntCompanion.App` (plus HKCU `AppUserModelId` DisplayName/IconUri
  for the toast header), DWM caption #14110e with text #e8dcc4, set in the `shown` event.
  `assets/icon.ico` small sizes are hand-drawn by `tools/make_icon.py`, so the "H" stays
  legible at 16 px.
- Tray (`app/tray.py`, ctypes Shell_NotifyIcon): status dot, menu rebuilt on open, balloon =
  Windows 11 toast, click → `NIN_BALLOONUSERCLICK` → open that fight. Closing the window
  hides to the tray.
- The Tracks player plays the NVIDIA picture with each OBS track cut at the cached offset.
- OBS records the game and Discord much quieter than NVIDIA's clip: on 6 replays both sat
  x4.3-4.7 (about +13 dB) louder in the NVIDIA clip, whose peaks go above 0 dBFS, while OBS
  track 1 peaked near -15 dBFS. The mic is not in NVIDIA's mix. The app measures that gain per
  clip (`align.mix_gain`, least squares over the aligned span, cached with the offset), and the
  Tracks player plays Game and Discord through Web Audio at that gain times the slider, then
  through one limiter. Shorts are unaffected: the render normalises to -14 LUFS.
  Trimmed tracks line up within 0.25 ms.
- `data\records.json` holds loadouts, the loadout per night and the weapon per fight.
  `data\items.json` comes from the wiki.gg API (CC BY-SA 4.0), and `price_changes` diffs
  each refresh against the previous file.

## The program Windows sees (`launcher/`, `app/startup.py`)

- **`venv\Scripts\Hunt Companion.exe`** is pythonw.exe with our name: it loads `python312.dll` (found
  through `pyvenv.cfg`) and calls `Py_Main` with the arguments it got. Python runs inside it, so
  `sys.executable` is this exe and every child process (watcher, overlay, renders) is listed as Hunt
  Companion too. The venv's own pythonw.exe starts a second process; this one doesn't.
  `scripts\build_launcher.ps1` compiles it with the C# compiler in the .NET Framework that ships with
  Windows, so nothing is downloaded. Without it, `paths.program()` falls back to pythonw.exe.
- Processes are still recognised by their command line (`-m hunt_companion watcher`), under either
  exe name.
- **Start with Windows** is one shortcut in the Startup folder that runs `app --tray`, which starts
  the watcher. `--tray` opens no window, so WebView2 isn't loaded until the first time the app is
  opened (55 MB for the app against 119 MB plus WebView2's own processes).
- Windows keeps its own switch per entry (`StartupApproved\StartupFolder`, an odd first byte is off).
  Setup never undoes it; turning the setting on in the app does. Setup also replaces the watcher-only
  shortcut of 0.1.0, which showed no icon and was listed as Python.

## Versions and releases (`updates.py`, `scripts/update.ps1`)

- `hunt_companion.__version__` is the version. `CHANGELOG.md` holds one `## [X.Y.Z]`
  section per release, and a test fails when the current version has none.
- Pushing a `vX.Y.Z` tag runs `.github/workflows/release.yml`: the tests, a check that the
  tag matches `__version__`, then `gh release create` with that changelog section as notes.
  Versions stay 0.x until install and update are smooth, and each release needs the
  owner's go-ahead.
- The update check reads `releases/latest` from the GitHub API without a token (60 requests
  an hour per IP; the app makes one a day) and caches it in `data\update.json`. A 404 means
  no release yet. Network errors keep the cached answer, and the app tries again after an
  hour. The app answers from the cache at once and refreshes a stale one in a background
  thread, so opening it never waits on GitHub.
- `update.ps1` checks before it stops anything: a git checkout on a branch or with local
  changes is refused, so a developer's work is never moved. GitHub answers a missing tag
  zip with an HTML page, so the download counts only when it starts with the zip magic `PK`.
  Copying with `robocopy /E` adds and replaces files but deletes none, and skips `venv`.

## Map layer (`maps.py`, `ui/js/map.js`, `tools/map_images.py`)

- **Images.** The wiki has a blank 2048×2048 PNG per map (`File:Map <name> Blank.png`), the
  same square as the in-game map without labels. Its file pages carry `{{License|game}}`
  ("owned by Crytek and/or its licensors"), not CC BY-SA like the wiki's text, so the images
  are downloaded onto the user's PC and never committed. The wiki's CDN serves an optimised
  copy: on all four maps the served bytes hash differently from the API's `sha1`, at the
  same pixel size. So a download is checked by content (PNG signature, the IHDR size the API
  states, at least 1 MB), and the API `sha1` is kept in `<id>.source.json` as the revision:
  a map is downloaded again only when the wiki's upload changes.
- **Positions** are fractions (0..1) of the square map, so marks fit any copy of the image.
  The UI scales the sheet with a CSS transform and counter-scales each mark (`--inv`), so
  marks keep their size at every zoom.
- **Fan sites.** Checked for map data: none has a data licence. huntshowdownravenhq.com (its
  footer credits Crytek for the art and grants nothing), hunt.kamille.ovh (public JSON, 32
  point categories) and beforethehunt.com (robots.txt disallows `/api/`) are linked to, never
  scraped. A compilation of positions is protected in the EU (database right) even where
  single facts are not, so their data needs the owner's permission. huntshowdownravenhq.com
  has one maps page with a map picker, so the app links to that page for every map.
- The app opens external pages only by key (`maps.LINKS`), never a URL sent by the page.
