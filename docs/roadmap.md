# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Overlay: exclusive fullscreen.** It can't show over exclusive fullscreen, so Settings
   should say so: `r_WindowType` in Hunt's `game.cfg` (3 on a borderless setup) is the likely
   signal, still to be mapped. Keep checking Crytek's terms (docs/internals.md, Status overlay).
2. **Summary on more screens.** Test ultrawide, 16:10, 720p and an English client. Check the
   shape reader on a summary with Blood Bonds (none of the measured ones had any) and on a
   native 900p or 720p screen, where it is off for now.
3. **Map layer of our own.** Map images plus points the player marks (spawns, clues,
   tools, supply, where fights happened), stored in `data\`. Community data is used only
   with a clear licence. huntshowdownravenhq.com is the reference for which categories are
   useful; matches can link to its map for that map.

## Later

- Cut segments on the beat (the music already starts on one).
- Train the fine-tuned voice separator for real (`scripts\setup.ps1 -Gpu`, more replays).
- Test the AMD and Intel encoder paths on real hardware.
- YouTube upload through the YouTube Data API, only once the user approves it.

## Decided against

- Fight detection from audio (gunshot bursts): far shots and AI gunfire make it unreliable.
  NVIDIA's own kill events stay the trigger.
- Anything that reads game memory.
