"""The Short's audio: which source it uses and extracting it."""
from __future__ import annotations

from pathlib import Path

from hunt_companion.ffmpeg import FFMPEG, run
from hunt_companion.shorts.cuts import select_expr


def audio_source(mode: str, clean: bool, has_music: bool) -> str | None:
    """Which audio the Short gets: 'obs' (OBS game track 1, no voices), 'mix' (the original audio,
    voices included: the fallback without a usable OBS track), 'music' (the music alone) or None
    when music only was asked for and there is no music (skip the fight)."""
    if mode == "keep":
        return "mix"
    if mode == "music":
        return "music" if has_music else None
    return "obs" if clean else "mix"


def extract_audio(merged: Path, segs, out: Path, track: int = 0) -> None:
    run([FFMPEG, "-v", "error", "-y", "-i", str(merged), "-map", f"0:a:{track}", "-af",
         f"aselect='{select_expr(segs)}',asetpts=N/SR/TB", "-ac", "2", "-ar", "44100", str(out)])
