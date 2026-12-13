# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Shared map points.** Fill `hunt_companion/data/map_points.json` (CC0) map by map, placed
   by hand from the in-game map ("Copy my marks as shared points" in the Map tab). Fan-site
   data (hunt.kamille.ovh, huntshowdownravenhq.com) goes in only with its owner's written
   permission and credit; until then those sites are linked to, never copied.
2. **Versions and releases.** A `__version__`, a `CHANGELOG.md` and `vX.Y.Z` tags with a GitHub
   Release (0.x until install and update are smooth; each release needs the user's go-ahead).
   The app checks the latest release and offers an update script (download, `setup.ps1`,
   restart). An installer (Inno Setup with an embedded Python) comes after that.

## Later

- Summary on more screens: ultrawide, 16:10, 720p and an English client, and the shape reader
  on a native 900p or 720p screen. The app is built for 1080p and a Spanish client; this waits
  until someone provides samples or the screen changes. Blood Bonds read right on the first
  summary that had them.
- Cut segments on the beat (the music already starts on one).
- Test the AMD and Intel encoder paths on real hardware.
- YouTube upload through the YouTube Data API, only once the user approves it.

## Decided against

- Fight detection from audio (gunshot bursts): far shots and AI gunfire make it unreliable.
  NVIDIA's own kill events stay the trigger.
- Anything that reads game memory.
- Positions from Game.log: on 106 logs it names only the map of each match (level id), with
  no compound names and no coordinates.
- Voice removal (Demucs) and its fine-tuning, for fights without an OBS game track: it also
  removes hunter screams, takes about 35 s per clip and ties the install to PyTorch. With
  OBS capture on, OBS covered 2 of 3 rendered fights; the rest keep the original mix, or
  get music only on request.
- Scraping fan-site map data: none of the sites has a data licence (`docs/internals.md`).
