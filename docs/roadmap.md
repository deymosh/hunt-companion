# Roadmap

The work, in order. Each item names what it needs and the rule it must keep.

## Next

1. **Post-match summary (hotkey).** On the summary screen, a hotkey takes one screenshot, and
   the built-in Windows OCR (`Windows.Media.Ocr`, nothing to install) reads XP, Hunt Dollars,
   kills and assists into the current match. Player names on the screen are never stored.
   This is one screenshot on demand, never continuous capture of the game.
2. **Map layer of our own.** Map images plus points the player marks (spawns, clues,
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
