# Hunt Companion guide

Everything the app does, and how to do each part by hand. The [README](../README.md) is the
short version; [internals.md](internals.md) explains how it works and why.

## The app

Open it with the **Hunt Companion** desktop shortcut or **Ctrl+Alt+H**. You can also run `venv\Scripts\Hunt Companion.exe` in the Hunt Companion folder, or `venv\Scripts\python.exe -m hunt_companion app --browser` to open it in your browser.

- **Clips**: fights grouped by match (map and time from Game.log), with thumbnails, kill and death badges, and the NVIDIA clip. When an OBS replay exists, **Tracks** plays the same moment with a mute button and a volume for each of Game, Discord and Mic. Game and Discord play at the NVIDIA clip's loudness (OBS records them quieter).
- **Copy clip** (Ctrl+C) puts a small video of the fight on the clipboard: paste it in Discord or any chat with Ctrl+V. It is under 10 MB (Discord's limit without Nitro), starts 14 s before the first kill, leaves the death screen out, joins the clips of a double kill, and has the game's sound without voices when OBS recorded the fight. A fight without that sound keeps the voices, and the app says so. The first time takes about 10 s; after that it is instant.
- The fight list has search and filters (Kills, Has tracks, favorites). Kills show as tally marks on the thumbnail; death-only fights are greyed. Players show the frame of the event before you press play.
- Each fight can be favorited or deleted. Deleted files go to the Recycle Bin.
- **Stats**: every number says where it comes from: chips under the totals give each source's coverage (Game.log for every match, NVIDIA clips since clip capture began, summary screens since summary reading began). Totals (with Steam's own all-time hours next to the hours in matches); per map, and per mode when you played more than Bounty Hunt: share of time, extraction rate, K/D over the matches since clip capture and mean Hunt Dollars; matches per night (06:00 to 06:00). **The wait** is a 24-hour pocket watch: one bar per hour, as long as you usually wait at that hour from searching or readying up to the loading screen, with a hand at the time now. Point at a bar to read it. Next to it, **Records** keeps your best and worst so far: most kills, longest run of extractions, quickest way out with a bounty, longest match and wait, busiest night. **Earnings** sums the summary screens: Hunt Dollars, XP, bounty, monsters, Blood Bonds, event points and Judgment Marks per match and per hour, the mean when you extracted against when you died (with how many of each), the total, your best match and how many matches read that value. **Sessions** shows K/D per night next to the extraction rate over your last 30 finished matches (each night's own rate as a faint tick), and one row per night with matches, time, maps, Hunt Dollars and XP, extractions and K/D. The match history from Game.log reads Extracted or Died (a dash when the log has no clear end, e.g. after alt-F4 or a crash) with every summary value in its own column. The extraction rate counts only matches with a known result. Failed joins and the shooting range are listed but not counted; matches under 3 minutes are tagged "short" and Bounty Clash matches "Clash".
- **Matches** (manual mode): full-match recordings on a timeline. Mark kills and deaths (or fix ones NVIDIA missed), and each marked fight appears in Clips like any other.
- **Map** (key P): the four maps with your own marks, in five groups, each with its own badge shape and colour: spawns and exits (hunter spawn, extraction wagon and boat), threats (Rotjaw, Hellborn), places (compound names, hunting and watch towers, workbench, armory, cash register, dog kennel, chicken coop, easter egg), supply (firefighter, military, medical, clockmaker's and postal supply, beetle cocoon) and your own clues, fights and notes. Compound names are written on the map as text. Pick a mark on the right, then click the map; click a mark to name it, change its category or delete it, and drag your own marks to move them. Scroll or **+**/**−** to zoom, drag to move around. The eye on each group hides it, Shift+click hides one kind of mark, and the shared layer (marks that come with the app) can be switched off. A map name in Stats > Matches, or the Map button on a match recording, opens that map for that match: new marks are linked to it and its fights are ringed. "ravenhq map" opens huntshowdownravenhq.com's map in your browser. See Map layer below.
- **Loadouts** (key O): build a loadout from the item list as a requisition slip with its total cost, tag which loadout you used on which night, and see the prices that changed since the last item update. Each fight header has a weapon select ("won with").
- **Settings** (saved in `%LOCALAPPDATA%\HuntCompanion\config.json`, read by the app and the watcher): removing NVIDIA's copy of each clip, OBS on/off, **Capture** (clips from OBS and their key, full-match recording auto/on/off, quality, what to keep after cutting, retention days and GB limit), tray and notification options, and Storage (disk use per folder, clear caches).
- Press **?** for keyboard shortcuts.
- The status bar at the bottom shows Hunt, the watcher (start/stop), OBS and NVIDIA Highlights. The H mark in the top bar goes back to Clips. The Log drawer shows the end of the watcher log.
- **Tray icon**: shows whether the watcher runs (dot: green ok, amber needs attention, red stopped), with Open, Start/Stop watcher, folders and Quit. Closing the window keeps the app in the tray. Settings > App > **Start with Windows** puts the icon there and starts the watcher when you sign in, without opening the window; you can also switch it off in Windows (Settings > Apps > Startup), where it is listed as Hunt Companion. A notification says when a clip you copied is ready, if the window is hidden. Windows 11 puts new tray icons in the overflow (^); drag it to the taskbar to keep it visible. Errors go to `logs\app.log` in the app folder.

The app is a local server on `127.0.0.1` with the `hunt_companion/ui` folder shown in a WebView2 window (pywebview). It only answers requests from itself. Capture keeps running when the app is closed, because the watcher is a separate process.

### Where your files live

| Folder | What's in it |
|---|---|
| `%USERPROFILE%\Videos\Hunt Clips` | What you browse: `raw\` (clips, `obs\` replays, `matches\` recordings and their marks), and `obs_buffer\` (where OBS writes before the watcher files a replay). |
| `%LOCALAPPDATA%\HuntCompanion` | The app's own files: `config.json`, `data\` (match archive, records, summaries, items, map images), `work\` (caches), `logs\` (`app.log`, `watcher.log`). |

The Videos folder is wherever Windows has it (another drive or OneDrive included). `--base DIR` on `app`, `watcher` and `clip` puts both parts in one folder instead (test instances); the app passes it on to what it starts. Versions before this layout kept everything in `Hunt Clips`: to keep your settings and archive, stop the watcher and the app and move `config.json`, `data`, `work`, `models`, `training` and the `*.log` files to the new folder (logs into `logs\`).

## Updates

Once a day the app asks GitHub for the latest release of Hunt Companion (only the public
release list is read; nothing about you is sent). Settings > App > Check for updates turns
it off, and **Check now** asks right away. When a newer release is out, a brass button
shows in the top bar, and **Settings > App > Update** installs it. How depends on the copy you have:

- **Installed**: the app downloads the release's installer, checks it against the SHA-256 GitHub publishes for
  it, and runs it. The app and the watcher close and open again by themselves.
- **Portable**: **Download** opens the release page. Close the app and unzip the new one over the folder.
- **From the source**: the steps below.

1. A PowerShell window opens with `scripts\update.ps1`. It closes the app and the watcher.
2. A folder from the release zip gets the new release's files copied over it (`venv` is
   kept). A git checkout that sits on a release tag moves to the new tag. A git checkout on
   a branch, or with local changes, is left alone: update it with git yourself.
3. `scripts\setup.ps1` runs (it is safe to run again and installs any new requirement),
   then the app starts again.

Uninstalling (Windows Settings > Apps) removes the program and its start with Windows, and leaves your clips,
settings and match history. ffmpeg and OBS stay too: other programs may use them.

Your clips and settings live outside the program folder, so an update never touches them.
`python -m hunt_companion --version` prints the version, and [CHANGELOG.md](../CHANGELOG.md)
lists what each release changed.

## Match data (Game.log)

Hunt has no API, and since 2024 it no longer writes match stats to `attributes.xml`. `hunt_companion/gamelog.py` reads `Game.log` and `LogBackups\*.log` from the Hunt install folder. It's read-only and safe with anti-cheat. From these logs it gets match start and end, the map, and death screens. Line times in the log are UTC, and the header holds the local start time and the UTC offset. **Kills are not logged**, so NVIDIA Highlights stays the kill trigger, and the summary screen gives each match's kill count (see below). The death screen also opens when you look back at your own body, so the watcher tells a death by the line Hunt writes next to it. Run `python -m hunt_companion matches` to list your matches.

Each match also gets the server **region**, the **squad** size (players in your party in the menu when the match started; 1 = solo) and the **lobby** size (most players seen in the session). Only logs from build 58 on have these lines, so older matches show none. No player names are ever stored.

**Our own archive.** Hunt rotates its logs and an uninstall deletes them, so the app keeps its own records in `data\` in the app folder:
- `logs\<name>.<size>.log.gz`: a compressed copy of every finished log (about 10× smaller), re-parsed when the parser learns something new;
- `matches.json`: every match ever seen. A parse updates matches but never removes one, so stats survive without any log file;
- `records.json`: your loadouts, the loadout per night and the weapon per fight;
- `items.json`: the item list (see Loadouts);
- `map_points.json` and `maps\`: your map marks and the map images (see Map layer).

## Match summary (XP, Hunt Dollars, kills)

Game.log has no XP, Hunt Dollars or kills, so the companion reads them from Hunt's summary page after each match. When the summary opens (Game.log says so), the watcher waits for the page to finish drawing (about 15 s after an extraction; it looks once a second, in memory), reads it **once** with the OCR built into Windows (nothing to install), and adds the numbers to that match: XP (hunter and bloodline), Hunt Dollars, hunters killed, bounty, monsters, battle pass points, Blood Bonds and Judgment Marks. Judgment Marks are small grey digits that the OCR misses, so values it misses on the rewards row are read by their shape (at 1080p and above). Leaving the summary early still keeps what was already on screen. The screenshot stays in memory and is never saved; the player names on it are never kept. Stats > Matches shows the XP and Dollars columns, and a match's kills come from its summary when it was read (a small brass dot), else from the NVIDIA clips. Assists aren't on the summary screens, so they aren't read.

Settings > In game:
- **Read the match summary**: *When it opens* (default) or *Only with the key*.
- **Summary key** (default **F8**): reads the summary page again, for example after a misread, or the first time in key-only mode. It's only taken from Hunt between matches, so in a match the key stays Hunt's. Click the key, then press the new one; Backspace turns it off. If another program already uses the key, the watcher log says so.

It reads the summary page (the first tab). Measured at 900p to 4K on 16:9 screens; 720p misreads, and ultrawide screens are untested.

## Overlay (off by default)

Two switches in Settings > In game:
- **Kill counter**: this match's kills as oxblood tally marks and your deaths, with the session (since Hunt started) below. It sits in the top-right corner of Hunt, under NVIDIA's FPS numbers, from match start until you leave the summary. Kills and deaths come from your clips as they're saved, a few seconds after the moment. NVIDIA sometimes doesn't save a clip, so once the summary is read its "hunters killed" replaces the match's kill count, and the session total follows.
- **Status notes**: a short note when a match starts, a clip is saved, a recording starts or stops, and when the summary is read. Each fades out after a few seconds.

Both never take a click or the focus, they're left out of screen recordings (NVIDIA's clips don't show them), and they're windows of their own: nothing is drawn into the game. They show in every window mode of Hunt but **Fullscreen**, which covers every other window: pick Fullscreen borderless (or Borderless, or Windowed) in Hunt's video settings. Settings > In game says so when Hunt is set to Fullscreen.

Crytek's Terms of Service word "tools meant to supplement the interfaces" broadly; the overlay and the summary reader only show and keep what you can already see, but use them at your own judgement.

## The watcher

The watcher (`python -m hunt_companion watcher`) runs in the background (`scripts\start_watcher.bat` / `scripts\stop_watcher.bat`; log in `%LOCALAPPDATA%\HuntCompanion\logs\watcher.log`):

1. When `HuntGame.exe` starts, it launches OBS minimized to the tray and turns on the replay buffer (45 s). It turns the buffer off again when Hunt closes.
2. NVIDIA Highlights writes a clip into `%LOCALAPPDATA%\Temp\Highlights\Hunt  Showdown`. The watcher then immediately sends OBS `SaveReplayBuffer`, so the same moment is saved with separate tracks.
3. The NVIDIA clip is copied to `raw\` (with Settings > Watcher > Remove NVIDIA's copy on, NVIDIA's file is then deleted once the copy is verified, so the clip isn't stored twice; NVIDIA's gallery no longer lists it), and the OBS replay is moved to `raw\obs\<clip name>.obs.mkv`. Clips that appear within 3 s of each other (kill + death) share one replay. By default the replay's video is dropped right away and only its three audio tracks are kept (about 3 MB instead of 150 MB): the Tracks player shows the NVIDIA picture. To keep the video, turn on Settings > Watcher > Keep OBS video.

A copied clip aligns each OBS replay to its NVIDIA clip by audio cross-correlation **on OBS track 1 itself** (the tracks are not sample-aligned with each other, so they must not be summed), and uses that track as its sound. If the replay is missing or can't be trusted (low correlation, too short, or a silent track 1, meaning the game wasn't hooked), it keeps NVIDIA's own mix, which has the game with Discord. Verified with Hunt running: track 1 correlates 0.31–0.69, wrong lags under 0.05.

## OBS settings

Setup creates its own **HuntCompanion** profile and scene collection and leaves your other OBS profiles alone. To make the same settings by hand:

1. **Tools → WebSocket Server Settings**: enable it, port 4455, enable authentication. The watcher reads the password from OBS's own config.
2. **Settings → Output → Output Mode: Advanced → Recording**: Type Standard, Format **mkv**, Audio Track **1, 2, 3** ticked, Encoder **NVIDIA NVENC H.264**, Rate control CQP 23, Preset P5. Recording path: `...\Videos\Hunt Clips\obs_buffer`.
3. **Settings → Output → Replay Buffer**: enable, Maximum Replay Time **45 s**, Maximum Memory 1024 MB.
4. **Settings → Video**: Base and Output 1920×1080, FPS 60.
5. **Settings → Audio**: set Desktop Audio and Mic/Aux to **Disabled**. Global devices go to every track and would leak voices into track 1.
6. Scene **Hunt** with these sources:
   - **Game Capture**: capture a specific window, `[HuntGame.exe]`, window match priority "executable".
   - **Application Audio Capture** "Hunt Audio": window `[HuntGame.exe]`. In **Edit → Advanced Audio Properties**, tick **track 1 only**.
   - **Application Audio Capture** "Discord Audio": `[Discord.exe]`, **track 2 only**.
   - **Audio Input Capture** "Mic": default device, **track 3 only**.

## Clips without NVIDIA Highlights

With an AMD or Intel card, or with Highlights off, turn on Settings > Capture > **Save clips with OBS**. The watcher then makes the clips from OBS's replay buffer, which holds the last 45 seconds:

- **Deaths** save themselves, a few seconds after the death screen opens. Going back to your own body while you spectate doesn't make a clip. Going down counts as a death even when a teammate picks you up, as it does in NVIDIA's clips.
- **Kills** need a key, because nothing in Hunt's log says you got one. Press **F8** within 45 seconds of the kill. The watcher takes the key from Hunt only during a match and only with this on; outside a match the same key reads the summary. Change it with **Keep the last 45 seconds**.

They show up in Clips like any other fight, with Tracks and Copy clip. A kept kill is copied whole, because the app doesn't know which second it happened. Each clip takes about 75 MB at balanced quality. While this is on, *auto* doesn't record whole matches; with Highlights on, NVIDIA's clips are used and this does nothing.

It's off by default until its cost in a match is measured. After each match the watcher log says how many frames OBS drew late or dropped.

## Manual mode (full-match recording)

Without NVIDIA Highlights (AMD/Intel GPU, or Highlights off) and with **Save clips with OBS** off, nothing makes clips, so the watcher records whole matches with OBS instead: it starts recording when Game.log logs a match start and stops at the match end. Settings > Capture > Record matches: **auto** (only when nothing else makes clips, the default), **on** (always, e.g. to add marks NVIDIA missed), or **off**.

- Recordings go to `raw\matches\<match id>.rec.mkv` (tracks 1 game, 2 Discord, 3 mic) with a `.rec.json` beside them. Marks are saved in `<id>.marks.json`.
- In the **Matches** tab, mark kills and deaths on the timeline. Marked fights join the Clips tab. A mark within 3 s of an NVIDIA event of the same kind counts as the same event.
- **Disk rules** (Settings > Capture): two days after you last changed its marks, the full file is replaced by parts of ±30 s around each fight ("keep fights"; stream copy, so no quality loss). Recordings with no marks are deleted after *keep days*. Beyond *max GB* the oldest go first, but never one from the last 24 h or one you marked.
- **Quality and encoder**: high (CQP 23, ~11.7 GB/h), balanced (13 Mbps, ~5.9 GB/h, default) or small (8 Mbps, ~3.6 GB/h). The OBS encoder follows the GPU: NVENC on NVIDIA, AMF on AMD, QuickSync on Intel, x264 otherwise. `capture/obs.sync_encoder()` writes this into the HuntCompanion profile right before OBS starts (OBS only reads its profile at start). AMD and Intel paths are untested on real hardware.

## Item list and loadouts

`tools\hunt_items.py` builds `data\items.json` (weapons and variants, tools, consumables, traits, ammo, with prices) from the [Hunt: Showdown wiki](https://huntshowdown.wiki.gg) API. Wiki text is CC BY-SA 4.0; the source and licence are stored in the file. API responses are cached in `data\_wiki_cache`, so re-runs are cheap; `--refresh` fetches again. Each run diffs the prices against the previous file and stores the result as `price_changes` (changed, new and removed items). When nothing changed, the last change set is kept, so the app keeps showing what changed in the last patch.

## Map layer

- **Images**: `tools\map_images.py` (run by setup; the Map tab has the same button) downloads the four blank maps (2048 px PNG, about 25 MB) from the [wiki](https://huntshowdown.wiki.gg/wiki/Maps) into `data\maps\<level id>.png`, with a `.source.json` beside each. The wiki's file pages say the maps are Crytek's art, so they stay on your PC. Re-runs only download a map the wiki has re-uploaded. Your own image works too: put it in `data\maps` named after the level id (`cemetery` Stillwater Bayou, `civilwar` Lawson Delta, `creek` DeSalle, `colorado` Mammon's Gulch), square and covering the whole map.
- **Your marks**: `data\map_points.json`, written atomically. Positions are fractions of the map from its top-left corner, so they fit any copy of the image. A mark has a category, an optional name, and, for marks placed from a match, that match's id. Nothing about other players is stored.
- **Shared marks**: `hunt_companion\data\map_points.json` comes with the app under CC0. They are placed by hand from the in-game map, never copied from fan sites. To add some, mark them in the app and use "Copy my marks as shared points" (it leaves out fights, matches and dates), then paste them into that file.
- Game.log only says which map a match was on, so marks always come from you.
