"""Windows shell helpers: processes, mutexes, Explorer reveal, Recycle Bin, window chrome, AUMID and the Startup shortcut."""
from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import queue
import subprocess
import threading
from ctypes import wintypes as W
from pathlib import Path

from hunt_companion.paths import ICON, PYTHONW, ROOT

log = logging.getLogger("app")


AUMID = "HuntCompanion.App"  # taskbar grouping + toast identity

NO_WINDOW = subprocess.CREATE_NO_WINDOW

def processes() -> set[str]:
    r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    return {line.split('","')[0].strip('"').lower() for line in r.stdout.splitlines() if line}

def mutex_exists(name: str) -> bool:
    h = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, name)  # SYNCHRONIZE
    if h:
        ctypes.windll.kernel32.CloseHandle(h)
    return bool(h)

# ---- Windows shell helpers ----------------------------------------------------------------------
_shell_q: "queue.Queue[Path]" = queue.Queue()

def _shell_worker():
    """One long-lived STA thread for shell calls. SHOpenFolderAndSelectItems finishes asynchronously
    in the caller's COM apartment: called from a short-lived HTTP thread that then uninitialises COM,
    Explorer silently never opened."""
    sh, ole = ctypes.windll.shell32, ctypes.windll.ole32
    sh.ILCreateFromPathW.restype, sh.ILCreateFromPathW.argtypes = ctypes.c_void_p, [W.LPCWSTR]
    sh.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, W.UINT, ctypes.c_void_p, W.DWORD]
    sh.ILFree.argtypes = [ctypes.c_void_p]
    ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED, never uninitialised
    while True:
        path = _shell_q.get()
        try:
            pidl = sh.ILCreateFromPathW(str(path))
            if not pidl:
                raise OSError(f"ILCreateFromPathW failed for {path}")
            try:
                hr = sh.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
            finally:
                sh.ILFree(pidl)
            if hr != 0:
                raise OSError(f"SHOpenFolderAndSelectItems hr={hr & 0xFFFFFFFF:#x}")
        except OSError:
            log.exception("reveal via shell failed, using explorer /select")
            subprocess.Popen(f'explorer.exe /select,"{path}"')  # str command line: passed through unquoted

def reveal(path: Path) -> None:
    """Open Explorer with `path` selected. `subprocess.Popen(["explorer", f"/select,{path}"])` broke on
    paths with spaces: Python quotes the WHOLE argument ("/select,C:\\a b\\c"), Explorer can't parse
    that and opens Documents. SHOpenFolderAndSelectItems takes the path as a PIDL - no quoting at all."""
    global _shell_thread
    if _shell_thread is None:
        _shell_thread = threading.Thread(target=_shell_worker, daemon=True, name="shell")
        _shell_thread.start()
    _shell_q.put(path)

_shell_thread: threading.Thread | None = None

class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", W.HWND), ("wFunc", W.UINT), ("pFrom", W.LPCWSTR), ("pTo", W.LPCWSTR),
                ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", W.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", W.LPCWSTR)]

def recycle(paths: list[Path]) -> None:
    """Move files/folders to the Recycle Bin (undoable), silently."""
    paths = [p for p in paths if p.exists()]
    if not paths:
        return
    op = SHFILEOPSTRUCTW(None, 3, "\0".join(str(p) for p in paths) + "\0\0", None,
                         0x0040 | 0x0010 | 0x0004 | 0x0400)  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if r != 0 or op.fAnyOperationsAborted:
        raise OSError(f"could not move to the Recycle Bin (code {r:#x})")

def dir_size(p: Path) -> int:
    total = 0
    try:
        with os.scandir(p) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        total += dir_size(Path(e.path))
                    else:
                        total += e.stat(follow_symlinks=False).st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total

def centered_rect(work: tuple[int, int, int, int], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """(x, y, w, h) of a window of `size` centred in the work area (left, top, right, bottom),
    shrunk to fit when the work area is smaller."""
    left, top, right, bottom = work
    w, h = min(size[0], right - left), min(size[1], bottom - top)
    return left + (right - left - w) // 2, top + (bottom - top - h) // 2, w, h


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


def center_window(hwnd: int) -> None:
    """Centre the window in the work area of the monitor under the mouse (where the user launched it
    from). pywebview's WinForms window asks for CenterScreen, but it opens at Windows' default cascade
    position (seen at 78,78 on a 1920x1080 screen), so the app places it itself before the first show."""
    u = ctypes.windll.user32
    u.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
    u.MonitorFromPoint.argtypes = [W.POINT, W.DWORD]
    u.MonitorFromPoint.restype = W.HMONITOR
    u.GetMonitorInfoW.argtypes = [W.HMONITOR, ctypes.POINTER(_MonitorInfo)]
    u.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
    r, pt = W.RECT(), W.POINT()
    if not u.GetWindowRect(hwnd, ctypes.byref(r)) or not u.GetCursorPos(ctypes.byref(pt)):
        return
    mi = _MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    if not u.GetMonitorInfoW(u.MonitorFromPoint(pt, 1), ctypes.byref(mi)):  # 1 = MONITOR_DEFAULTTOPRIMARY
        return
    wa = mi.rcWork
    x, y, w, h = centered_rect((wa.left, wa.top, wa.right, wa.bottom), (r.right - r.left, r.bottom - r.top))
    u.SetWindowPos(hwnd, None, x, y, w, h, 0x0014)  # SWP_NOZORDER | SWP_NOACTIVATE


def set_window_chrome(hwnd: int) -> None:
    """Dark caption matching the top bar (Windows 11; older builds just ignore the attributes)."""
    dwm = ctypes.windll.dwmapi
    dwm.DwmSetWindowAttribute.argtypes = [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD]

    def attr(a: int, v: int):
        val = W.DWORD(v)
        dwm.DwmSetWindowAttribute(hwnd, a, ctypes.byref(val), 4)

    def bgr(hex_rgb: str) -> int:
        r, g, b = (int(hex_rgb[i:i + 2], 16) for i in (1, 3, 5))
        return r | (g << 8) | (b << 16)  # COLORREF is 0x00BBGGRR

    attr(20, 1)                  # DWMWA_USE_IMMERSIVE_DARK_MODE (caption buttons drawn for dark)
    attr(35, bgr("#14110e"))     # DWMWA_CAPTION_COLOR = --topbar (overrides the Windows accent colour)
    attr(36, bgr("#e8dcc4"))     # DWMWA_TEXT_COLOR = --bone
    attr(34, bgr("#14110e"))     # DWMWA_BORDER_COLOR

def register_aumid() -> None:
    """Taskbar grouping/icon and the toast header ("Hunt Companion" + icon instead of "Python")."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        log.exception("SetCurrentProcessExplicitAppUserModelID")
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{AUMID}") as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Hunt Companion")
            winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, str(ROOT / "assets" / "icon.png"))
    except OSError:
        log.exception("AUMID registry")

def startup_shortcut(enable: bool) -> None:
    """Startup-folder shortcut that starts the app hidden in the tray at logon."""
    lnk = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Hunt Companion.lnk"
    if not enable:
        lnk.unlink(missing_ok=True)
        return
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:HC_LNK);"
          "$s.TargetPath=$env:HC_EXE;$s.Arguments=$env:HC_ARGS;$s.WorkingDirectory=$env:HC_ROOT;"
          "$s.IconLocation=$env:HC_ICON;$s.Description='Hunt Companion (tray)';$s.Save()")
    env = dict(os.environ, HC_LNK=str(lnk), HC_EXE=str(PYTHONW),
               HC_ARGS="-m hunt_companion app --tray", HC_ROOT=str(ROOT), HC_ICON=str(ICON))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, check=True,
                   capture_output=True, creationflags=NO_WINDOW)
