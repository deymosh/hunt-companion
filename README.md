# Hunt Companion

**The match history Hunt: Showdown doesn't keep.**

A desktop companion for Hunt: Showdown 1896 that runs entirely on your PC. It
records every match you play, keeps your kills, deaths and maps long after the
game deletes its logs, tracks what your loadouts cost, and keeps each fight with
the game, Discord and your mic on separate tracks. When a fight deserves it, one
click turns it into a vertical Short, without your friends' voices when OBS recorded it.

Download the source zip of the [latest release](https://github.com/deymosh/hunt-companion/releases/latest),
extract it where it can stay (for example `C:\Users\you\HuntCompanion`), and run setup in
PowerShell from that folder:

```powershell
.\scripts\setup.ps1
```

Then open **Hunt Companion** from the desktop or press **Ctrl+Alt+H**. Setup
installs what's missing (Python, ffmpeg, OBS) with winget and is safe to run again.
When a new release is out, the app shows it in the top bar, and **Settings > App >
Update** installs it. [CHANGELOG.md](CHANGELOG.md) lists what each release changed.

## What it answers

| Tab | What it answers |
|-----|-----------------|
| **Clips** | What happened in that fight? Every kill and death NVIDIA Highlights caught, grouped by match, with the game, Discord and mic on their own tracks. |
| **Matches** | Where were the fights in that match? Whole-match recordings you mark kills on, for PCs without NVIDIA Highlights. |
| **Stats** | How am I doing? K/D and extraction rate per night and per map, what a match earns (Hunt Dollars, XP, Blood Bonds and the rest, per match and per hour, extracting against dying), session length, and a match history (extracted or died, kills and every value from the summary screen) that survives Hunt deleting its logs. |
| **Map** | Where do things happen? Each map with your own marks (spawns and exits, Rotjaw and Hellborn, towers, workbenches, armories, every kind of supply, compound names, fights and notes), opened from any match, plus shared marks that come with the app. |
| **Loadouts** | What did that night cost? Loadouts as requisition slips with prices from the wiki, which one you took each night, and what changed price in the last patch. |
| **Music** | Which tracks can I use? Copyright-safe music with each track's licence and the credit line it needs. |
| **Settings** | Capture, recordings, Shorts and storage, with the disk space each folder uses. |

**Shorts.** Press Render on a fight and it becomes a 1080×1920 Short:
- the fight's clips are merged and the death screen is cut;
- the crop follows the action;
- the audio is the game from OBS's own track, without voices;
- music starts on the beat and a kill banner fades in.

Rendering waits for you by default. The watcher can also render between matches or after Hunt closes.

Coming next: shared map marks, versioned releases and an update check ([roadmap](docs/roadmap.md)).

## How it works

Hunt has no API, so the companion builds its picture from four sources:

- **Game.log**, the text log Hunt writes itself. It gives match start and end, the map,
  region, squad size and death screens. It never logs kills.
- **NVIDIA Highlights**, which saves a clip when you down a hunter or die. Those
  clips are the kill and death record.
- **OBS**, running a replay buffer with the game, Discord and mic on separate tracks.
  When NVIDIA saves a clip, the companion saves the same moment from OBS.
- **The summary screen** after each match: one screenshot, read in memory with the OCR
  built into Windows, gives XP, Hunt Dollars and kills.

A small background watcher starts OBS with Hunt, collects the clips and keeps the
archive. The app shows it all and lives in the tray.

## What you can count on

- **The game is never touched.** There's no memory reading and no injection, and
  nothing comes near Easy Anti-Cheat. It only reads files Hunt and NVIDIA write to disk,
  and one screenshot of the summary screen per match. The optional status overlay is a
  window of its own, not drawn into the game.
- **Your PC is the whole system.** There's no account and nothing is uploaded. The only
  downloads are the item list and the blank map images from the wiki, and the starter music.
- **Friends' voices stay out of your Shorts** when OBS recorded the fight: its game track
  is used on its own. Without it, the Short keeps NVIDIA's mix with the voices, or you pick
  Music only.
- **No other player's name is stored**, from logs or anywhere else.
- **Your files stay yours.** Your clips, recordings, Shorts and music live in
  `%USERPROFILE%\Videos\Hunt Clips`; the app's own files (settings, match archive, caches)
  in `%LOCALAPPDATA%\HuntCompanion`. Deletes go to the Recycle Bin, and setup leaves
  your own OBS profiles alone.

## Requirements

| | |
|---|---|
| OS | Windows 10 or 11 |
| Game | Hunt: Showdown 1896 on Steam |
| GPU | NVIDIA with Highlights on for automatic clips. On AMD or Intel graphics, whole matches are recorded and you mark the fights (these encoders are untested on real hardware). |
| Disk | About 2 GB for the tools. Clips take about 50 MB each, and whole-match recordings 3.6–11.7 GB per hour depending on quality. |

Setup options: `-NoObs` (NVIDIA clips only: Shorts keep the original mix), `-NoStartup` (don't start the watcher at sign-in), `-NoMusic`, `-NoItems`, `-NoMaps`.

## Documentation

- [Guide](docs/guide.md): every tab, the watcher, OBS settings by hand, manual mode, the
  command line, the item list and music.
- [Internals](docs/internals.md): how it works, and the measurements behind each threshold.
- [Roadmap](docs/roadmap.md): what's planned, and what was decided against.

## Development

One package, `hunt_companion/`, and every command is
`python -m hunt_companion <app|watcher|render|matches|obs-setup>`:
- `shorts/` is the render pipeline;
- `capture/` holds the watcher and OBS;
- `app/` is the desktop app, and `ui/` its pages (plain JS, no build step).

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe -m ruff check --select F hunt_companion tools tests
```

The tests need no game or ffmpeg. CI runs them on Windows for every push and pull request.

## Legal

Hunt Companion is a fan-made tool, **not affiliated with or endorsed by Crytek**.
HUNT: Showdown 1896 and its images and audio are copyright of the Crytek group in
the EU, U.S. and/or other territories. This repository contains no game assets,
clips, music or scraped data: those are made or downloaded on your PC, each with its
source and licence. The item data comes from huntshowdown.wiki.gg (CC BY-SA 4.0). The
map images are Crytek's art: setup downloads them from the wiki onto your PC, and they are
never part of this repository. The shared map marks are our own work under CC0.

Hunt Companion is MIT licensed ([LICENSE](LICENSE)). Dependencies keep their own
licences: pywebview (BSD) and numpy (BSD). FFmpeg and OBS
(GPL) are installed separately with winget and are not bundled.
