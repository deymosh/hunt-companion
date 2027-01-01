"""Which programs run, and how politely ours do. Win32 calls only: this runs every few seconds while
Hunt is played. Listing them takes 5 ms; starting tasklist for it took 108 ms (docs/internals.md)."""
from __future__ import annotations

import ctypes
import subprocess
from ctypes import wintypes as W

TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE = ctypes.c_void_p(-1).value


class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD),
                ("szExeFile", W.WCHAR * 260)]


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("Version", W.ULONG), ("ControlMask", W.ULONG), ("StateMask", W.ULONG)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
_k32.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
_k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Entry)]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]
_k32.GetCurrentProcess.restype = ctypes.c_void_p
_k32.SetPriorityClass.argtypes = [ctypes.c_void_p, W.DWORD]
_k32.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, W.DWORD]


def names() -> set[str]:
    """The exe names of every running process, in lower case ("huntgame.exe")."""
    snap = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        e = _Entry()
        e.dwSize = ctypes.sizeof(_Entry)
        out = set()
        more = _k32.Process32FirstW(snap, ctypes.byref(e))
        while more:
            out.add(e.szExeFile.lower())
            more = _k32.Process32NextW(snap, ctypes.byref(e))
        return out
    finally:
        _k32.CloseHandle(snap)


def running(exe: str) -> bool:
    return exe.lower() in names()


def stay_out_of_the_way() -> None:
    """Run this process below normal priority and in Windows' efficiency mode (EcoQoS), so a busy CPU
    goes to the game first and, on a hybrid CPU, our work goes to the efficiency cores. Children
    start with the same priority unless they ask for another. Best effort: Windows 10 before 1709
    has no efficiency mode."""
    me = _k32.GetCurrentProcess()
    _k32.SetPriorityClass(me, subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    state = _PowerThrottling(1, 1, 1)  # version 1, PROCESS_POWER_THROTTLING_EXECUTION_SPEED on
    _k32.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state))  # 4 = ProcessPowerThrottling
