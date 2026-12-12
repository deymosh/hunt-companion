"""Status overlay: small see-through windows of our own, always on top, that never take a click.

The watcher starts it (`python -m hunt_companion overlay`) while Hunt runs and one of its switches
in Settings is on, and writes one JSON message per line to its stdin:
    {"text": "Clip saved", "kind": "info|ok|kill|death|warn|key", "sub": "optional second line"}
        a note: shows for SHOW seconds, then fades out
    {"counter": {"kills": 2, "deaths": 1, "session_kills": 7, "session_deaths": 4}} | {"counter": null}
        the kill counter: stays until it is replaced or hidden (null)
The overlay exits when stdin closes.

It is a separate process with normal top-level windows. It never hooks into the game's
rendering or reads the game in any way, and it only shows what the companion already knows.
The windows ask Windows to leave them out of screen captures (WDA_EXCLUDEFROMCAPTURE), so
desktop recorders don't record them; OBS's game capture reads the game's own frames.
It shows in every Hunt window mode but Fullscreen (r_WindowType 3), which is exclusive and covers
every other window.
"""
from __future__ import annotations

import ctypes
import json
import queue
import sys
import threading
import time
import tkinter as tk

SHOW = 4.0      # s a note stays fully visible
FADE = 0.6      # s fade-out
MAX_LINES = 3
ALPHA = 0.92
COUNTER_ALPHA = 0.9
MARGIN = 24     # px from the right edge of Hunt's screen
# Hunt's HUD leaves the top-right corner free (compass top centre, bounty and clues top left), and
# that corner is where NVIDIA's performance overlay sits (FPS, latency: about 60 px high at 1080p),
# so the overlay starts below it.
TOP = 96        # px (1080p) from the top of the screen
WIDTH = 340
COUNTER_W, COUNTER_H = 230, 74
MAX_TALLY = 10  # more than this many marks: the number instead
# the app's colours (ui/css/01-base.css): panel, bone, muted; brass, moss, oxblood, death, warn
BG, BONE, DIM = "#191512", "#e8dcc4", "#9c8f78"
OXBLOOD, DEATH, SHADOW = "#a52a2a", "#8a96a1", "#0a0807"
KEY = "#010203"  # see-through colour of the counter window; edges blend into it like a dark outline
ACCENT = {"info": "#b08d57", "ok": "#7e9466", "kill": "#8b1e1e", "death": "#73808c", "warn": "#c19a4b",
          "key": "#b08d57"}
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = (
    0x80000, 0x20, 0x80, 0x08000000, 0x8)
WDA_EXCLUDEFROMCAPTURE = 0x11
HWND_TOPMOST, SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = -1, 0x1, 0x2, 0x10
# Hunt sets its window always-on-top whenever it gets the focus (and clears it when it loses it), so
# after an alt-tab it is above the overlay. Moving the overlay back on top in the z-order isn't
# enough in borderless: the window was in front again but not drawn over the game. Drawing it again
# and showing it again was what made it visible (tested in game, see docs/internals.md). So the
# overlay redraws and raises its windows this often.
REFRESH_EVERY = 1.0  # s


def _screen_of_hunt() -> tuple[int, int, int, int]:
    """(x, y, w, h) of the monitor Hunt is on (the primary one if Hunt isn't found)."""
    u32 = ctypes.windll.user32
    hwnd = u32.FindWindowW("CryENGINE", None)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", ctypes.c_long * 4),
                    ("rcWork", ctypes.c_long * 4), ("dwFlags", ctypes.c_ulong)]

    u32.MonitorFromWindow.restype = ctypes.c_void_p
    u32.MonitorFromPoint.restype = ctypes.c_void_p
    mon = (u32.MonitorFromWindow(ctypes.c_void_p(hwnd), 1) if hwnd
           else u32.MonitorFromPoint(ctypes.c_int64(0), 1))
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if mon and u32.GetMonitorInfoW(ctypes.c_void_p(mon), ctypes.byref(mi)):
        l, t, r, b = mi.rcMonitor
        return l, t, r - l, b - t
    return 0, 0, u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)


def _style(win: tk.Misc) -> None:
    """Click-through, no focus, no taskbar button, left out of screen captures."""
    u32 = ctypes.windll.user32
    hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
    u32.GetWindowLongW.restype = ctypes.c_long
    ex = u32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    u32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
                       | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
    if "--capturable" not in sys.argv:  # --capturable: for screenshots of the overlay itself
        u32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)


def _raise(win: tk.Misc) -> None:
    """Back to the top of the always-on-top windows, without taking the focus."""
    u32 = ctypes.windll.user32
    hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
    u32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def _toplevel(parent: tk.Tk | None, bg: str) -> tk.Tk | tk.Toplevel:
    win = tk.Tk() if parent is None else tk.Toplevel(parent)
    win.withdraw()
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg=bg)
    return win


class Counter:
    """This match's kills as oxblood tally marks and deaths in grey, the session below. No box:
    the window's background is see-through, so only the marks and words cover the game."""

    def __init__(self, root: tk.Tk):
        self.win = _toplevel(root, KEY)
        self.win.attributes("-transparentcolor", KEY)
        self.win.attributes("-alpha", COUNTER_ALPHA)
        self.cv = tk.Canvas(self.win, width=COUNTER_W, height=COUNTER_H, bg=KEY, highlightthickness=0)
        self.cv.pack()
        self.shown = False
        self.styled = False
        self.last: dict | None = None

    def _text(self, x, y, text, color, size, anchor="e"):
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):  # a dark rim keeps it legible on snow or sky
            self.cv.create_text(x + dx, y + dy, text=text, fill=SHADOW, font=("Bahnschrift", size), anchor=anchor)
        self.cv.create_text(x, y, text=text, fill=color, font=("Bahnschrift", size), anchor=anchor)

    def _line(self, x0, y0, x1, y1, color):
        self.cv.create_line(x0, y0, x1, y1, fill=SHADOW, width=5, capstyle="round")
        self.cv.create_line(x0, y0, x1, y1, fill=color, width=3, capstyle="round")

    STEP, GAP = 7, 12

    def _tally_width(self, n: int) -> int:
        if n == 0 or n > MAX_TALLY:
            return 12 if n == 0 else 10 * len(str(n))
        groups, rest = divmod(n, 5)
        return groups * (4 * self.STEP + self.GAP) + (rest - 1) * self.STEP + 3 if rest else \
            groups * (4 * self.STEP + self.GAP) - self.GAP

    def _tally(self, x, y, n, color) -> None:
        """n marks from x, in fives (four strokes and a slash), on a row centred at y."""
        if n == 0:
            self._text(x, y, "0", DIM, 13, "w")
            return
        if n > MAX_TALLY:
            self._text(x, y, str(n), color, 15, "w")
            return
        h, step, gap = 18, self.STEP, self.GAP
        for g in range(0, n, 5):
            k = min(5, n - g)
            for i in range(min(k, 4)):
                self._line(x + i * step, y - h / 2, x + i * step, y + h / 2, color)
            if k == 5:
                self._line(x - 3, y + h / 2 - 2, x + 3 * step + 3, y - h / 2 + 2, color)
            x += 4 * step + gap

    def set(self, c: dict | None) -> None:
        self.last = c
        if not c:
            self.win.withdraw()
            self.shown = False
            return
        self.cv.delete("all")
        right = COUNTER_W - 6  # everything is right-aligned to the screen edge
        for y, label, n, color in ((18, "Kills", int(c.get("kills", 0)), OXBLOOD),
                                   (42, "Deaths", int(c.get("deaths", 0)), DEATH)):
            x0 = right - self._tally_width(n)
            self._tally(x0, y, n, color)
            self._text(x0 - 12, y, label, BONE, 11)
        sk, sd = c.get("session_kills"), c.get("session_deaths")
        if sk is not None and sd is not None:
            self._text(right, 64, f"Session  {sk} kills  {sd} deaths", DIM, 9)
        x, y, w, h = _screen_of_hunt()
        self.win.geometry(f"{COUNTER_W}x{COUNTER_H}+{x + w - COUNTER_W - MARGIN}+{y + round(TOP * h / 1080)}")
        self.win.deiconify()
        if not self.styled:
            _style(self.win)
            self.styled = True
        self.shown = True


class Overlay:
    def __init__(self, messages: "queue.Queue[dict | None]"):
        self.q = messages
        self.items: list[tuple[float, dict]] = []  # (shown at, note)
        self.root = _toplevel(None, BG)
        self.root.attributes("-alpha", 0.0)
        self.frame = tk.Frame(self.root, bg=BG)
        self.frame.pack(fill="both", expand=True)
        self.counter = Counter(self.root)
        self._styled = False
        self._raised = 0.0
        self.root.after(100, self.tick)

    def render(self) -> None:
        for w in self.frame.winfo_children():
            w.destroy()
        for _, m in self.items[-MAX_LINES:]:
            row = tk.Frame(self.frame, bg=BG)
            row.pack(fill="x", pady=(0, 2))
            tk.Frame(row, bg=ACCENT.get(m.get("kind", "info"), ACCENT["info"]), width=4).pack(side="left", fill="y")
            box = tk.Frame(row, bg=BG)
            box.pack(side="left", fill="x", expand=True, padx=(10, 12), pady=6)
            tk.Label(box, text=str(m.get("text", ""))[:60], bg=BG, fg=BONE, anchor="w",
                     font=("Bahnschrift", 13)).pack(fill="x")
            if m.get("sub"):
                tk.Label(box, text=str(m["sub"])[:80], bg=BG, fg=DIM, anchor="w",
                         font=("Bahnschrift", 10)).pack(fill="x")
        self.root.update_idletasks()
        x, y, w, sh = _screen_of_hunt()
        h = self.frame.winfo_reqheight()
        top = y + round(TOP * sh / 1080) + (COUNTER_H + 8 if self.counter.shown else 0)  # under the counter
        self.root.geometry(f"{WIDTH}x{h}+{x + w - WIDTH - MARGIN}+{top}")

    def tick(self) -> None:
        changed = False
        while True:
            try:
                m = self.q.get_nowait()
            except queue.Empty:
                break
            if m is None:  # stdin closed: the watcher is gone
                self.root.destroy()
                return
            if "counter" in m:
                self.counter.set(m["counter"])
                changed = bool(self.items)
                continue
            self.items.append((time.monotonic(), m))
            self.items = self.items[-MAX_LINES:]
            changed = True
        now = time.monotonic()
        alive = [(t, m) for t, m in self.items if now - t < SHOW + FADE]
        if len(alive) != len(self.items):
            self.items, changed = alive, True
        if changed:
            if self.items:
                self.render()
                self.root.deiconify()
                if not self._styled:
                    _style(self.root)
                    self._styled = True
            else:
                self.root.withdraw()
        if now - self._raised >= REFRESH_EVERY:
            self._raised = now
            if self.counter.shown:
                self.counter.set(self.counter.last)
                _raise(self.counter.win)
            if self.items:
                if not changed:
                    self.render()
                    self.root.deiconify()
                _raise(self.root)
        if self.items:
            newest = max(t for t, _ in self.items)
            age = now - newest
            a = ALPHA if age < SHOW else ALPHA * max(0.0, 1 - (age - SHOW) / FADE)
            self.root.attributes("-alpha", a)
        self.root.after(50, self.tick)


def _read_stdin(q: "queue.Queue[dict | None]") -> None:
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict):
            q.put(m)
    q.put(None)


def main() -> None:
    if sys.stdin is None:  # pythonw without a pipe: nothing would ever arrive
        return
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    q: "queue.Queue[dict | None]" = queue.Queue()
    if "--demo" in sys.argv:
        for m in ({"counter": {"kills": 7, "deaths": 1, "session_kills": 12, "session_deaths": 5}},
                  {"text": "Match started", "sub": "Mammon's Gulch", "kind": "info"},
                  {"text": "Clip saved", "sub": "kill", "kind": "kill"},
                  {"text": "Summary saved", "sub": "4,235 XP  $150  2 kills", "kind": "ok"}):
            q.put(m)
    else:
        threading.Thread(target=_read_stdin, args=(q,), daemon=True).start()
    ov = Overlay(q)
    if "--demo" in sys.argv:
        ov.root.after(int((SHOW + FADE + 0.5) * 1000), ov.root.destroy)
    ov.root.mainloop()


if __name__ == "__main__":
    main()
