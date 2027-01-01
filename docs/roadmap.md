# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Shared map points.** Fill `hunt_companion/data/map_points.json` (CC0) map by map, placed
   by hand from the in-game map ("Copy my marks as shared points" in the Map tab). Fan-site
   data (hunt.kamille.ovh, huntshowdownravenhq.com) goes in only with its owner's written
   permission and credit; until then those sites are linked to, never copied.
2. **The first release and an installer.** Versions, the changelog, the release workflow
   and the in-app update are in place (`docs/internals.md`). Cut v0.1.0 once the user
   agrees, try the update path against v0.1.1, then build an installer (Inno Setup, per user, no
   admin rights) around `Hunt Companion.exe` with an embedded Python, built by the release
   workflow. Updates then run the new installer silently. Apply for free open-source code signing
   (SignPath) so Windows doesn't warn about an unknown publisher, and publish to winget.

3. **Your MMR over time.** The Team Details page after a match shows your stars, and Game.log
   says when it opens (`teamdetails/StateMachine`). Keep only your own row, never another
   player's, and count the stars by shape, as Judgment Marks are read.
4. **Career and weapon kills.** The career pages (`career`, `weaponstats`) hold lifetime K/D,
   headshots and kills per weapon: read them when the player opens them.
5. **What killed you.** The death screen shows the weapon and the distance, and whether it was a
   hunter or the AI. The killer's name is never kept. Nothing may be read during a fight if it
   costs frames: measure first.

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
- Asking Crytek's servers for stats, as bayouledger.com does through its own accounts. The app would
  have to do it with the player's account, and learning how means deciphering the game's
  traffic, which Crytek's terms forbid ("decipher any transmissions to or from the servers") and the EULA treats
  as a breach (reverse engineering). No ban for it is known, and no permission either. What
  it would add for one player (MMR, career totals) is on the player's own screen.
- Positions from Game.log: on 106 logs it names only the map of each match (level id), with
  no compound names and no coordinates.
- Voice removal (Demucs) and its fine-tuning, for fights without an OBS game track: it also
  removes hunter screams, takes about 35 s per clip and ties the install to PyTorch. With
  OBS capture on, OBS covered 2 of 3 rendered fights; the rest keep the original mix, or
  get music only on request.
- Scraping fan-site map data: none of the sites has a data licence (`docs/internals.md`).
