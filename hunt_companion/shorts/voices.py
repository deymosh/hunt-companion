"""Voice removal with Demucs when no clean OBS game track exists."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from hunt_companion.ffmpeg import FFMPEG, NOWIN, run
from hunt_companion.shorts.cuts import select_expr


def extract_audio(merged: Path, segs, out: Path, track: int = 0) -> None:
    run([FFMPEG, "-v", "error", "-y", "-i", str(merged), "-map", f"0:a:{track}", "-af",
         f"aselect='{select_expr(segs)}',asetpts=N/SR/TB", "-ac", "2", "-ar", "44100", str(out)])

def separator_model(name: str, base: Path) -> tuple[str, list[str]]:
    """Demucs model name + extra args. 'huntvoice' = the fine-tuned voice/game model installed by
    tools/sep_eval.py --install into <base>/models (falls back to htdemucs_ft if it isn't there)."""
    repo = base / "models"
    if name == "huntvoice":
        if (repo / "huntvoice.yaml").exists():
            return "huntvoice", ["--repo", str(repo)]
        print("! separator 'huntvoice' is not installed (tools/sep_eval.py --install) - using htdemucs_ft")
    return "htdemucs_ft", []

def separate_voices(wavs: list[Path], out_dir: Path, model: tuple[str, list[str]] = ("htdemucs_ft", [])) -> None:
    env = dict(os.environ, PATH=str(Path(FFMPEG).parent) + os.pathsep + os.environ.get("PATH", ""))
    print(f"  demucs ({model[0]}) on {len(wavs)} file(s) ...")
    subprocess.run([sys.executable, "-m", "demucs", "-n", model[0], *model[1], "--two-stems", "vocals",
                    "-o", str(out_dir), *map(str, wavs)], check=True, env=env, creationflags=NOWIN)
