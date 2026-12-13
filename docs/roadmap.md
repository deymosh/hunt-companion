# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Shared map points.** Fill `hunt_companion/data/map_points.json` (CC0) map by map, placed
   by hand from the in-game map ("Copy my marks as shared points" in the Map tab). Fan-site
   data (hunt.kamille.ovh, huntshowdownravenhq.com) goes in only with its owner's written
   permission and credit; until then those sites are linked to, never copied.
2. **App data out of Videos.** Keep what you browse (`raw`, `shorts`, `music`) in
   `Videos\Hunt Clips` and move the app's own files (`config.json`, `data`, `models`, `work`
   caches, map images) to `%LOCALAPPDATA%\HuntCompanion`. Migrate on first start: copy,
   verify, switch, keep the old copy until the user deletes it.
3. **Versions and releases.** A `__version__`, a `CHANGELOG.md` and `vX.Y.Z` tags with a GitHub
   Release (0.x until install and update are smooth; each release needs the user's go-ahead).
   The app checks the latest release and offers an update script (download, `setup.ps1`,
   restart). An installer (Inno Setup with an embedded Python, PyTorch downloaded at install)
   comes after that; a one-file exe doesn't fit PyTorch and Demucs.
4. **What still earns its place.** With OBS giving separate game, Discord and mic tracks,
   check which fights still need Demucs (NVIDIA-only clips, no OBS replay) and whether the
   separator fine-tuning stays a user feature or becomes a developer tool.

## Later

- Summary on more screens: ultrawide, 16:10, 720p and an English client, the shape reader on
  a native 900p or 720p screen, and Blood Bonds by shape. The app is built for 1080p and a
  Spanish client; this waits until someone provides samples or the screen changes, and Blood
  Bonds wait for a summary that has them.
- Cut segments on the beat (the music already starts on one).
- Train the fine-tuned voice separator for real (`scripts\setup.ps1 -Gpu`, more replays),
  if item 4 keeps it.
- Test the AMD and Intel encoder paths on real hardware.
- YouTube upload through the YouTube Data API, only once the user approves it.

## Decided against

- Fight detection from audio (gunshot bursts): far shots and AI gunfire make it unreliable.
  NVIDIA's own kill events stay the trigger.
- Anything that reads game memory.
- Positions from Game.log: on 106 logs it names only the map of each match (level id), with
  no compound names and no coordinates.
- Scraping fan-site map data: none of the sites has a data licence (`docs/internals.md`).
