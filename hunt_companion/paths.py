"""Where Hunt Companion's own files live (a checkout, or the packaged app), and how to start one of its commands.

User data never lives here: it goes to Videos\\Hunt Clips and %LOCALAPPDATA%\\HuntCompanion (see appdirs).
"""
from __future__ import annotations

import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent
ROOT = PKG.parent                       # assets/, tools/, scripts/, and venv/ (checkout) or python/ (packaged)
UI = PKG / "ui"
ICON = ROOT / "assets" / "icon.ico"
TOOLS = ROOT / "tools"
SCRIPTS = ROOT / "scripts"
PYTHONW = ROOT / "venv" / "Scripts" / "pythonw.exe"
LAUNCHER = ROOT / "venv" / "Scripts" / "Hunt Companion.exe"  # launcher/, built by scripts/build_launcher.ps1
PACKAGED = ROOT / "Hunt Companion.exe"  # the same exe in the packaged app (installer/build.ps1)
UNINSTALLER = ROOT / "unins000.exe"     # written by the installer, so a portable copy has none


def program() -> Path:
    """What starts our windowless processes: our own exe, so Windows shows them as Hunt Companion, or
    pythonw.exe when it hasn't been built. All take the same arguments."""
    return next((p for p in (PACKAGED, LAUNCHER) if p.exists()), PYTHONW)


def kind() -> str:
    """How this copy got here, which decides how it updates: installed | portable | source."""
    if not PACKAGED.exists():
        return "source"
    return "installed" if UNINSTALLER.exists() else "portable"


def command(name: str, *args: str, python: str | Path | None = None) -> list[str]:
    """argv for `python -m hunt_companion <name> ...`. Run it with cwd=ROOT so the package is found."""
    return [str(python or sys.executable), "-m", "hunt_companion", name, *args]
