"""ffmpeg/ffprobe lookup and child-process helpers shared by the renderer and the capture side."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


WINGET = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"

def find_tool(name: str, packages: Path = WINGET) -> str:
    """Full path of an ffmpeg tool, or the bare name when it isn't installed (checked by require_tools,
    so importing this module works without ffmpeg). winget's folder is looked up too: programs that were
    already running when it installed ffmpeg don't have it in their PATH."""
    if p := shutil.which(name):
        return p
    found = packages.glob(f"Gyan.FFmpeg_*/ffmpeg-*/bin/{name}.exe")
    return str(max(found, key=lambda p: p.stat().st_mtime, default=name))

def require_tools() -> None:
    for tool in (FFMPEG, FFPROBE):
        if not Path(tool).exists() and not shutil.which(tool):
            sys.exit(f"{Path(tool).stem} not found; install with: winget install Gyan.FFmpeg")

FFMPEG, FFPROBE = find_tool("ffmpeg"), find_tool("ffprobe")

# The watcher runs us from pythonw.exe (no console), so every console child (ffmpeg, ffprobe)
# would otherwise allocate its own console window. During a render that is a storm of
# flashing cmd windows. CREATE_NO_WINDOW keeps every child silent.
NOWIN = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NOWIN, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd[:6])} ...\n{r.stderr[-2000:]}")
    return r

def probe_duration(p: Path) -> float:
    r = run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(p)])
    return float(json.loads(r.stdout)["format"]["duration"])
