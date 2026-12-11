"""A global hotkey (RegisterHotKey via ctypes, no extra packages).

RegisterHotKey binds the key to the thread that registers it, and WM_HOTKEY arrives in that thread's
message queue, so one thread owns the message loop and set() hands it requests. A registered key
is taken from every other program, Hunt included, so the watcher registers it only while it is
useful (see watcher.Watcher.sync_hotkey).
"""
from __future__ import annotations

import ctypes
import logging
import re
import threading
from ctypes import wintypes as W
from typing import Callable

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
MODS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}
MOD_ORDER = ("Ctrl", "Alt", "Shift", "Win")
NAMED = {"insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
         "pause": 0x13, "scrolllock": 0x91}
WM_HOTKEY, WM_APP_SET, WM_QUIT = 0x0312, 0x8001, 0x0012
HOTKEY_ID = 1
log = logging.getLogger("watcher")


def parse(spec: str) -> tuple[int, int, str]:
    """'ctrl+alt+f8' -> (modifiers, virtual key, canonical 'Ctrl+Alt+F8'). Raises ValueError.
    Allowed keys: F1-F24, A-Z, 0-9, NumPad0-9, Insert/Delete/Home/End/PageUp/PageDown/Pause/ScrollLock.
    A letter or digit needs a modifier, or typing it anywhere (chat, other programs) would be lost."""
    parts = [p.strip() for p in str(spec).split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    *mods, key = parts
    m = 0
    for p in mods:
        bit = MODS.get(p.lower())
        if bit is None or m & bit:
            raise ValueError(f"bad modifier {p!r}")
        m |= bit
    k = key.lower()
    if (f := re.fullmatch(r"f([1-9]|1\d|2[0-4])", k)):
        vk, name = 0x6F + int(f[1]), f"F{f[1]}"
    elif (f := re.fullmatch(r"(?:numpad|num)([0-9])", k)):
        vk, name = 0x60 + int(f[1]), f"NumPad{f[1]}"
    elif re.fullmatch(r"[a-z0-9]", k):
        if not m & (MOD_CONTROL | MOD_ALT | MOD_WIN):
            raise ValueError("a letter or digit needs Ctrl, Alt or Win")
        vk, name = ord(k.upper()), k.upper()
    elif k in NAMED:
        vk, name = NAMED[k], next(n for n in ("Insert", "Delete", "Home", "End", "PageUp", "PageDown",
                                             "Pause", "ScrollLock") if n.lower() == k)
    else:
        raise ValueError(f"unsupported key {key!r}")
    canon = "+".join([n for n in MOD_ORDER if m & MODS[n.lower()]] + [name])
    return m, vk, canon


def normalize(spec: str) -> str:
    return parse(spec)[2]


class Hotkey:
    """Owns one global hotkey. on_press runs on the hotkey thread: keep it short."""

    def __init__(self, on_press: Callable[[], None]):
        self.on_press = on_press
        self.current: str | None = None
        self._want: str | None = None
        self._done = threading.Event()
        self._ok = False
        self._tid = 0
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(ready,), daemon=True, name="hotkey")
        self._thread.start()
        ready.wait(5)

    def set(self, spec: str | None) -> bool:
        """Register spec (None = unregister). False when another program already owns the key."""
        if spec == self.current:
            return True
        self._want, self._done = spec, threading.Event()
        ctypes.windll.user32.PostThreadMessageW(self._tid, WM_APP_SET, 0, 0)
        self._done.wait(5)
        return self._ok

    def close(self) -> None:
        ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)

    def _apply(self) -> None:
        u32 = ctypes.windll.user32
        if self.current:
            u32.UnregisterHotKey(None, HOTKEY_ID)
            self.current = None
        self._ok = True
        if self._want:
            try:
                mods, vk, canon = parse(self._want)
            except ValueError as e:
                log.warning("hotkey %r: %s", self._want, e)
                self._ok = False
            else:
                self._ok = bool(u32.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk))
                if self._ok:
                    self.current = self._want
        self._done.set()

    def _loop(self, ready: threading.Event) -> None:
        u32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg = W.MSG()
        u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # creates this thread's message queue
        ready.set()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_APP_SET:
                self._apply()
            elif msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                try:
                    self.on_press()
                except Exception:
                    log.exception("hotkey handler")
        if self.current:
            u32.UnregisterHotKey(None, HOTKEY_ID)
