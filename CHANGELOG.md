# Changelog

Every release of Hunt Companion, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/): 0.x while install and update are still
being smoothed out. The app compares its version with the latest GitHub release, and
the release notes are the section below with the same version.

## [Unreleased]

### Added

- **Stats**: how long you wait for a match, per hour of the day on a pocket watch, and how much of
  your evenings it takes. Worked out for every match in your logs, old ones included.
- **Stats**: a wall of records (most kills, longest run of extractions, quickest way out with a
  bounty, busiest night and more).
- **Stats**: Bounty Hunt and Bounty Clash apart, and your all-time hours from Steam.
- **Copy clip**: one button (or Ctrl+C) puts a fight on the clipboard as a video under 10 MB, ready to
  paste in Discord, without voices when OBS recorded the fight.
- **An installer and a portable zip**, next to running it from the source. The installer needs no admin rights,
  gets ffmpeg and OBS for you, and updates from the app. The portable copy is a folder you unzip and run.
- **Clips without NVIDIA Highlights**: with **Save clips with OBS** on (Settings > Capture), every death is
  saved by itself and F8 keeps the last 45 seconds for your kills. Off by default until what it costs in
  frames is measured.

### Changed

- Hunt Companion is its own program: Task Manager and Startup apps show its name and icon instead
  of Python.
- **Start with Windows** is one switch in Settings: a tray icon and the watcher, with no window (and
  no browser engine in memory) until you open it. It replaces the watcher-only entry, which had
  no icon. If you had switched that off in Windows, it stays off.
- About 7 times less CPU while you play: no more `tasklist` every few seconds, a page that rests
  while the app is hidden in the tray, and a watcher that gives way to the game.

- A bigger player in Clips, with the sound mixer beside it.
- A marked recording is cut down to its fights two days after your last mark, and is never deleted to
  make room.

### Removed

- **Shorts and Music**: the vertical videos, their layouts and banner, rendering by the watcher, and the
  music pack. Shorts you already made stay in `Videos\Hunt Clips\shorts`, and the music in `music`; the
  app no longer uses either, so you can delete them. Settings > Storage clears their work files.

### Fixed

- One of a clip's tracks could show as unavailable the first time you opened Tracks.
- A page could load without one of its scripts while the app was busy reading logs.
- The shooting range no longer counts as a match, or as a death.
- Nights when no clips were saved no longer count as 0 kills and 0 deaths, and Stats says when
  clip capture stopped.
- Stats and Clips no longer show an error while a new version reads your logs for the first time.
- A browser or window closing mid-request no longer prints an error.

## [0.1.0] - 2026-12-14

The first release.

### Added

- **Clips**: every fight NVIDIA Highlights caught, grouped by match, with the game,
  Discord and mic on their own OBS tracks, search and filters, favourites, and deletes that
  go to the Recycle Bin.
- **Shorts**: one click turns a fight into a 1080×1920 Short. The clips are merged, the
  death screen is cut (confirmed by Game.log), the crop follows the action, the music
  starts on a beat and a kill banner fades in. Five layouts: follow, square, 4:3, stack and fit.
- **Audio without voices**: the Short uses OBS's game-only track. A fight without one
  keeps NVIDIA's original mix, and music only is an explicit choice.
- **Matches**: whole-match recordings with kills and deaths marked by hand, for PCs
  without NVIDIA Highlights.
- **Stats**: K/D and extraction rate per night and per map, earnings from the summary
  screen (Hunt Dollars, XP, Blood Bonds and more) per match and per hour, sessions, and a
  match history that survives Hunt deleting its logs. Each number names its source.
- **Summary reader**: one screenshot of the post-match summary, read with the OCR built
  into Windows (automatic, or on F8).
- **Map**: the four maps with your own marks (spawns, towers, workbenches, supply,
  compounds, fights, notes) and shared marks that ship with the app.
- **Loadouts**: requisition slips with prices from the wiki, the loadout of each night,
  and what changed price in the last patch.
- **Music**: a copyright-safe starter pack with each track's licence and credit line.
- **Overlay**: an optional kill counter and status notes over Hunt (borderless window
  mode), never taking a click.
- **Watcher**: starts OBS with Hunt, saves an OBS replay with every NVIDIA clip, keeps the
  archive and renders when you choose (manual by default).
- **Setup**: `scripts\setup.ps1` installs Python, ffmpeg and OBS, configures an OBS profile
  of its own and creates the shortcuts. It is safe to run again.
- **Versions**: `python -m hunt_companion --version`, this changelog, and a daily check
  for a newer release with an Update button.

### Fixed

Found in testing before the release.

- The overlay counted a trade (your death and a kill within a second) as two deaths. One
  death screen now counts one death, and in the clip list a trade takes kill or death from
  the clip's name when the name is in Spanish or English.
- Going back to a summary screen that was already read started another read, which could
  replace good values with a half-drawn page. It is read again only on the hotkey.
- An update that failed after stopping the app (no network, Hunt running with OBS's
  replay buffer on) left the app and the watcher off. The release is now downloaded before
  anything stops, a failure restarts both, and an update while OBS is open leaves OBS alone.
- A Short of a fight with only your death kept about 2 s of the death screen, with the
  killer's name. The death screen is cut there too.
- One unreadable clip or OBS replay stopped every render. It is skipped (the replay falls
  back to the original mix), and the other fights still render.
- One error in the watcher's loop (a replay OBS still held, a malformed OBS setting)
  stopped capture until a restart. It is logged and the watcher keeps going.
- With no summary hotkey set, a watcher started during a match didn't count that match's
  kills and deaths.
- A second recording of the same match (OBS restarted) hid the first one, which then stayed
  on disk forever; trimmed recordings were also miscounted against the space limit.
- A copy of a log archived while Hunt still wrote it could turn a finished match back into
  an open one (no result, left out of the extraction rate). The fuller record is kept.
- A log that idled 18 hours or more dated the next matches a day early.
