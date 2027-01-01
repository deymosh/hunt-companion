# Hunt Companion guide

Everything the app does, and how to do each part by hand. The [README](../README.md) is the
short version; [internals.md](internals.md) explains how it works and why.

## The app

Open it with the **Hunt Companion** desktop shortcut or **Ctrl+Alt+H**. You can also run `venv\Scripts\Hunt Companion.exe` in the Hunt Companion folder, or `venv\Scripts\python.exe -m hunt_companion app --browser` to open it in your browser.

- **Clips**: fights grouped by match (map and time from Game.log), with thumbnails, kill and death badges, and the NVIDIA clip. When an OBS replay exists, there's a **Tracks** player that lets you mute each of Game, Discord and Mic and set its volume. Game and Discord play at the NVIDIA clip's loudness (OBS records them quieter). It also has a Short preview, **Render / Re-render** with a layout picker (follow, square, 4:3, stack, fit; keys 1–5), music volume and audio source, a live render log, and "Show in Explorer".
- The fight list has search and filters (Kills, Has Short, Has tracks, favorites). Kills show as tally marks on the thumbnail; death-only fights are greyed. Players show the frame of the event before you press play.
- Each fight can be favorited or deleted (only the Short, or the whole fight). Deleted files go to the Recycle Bin.
- Rendering shows its stages (align clips, encode) in the Render panel and in the top bar.
- **Stats**: every number says where it comes from: chips under the totals give each source's coverage (Game.log for every match, NVIDIA clips since clip capture began, summary screens since summary reading began). Totals (with Steam's own all-time hours next to the hours in matches); per map, and per mode when you played more than Bounty Hunt: share of time, extraction rate, K/D over the matches since clip capture and mean Hunt Dollars; matches per night (06:00 to 06:00). **The wait** is a 24-hour pocket watch: one bar per hour, as long as you usually wait at that hour from searching or readying up to the loading screen, with a hand at the time now. Point at a bar to read it. Next to it, **Records** keeps your best and worst so far: most kills, longest run of extractions, quickest way out with a bounty, longest match and wait, busiest night. **Earnings** sums the summary screens: Hunt Dollars, XP, bounty, monsters, Blood Bonds, event points and Judgment Marks per match and per hour, the mean when you extracted against when you died (with how many of each), the total, your best match and how many matches read that value. **Sessions** shows K/D per night next to the extraction rate over your last 30 finished matches (each night's own rate as a faint tick), and one row per night with matches, time, maps, Hunt Dollars and XP, extractions and K/D. The match history from Game.log reads Extracted or Died (a dash when the log has no clear end, e.g. after alt-F4 or a crash) with every summary value in its own column. The extraction rate counts only matches with a known result. Failed joins and the shooting range are listed but not counted; matches under 3 minutes are tagged "short" and Bounty Clash matches "Clash".
- **Matches** (manual mode): full-match recordings on a timeline. Mark kills and deaths (or fix ones NVIDIA missed), then render the marked fights like any other.
- **Map** (key P): the four maps with your own marks, in five groups, each with its own badge shape and colour: spawns and exits (hunter spawn, extraction wagon and boat), threats (Rotjaw, Hellborn), places (compound names, hunting and watch towers, workbench, armory, cash register, dog kennel, chicken coop, easter egg), supply (firefighter, military, medical, clockmaker's and postal supply, beetle cocoon) and your own clues, fights and notes. Compound names are written on the map as text. Pick a mark on the right, then click the map; click a mark to name it, change its category or delete it, and drag your own marks to move them. Scroll or **+**/**−** to zoom, drag to move around. The eye on each group hides it, Shift+click hides one kind of mark, and the shared layer (marks that come with the app) can be switched off. A map name in Stats > Matches, or the Map button on a match recording, opens that map for that match: new marks are linked to it and its fights are ringed. "ravenhq map" opens huntshowdownravenhq.com's map in your browser. See Map layer below.
- **Loadouts** (key O): build a loadout from the item list as a requisition slip with its total cost, tag which loadout you used on which night, and see the prices that changed since the last item update. Each fight header has a weapon select ("won with").
- **Music**: the tracks in `music\`, with a preview player, how many Shorts use each, and each track's licence. CC BY tracks have a **Copy credit** button (put it in the Short's description), and fights list the credit they need. "Download the starter pack" fetches the default tracks.
- **Settings** (saved in `%LOCALAPPDATA%\HuntCompanion\config.json`, read by the renderer and the watcher): default layout, kill banner on/off, music volume, seconds kept before and after, audio source, when the watcher renders (manual by default; or after Hunt closes, between matches, or right away), removing NVIDIA's copy of each clip, OBS on/off, **Capture** (full-match recording auto/on/off, quality, what to keep after cutting, retention days and GB limit), tray and notification options, and Storage (disk use per folder, clear caches).
- Press **?** for keyboard shortcuts.
- The status bar at the bottom shows Hunt, the watcher (start/stop), OBS and NVIDIA Highlights. The H mark in the top bar goes back to Clips. The Log drawer shows the end of the watcher log.
- **Tray icon**: shows whether the watcher runs (dot: green ok, amber needs attention, red stopped), with Open, Start/Stop watcher, folders and Quit. Closing the window keeps the app in the tray. Settings > App > **Start with Windows** puts the icon there and starts the watcher when you sign in, without opening the window; you can also switch it off in Windows (Settings > Apps > Startup), where it is listed as Hunt Companion. A notification says when a new Short is ready; clicking it opens that fight. Windows 11 puts new tray icons in the overflow (^); drag it to the taskbar to keep it visible. Errors go to `logs\app.log` in the app folder.

The app is a local server on `127.0.0.1` with the `hunt_companion/ui` folder shown in a WebView2 window (pywebview). It only answers requests from itself. Capture keeps running when the app is closed, because the watcher is a separate process.

### Where your files live

| Folder | What's in it |
|---|---|
| `%USERPROFILE%\Videos\Hunt Clips` | What you browse: `raw\` (NVIDIA clips, `obs\` replays, `matches\` recordings and their marks), `shorts\`, `music\`, and `obs_buffer\` (where OBS writes before the watcher files a replay). |
| `%LOCALAPPDATA%\HuntCompanion` | The app's own files: `config.json`, `data\` (match archive, records, summaries, items, map images), `work\` (render work files and caches), `logs\` (`app.log`, `watcher.log`). |

The Videos folder is wherever Windows has it (another drive or OneDrive included). `--base DIR` on `app`, `watcher` and `render` puts both parts in one folder instead (test instances); the app passes it on to the renders and the watcher it starts. Versions before this layout kept everything in `Hunt Clips`: to keep your settings and archive, stop the watcher and the app and move `config.json`, `data`, `work`, `models`, `training` and the `*.log` files to the new folder (logs into `logs\`).

## Updates

Once a day the app asks GitHub for the latest release of Hunt Companion (only the public
release list is read; nothing about you is sent). Settings > App > Check for updates turns
it off, and **Check now** asks right away. When a newer release is out, a brass button
shows in the top bar, and **Settings > App > Update** installs it:

1. A PowerShell window opens with `scripts\update.ps1`. It closes the app and the watcher.
2. A folder from the release zip gets the new release's files copied over it (`venv` is
   kept). A git checkout that sits on a release tag moves to the new tag. A git checkout on
   a branch, or with local changes, is left alone: update it with git yourself.
3. `scripts\setup.ps1` runs (it is safe to run again and installs any new requirement),
   then the app starts again.

Your clips, Shorts and settings live outside the program folder, so an update never touches them.
`python -m hunt_companion --version` prints the version, and [CHANGELOG.md](../CHANGELOG.md)
lists what each release changed.

## Match data (Game.log)

Hunt has no API, and since 2024 it no longer writes match stats to `attributes.xml`. `hunt_companion/gamelog.py` reads `Game.log` and `LogBackups\*.log` from the Hunt install folder. It's read-only and safe with anti-cheat. From these logs it gets match start and end, the map, and death screens. Line times in the log are UTC, and the header holds the local start time and the UTC offset. **Kills are not logged**, so NVIDIA Highlights stays the kill trigger, and the summary screen gives each match's kill count (see below). Death screens also include downs where you were revived. Run `python -m hunt_companion matches` to list your matches.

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
- **Kill counter**: this match's kills as oxblood tally marks and your deaths, with the session (since Hunt started) below. It sits in the top-right corner of Hunt, under NVIDIA's FPS numbers, from match start until you leave the summary. Kills and deaths come from your NVIDIA clips as they're saved, a few seconds after the moment. NVIDIA sometimes doesn't save a clip, so once the summary is read its "hunters killed" replaces the match's kill count, and the session total follows.
- **Status notes**: a short note when a match starts, a clip is saved, a recording starts or stops, and when the summary is read. Each fades out after a few seconds.

Both never take a click or the focus, they're left out of screen recordings (NVIDIA's clips don't show them), and they're windows of their own: nothing is drawn into the game. They show in every window mode of Hunt but **Fullscreen**, which covers every other window: pick Fullscreen borderless (or Borderless, or Windowed) in Hunt's video settings. Settings > In game says so when Hunt is set to Fullscreen.

Crytek's Terms of Service word "tools meant to supplement the interfaces" broadly; the overlay and the summary reader only show and keep what you can already see, but use them at your own judgement.

## The watcher

The watcher (`python -m hunt_companion watcher`) runs in the background (`scripts\start_watcher.bat` / `scripts\stop_watcher.bat`; log in `%LOCALAPPDATA%\HuntCompanion\logs\watcher.log`):

1. When `HuntGame.exe` starts, it launches OBS minimized to the tray and turns on the replay buffer (45 s). It turns the buffer off again when Hunt closes.
2. NVIDIA Highlights writes a clip into `%LOCALAPPDATA%\Temp\Highlights\Hunt  Showdown`. The watcher then immediately sends OBS `SaveReplayBuffer`, so the same moment is saved with separate tracks.
3. The NVIDIA clip is copied to `raw\` (with Settings > Watcher > Remove NVIDIA's copy on, NVIDIA's file is then deleted once the copy is verified, so the clip isn't stored twice; NVIDIA's gallery no longer lists it), and the OBS replay is moved to `raw\obs\<clip name>.obs.mkv`. Clips that appear within 3 s of each other (kill + death) share one replay. By default the replay's video is dropped right away and only its three audio tracks are kept (about 3 MB instead of 150 MB). The Shorts only use the audio, and the app's Tracks player shows the NVIDIA picture instead. To keep the video, turn on Settings > Watcher > Keep OBS video.
4. Rendering follows Settings > Watcher > When to render. The default is **manual**: fights wait in the Clips tab until you press Render. **Between matches** renders new fights right after Game.log logs a match end (idle priority, GPU encoder); **after Hunt closes** and **as soon as a fight ends** are the other choices. A fight counts as finished after 60 s without a new clip. `--render-while-playing` forces immediate renders.

The renderer aligns each OBS replay to its NVIDIA clip by audio cross-correlation **on OBS track 1 itself** (the tracks are not sample-aligned with each other, so they must not be summed). It then uses that track as the game audio: the game sound with hunter screams, and no voices. If the replay is missing or can't be trusted (low correlation, too short, or a silent track 1, meaning the game wasn't hooked), the Short keeps NVIDIA's own mix, which has the game with Discord and the mic. The Render panel's Audio choice (and `--audio`) picks between **Auto** (the OBS game track, else the original mix), **Music only** (no game sound, no voices) and **Original mix, with voices** (`keep`). Music only with an empty music folder skips the fight. Verified with Hunt running: track 1 correlates 0.31–0.69, wrong lags under 0.05.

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

## Manual mode (full-match recording)

Without NVIDIA Highlights (AMD/Intel GPU, or Highlights off) there's nothing to trigger clips, so the watcher records whole matches with OBS instead: it starts recording when Game.log logs a match start and stops at the match end. Settings > Capture > Record matches: **auto** (only when Highlights isn't available, the default), **on** (always, e.g. to add marks NVIDIA missed), or **off**.

- Recordings go to `raw\matches\<match id>.rec.mkv` (tracks 1 game, 2 Discord, 3 mic) with a `.rec.json` beside them. Marks are saved in `<id>.marks.json`.
- In the **Matches** tab, mark kills and deaths on the timeline. Marks become fights for the renderer (`--recording <id>` renders one recording). A mark within 3 s of an NVIDIA event of the same kind counts as the same event.
- **Disk rules** (Settings > Capture): once every marked fight has a Short, the full file is replaced by parts of ±30 s around each fight ("keep fights"; stream copy, so no quality loss). Recordings with no marks are deleted after *keep days*. Beyond *max GB* the oldest go first, but never one from the last 24 h or one with marks that have no Short yet.
- **Quality and encoder**: high (CQP 23, ~11.7 GB/h), balanced (13 Mbps, ~5.9 GB/h, default) or small (8 Mbps, ~3.6 GB/h). The OBS encoder follows the GPU: NVENC on NVIDIA, AMF on AMD, QuickSync on Intel, x264 otherwise. `capture/obs.sync_encoder()` writes this into the HuntCompanion profile right before OBS starts (OBS only reads its profile at start). The renderer picks its own encoder the same way (h264_nvenc, h264_amf, h264_qsv, then libx264), each checked with a test frame. AMD and Intel paths are untested on real hardware.

## Item list and loadouts

`tools\hunt_items.py` builds `data\items.json` (weapons and variants, tools, consumables, traits, ammo, with prices) from the [Hunt: Showdown wiki](https://huntshowdown.wiki.gg) API. Wiki text is CC BY-SA 4.0; the source and licence are stored in the file. API responses are cached in `data\_wiki_cache`, so re-runs are cheap; `--refresh` fetches again. Each run diffs the prices against the previous file and stores the result as `price_changes` (changed, new and removed items). When nothing changed, the last change set is kept, so the app keeps showing what changed in the last patch.

## Map layer

- **Images**: `tools\map_images.py` (run by setup; the Map tab has the same button) downloads the four blank maps (2048 px PNG, about 25 MB) from the [wiki](https://huntshowdown.wiki.gg/wiki/Maps) into `data\maps\<level id>.png`, with a `.source.json` beside each. The wiki's file pages say the maps are Crytek's art, so they stay on your PC. Re-runs only download a map the wiki has re-uploaded. Your own image works too: put it in `data\maps` named after the level id (`cemetery` Stillwater Bayou, `civilwar` Lawson Delta, `creek` DeSalle, `colorado` Mammon's Gulch), square and covering the whole map.
- **Your marks**: `data\map_points.json`, written atomically. Positions are fractions of the map from its top-left corner, so they fit any copy of the image. A mark has a category, an optional name, and, for marks placed from a match, that match's id. Nothing about other players is stored.
- **Shared marks**: `hunt_companion\data\map_points.json` comes with the app under CC0. They are placed by hand from the in-game map, never copied from fan sites. To add some, mark them in the app and use "Copy my marks as shared points" (it leaves out fights, matches and dates), then paste them into that file.
- Game.log only says which map a match was on, so marks always come from you.

## Music

`tools\music_pack.py` downloads the starter pack: public-domain 1920s recordings (Library of Congress National Jukebox), CC0 and CC BY tracks. Each track gets a `.licence.json` beside it, and `music\LICENSES.md` lists them all. Audio is never kept in the source folder. `--list` shows the manifest, `--remove` deletes only files the script made, and `--dest` picks another folder. Your own tracks work too; tracks without a licence file show as "unknown licence".

Per fight, the renderer measures each track's tempo (spectral-flux onsets, autocorrelation with a prior around 120 BPM against half/double-tempo errors) and its first beat, cached in `work\_music.json`. It picks faster, louder tracks for more kills and starts the music on a real beat.

## Shorts from the command line

1. Put the clips in `%USERPROFILE%\Videos\Hunt Clips\raw`. They must keep NVIDIA's names, e.g. `Hunt  Showdown 2026.12.08 - 21.22.53.36.Has matado a un cazador.DVR.mp4`. The event text can be in any language: kills and deaths come from Game.log.
2. Put copyright-safe music (the starter pack, or e.g. the YouTube Audio Library) in `...\Videos\Hunt Clips\music`.
3. Run:

```powershell
.\venv\Scripts\python.exe -m hunt_companion render             # render every new kill
.\venv\Scripts\python.exe -m hunt_companion render --dry-run   # show the plan only
.\venv\Scripts\python.exe -m hunt_companion render --only 36   # one group, chosen by clip number
.\venv\Scripts\python.exe -m hunt_companion render --force     # re-render (e.g. after adding music)
.\venv\Scripts\python.exe -m hunt_companion render --force --layout stack   # other vertical layout
```

Layouts: `follow` (default): a 1080×1080 crop (hunters 1.78× bigger than in `fit`) that stays near the centre and pans towards strong motion when a fighter runs wide. `square`: the same crop, fixed at the centre. `4x3`: 1.33×. `stack`: the full view on top with a zoomed view below. `fit`: the whole frame, small.

Dark, still footage is only cut as the death screen when Game.log shows the death UI open at that moment, so dark scoped aiming is kept, and the second around a kill is never cut. Without Game.log (old clips), the video check alone decides.

By default a brass "KILL" / "DOUBLE KILL" banner fades in near the kill (Settings > Overlay; `--overlay off` disables it). Encoder-black frames at the very end are trimmed automatically, and music is picked per fight by tempo and loudness (more kills -> faster track) and starts on a beat when the music folder has tracks.

The finished Shorts go to `...\Videos\Hunt Clips\shorts`. Working files go to `work\` in the app folder (`%LOCALAPPDATA%\HuntCompanion`). They are rebuilt on the next render, so Settings > Storage can clear them.

Run `--help` for all options: `--all`, `--music-vol`, `--audio`, `--keep-voices`, `--since`, `--layout`, `--overlay`, `--base`.

