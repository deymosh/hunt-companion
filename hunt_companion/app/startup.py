"""Starting with Windows: one "Hunt Companion" entry in the Startup folder that opens the app in the
tray, which starts the watcher.

Windows keeps its own on/off switch per entry (Settings > Apps > Startup, Task Manager). It wins over
the shortcut, so it is read back as the real state and only Settings in the app turns it on again."""
from __future__ import annotations

import os
import subprocess
import winreg
from pathlib import Path

from hunt_companion import config
from hunt_companion.paths import ICON, ROOT, program

NAME = "Hunt Companion.lnk"
WATCHER_ONLY = "Hunt Companion watcher.lnk"  # from 0.1.0: the watcher alone, with no tray icon
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


def folder() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def is_off(value: bytes | None) -> bool:
    """A StartupApproved value: an odd first byte is switched off (1 and 3 seen), an even one or no
    value is on."""
    return bool(value) and value[0] % 2 == 1


def switched_off(name: str) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as k:
            return is_off(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return False


def _forget_switch(name: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except OSError:
        pass  # never switched


def enabled() -> bool:
    """Does Hunt Companion start with Windows?"""
    return any((folder() / n).exists() and not switched_off(n) for n in (NAME, WATCHER_ONLY))


def _write_shortcut() -> None:
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:HC_LNK);"
          "$s.TargetPath=$env:HC_EXE;$s.Arguments=$env:HC_ARGS;$s.WorkingDirectory=$env:HC_ROOT;"
          "$s.IconLocation=$env:HC_ICON;$s.Description='Hunt Companion (tray)';$s.Save()")
    env = dict(os.environ, HC_LNK=str(folder() / NAME), HC_EXE=str(program()),
               HC_ARGS="-m hunt_companion app --tray", HC_ROOT=str(ROOT), HC_ICON=str(ICON))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, check=True,
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def set_enabled(on: bool) -> None:
    """The switch in Settings: the shortcut, and Windows' own switch back on with it."""
    if on:
        _write_shortcut()
        _forget_switch(NAME)
    else:
        (folder() / NAME).unlink(missing_ok=True)
    (folder() / WATCHER_ONLY).unlink(missing_ok=True)


def setup(base: Path | None = None) -> bool:
    """For setup.ps1, safe to re-run: keep the player's choice, and replace the watcher-only entry of
    0.1.0. Returns whether Hunt Companion starts with Windows."""
    cfg = config.load(base)
    if (folder() / WATCHER_ONLY).exists():
        cfg["app"]["start_at_logon"] = enabled()
        config.save(cfg, base)
    if not cfg["app"]["start_at_logon"]:
        set_enabled(False)
        return False
    _write_shortcut()  # rewritten each time: the program may have moved. Windows' switch stays as it is.
    (folder() / WATCHER_ONLY).unlink(missing_ok=True)
    return enabled()
