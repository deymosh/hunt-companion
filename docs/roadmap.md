# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Clips without NVIDIA Highlights, on by default.** The replay buffer already saves deaths by itself and
   kills on a key (Settings > Capture > Save clips with OBS), but it is off. Measure Hunt's frame times
   in a real match with OBS and without it first: nothing may cost the player frames. The same
   measurement decides whether *auto* goes on recording whole matches.
2. **Fewer warnings for the installer.** It isn't signed, so Windows warns about an unknown publisher.
   SignPath Foundation signs open-source projects for free, with the foundation as the publisher. Its terms (a
   draft, read January 2027) ask for an OSI licence, builds from CI, two-factor login, a code signing policy
   page, manual approval of each release and a "verifiable reputation" without a number. They name no
   identity check, but the application form hasn't been looked at. winget would make installing one
   command: what it asks of a publisher is still to be read. The first release with an installer comes before both.
3. **Exact MMR with nothing to open.** Ask the author of bayouledger.com for a small lookup by Steam
   ID, for players who opt in on both sides. Off by default and credited. Reading the stars from
   the Team Details screen is the fallback: it needs the player to open that screen, and it shows
   stars, not points.
4. **Kills on AMD and Intel.** Hunt reports kills and downs through NVIDIA's Highlights SDK over a local
   pipe (`NvMessageBusBroadcast`) that nobody serves on those PCs. github.com/Mlovo/OpenHighlights-DevSDK
   (MIT) serves it. Open points: it needs NVIDIA's signed `MessageBus.dll`, which we have no right to
   ship, and a registry value set with admin rights. Never on a PC with an NVIDIA card: there
   NVIDIA's own service holds the pipe, and taking it means stopping that service.
5. **Shared map points.** Fill `hunt_companion/data/map_points.json` (CC0) map by map, placed
   by hand from the in-game map ("Copy my marks as shared points" in the Map tab). Fan-site
   data (hunt.kamille.ovh, huntshowdownravenhq.com) goes in only with its owner's written
   permission and credit. Two projects publish positions under an open licence: gypsyredfox/
   Hunt-Showdown-Tower-Tracker (MIT) and fuscher/raven (Apache 2.0, parts CC BY-SA). Check where
   their points come from before using any.
6. **Your route on the map.** Each time the player opens the map in a match, their own marker shows where
   they are: a few of those make the match's route. Only with a measured cost and only the
   player's own position.
7. **Career, weapons and deaths.** Lifetime kills per weapon from the career pages when the player opens
   them, and from the death screen the weapon, the distance and whether the AI did it. The
   killer's name is never kept.
8. **Deaths from Game.log in Stats.** Since December 2026 the log tells a death from any other opening of the
   death screen (`gamelog.DeathWatch`), so deaths don't need a clip. Kills still do, or the summary.

Every screen reader has to work on an English client first and a Spanish one too.

## Later

- Summary on more screens: ultrawide, 16:10, 720p and an English client, and the shape reader
  on a native 900p or 720p screen. The layout is measured on 1920x1080 screenshots of a Spanish
  client, and each of the others needs samples of its own.
- Test the AMD and Intel encoder paths on real hardware.

## Decided against

- Fight detection from audio (gunshot bursts): far shots and AI gunfire make it unreliable.
  NVIDIA's own kill events stay the trigger.
- Anything that reads game memory.
- Asking Crytek's servers for stats, as bayouledger.com does through its own accounts. The app would
  have to do it with the player's account, and learning how means deciphering the game's
  traffic, which Crytek's terms forbid ("decipher any transmissions to or from the servers") and the EULA treats
  as a breach (reverse engineering). Nobody has published how it is done (searched January 2027), and no
  ban for it is known, nor any permission. If Crytek or that author explains it, this can be looked at again.
- Positions from Game.log: on 106 logs it names only the map of each match (level id), with
  no compound names and no coordinates.
- Voice removal (Demucs) and its fine-tuning, for fights without an OBS game track: it also
  removes hunter screams, takes about 35 s per clip and ties the install to PyTorch. With
  OBS capture on, OBS covered 2 of 3 rendered fights; the rest keep the original mix.
- Vertical Shorts, music and layouts: a companion keeps and shows fights, it isn't a video editor. One
  small copy for a chat is what sharing needs.
- Scraping fan-site map data: none of the sites has a data licence (`docs/internals.md`).
