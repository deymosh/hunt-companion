"""Where Hunt Companion's own files live (the checkout), and how to start one of its commands.

User data never lives here: it goes to Videos\\Hunt Clips and %LOCALAPPDATA%\\HuntCompanion (see appdirs).
"""
from __future__ import annotations

import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent                       # the checkout: assets/, tools/, scripts/, venv/
UI = PKG / "ui"
ICON = ROOT / "assets" / "icon.ico"
TOOLS = ROOT / "tools"
SCRIPTS = ROOT / "scripts"
PYTHONW = ROOT / "venv" / "Scripts" / "pythonw.exe"


def command(name: str, *args: str, python: str | Path | None = None) -> list[str]:
    """argv for `python -m hunt_companion <name> ...`. Run it with cwd=ROOT so the package is found."""
    return [str(python or sys.executable), "-m", "hunt_companion", name, *args]
