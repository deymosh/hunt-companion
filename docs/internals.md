# How Hunt Companion works

The design and the measurements behind each threshold. `README.md` covers what the user
sees; this file covers why the code does what it does. Numbers are measured on real
captures unless marked otherwise.

## What the game gives us

Hunt has no API. Overwolf dropped Hunt in 2023, and `attributes.xml` lost its match stats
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
  from every kill but one trade, where the kill and the death clip share a second and the
  death is the higher clip number. Only a finished match is trusted (a live or alt-F4'd
  match may not have logged the death yet); without one the name decides ("matado" or
  "kill").
- **Game.log** (`<Steam>\steamapps\common\Hunt Showdown 1896\USER`, plus `LogBackups\`):
  match start and end, map, death screens, region, party and lobby size. **It never logs
  kills.** Line stamps are UTC, and the header holds local time and its offset.
- **OBS** captures, for clean per-app audio.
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
- Stats group matches by "night" (06:00 to 06:00), because calendar days split sessions.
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
  the companion is the main job, and Shorts are made when the user asks. `between_matches` renders fights with OBS
  tracks 10 s after a logged match end, at IDLE priority on a thread (a blocking render
  would miss OBS saves). Fights that need Demucs wait until Hunt closes. Progress lines
  `@@progress {json}` feed the app's stage display.
- Duplicate clips: with `watcher.remove_nvidia_original`, NVIDIA's file is deleted only once
  `raw\` holds a file of the same size (permanently: the clip itself stays in `raw\`). A clip
  deleted in the app has no copy in `raw\`, so its NVIDIA file is never touched.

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
  because the game wasn't hooked), Demucs `htdemucs_ft` removes the voices. It works well
  on mic and Discord, but it also removes some in-game hunter screams, which a generic
  voice model can't tell from people. Gunshots are mostly kept.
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

## Voice separator (optional, `tools/sep_*.py`)

Fine-tunes the htdemucs_ft vocals specialist (`models[3]`) on synthetic mixes made from our
own OBS replays: track 1 counts as game (screams included), tracks 2 and 3 as voice, and
20 % of the mixes have no voice, to teach scream retention. The loss covers the vocals and
the sum of the other stems, because `--two-stems` builds no_vocals that way. Splits are
per fight and sticky. `sep_eval.py` installs a run only when game SI-SDR ≥ base and leak p90
≤ base + 0.5 dB. Real training needs `scripts\setup.ps1 -Gpu` and more replays.

## App (`app/`, `ui/`)

- A stdlib `ThreadingHTTPServer` on 127.0.0.1 checks Host (DNS rebinding) and Origin
  (cross-site POSTs). The UI is shown in pywebview (WebView2). Caches live in `work\_app`
  (thumbnails, OBS remuxes, offsets).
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
