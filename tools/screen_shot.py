"""Capture the real screen (or one window's rectangle) to PNG with GDI - for checking the native
window chrome (title bar colour, icons, taskbar, tray) that a headless browser can't show.

  venv\\Scripts\\python.exe tools\\screen_shot.py OUT.png [--window "Hunt Companion"] [--taskbar]
No extra packages: BitBlt from the screen DC + a minimal PNG writer.
"""
import argparse
import ctypes
import struct
import time
import zlib
from ctypes import wintypes as W

u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
u32.SetProcessDPIAware()


def find_window(title: str) -> int:
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        n = u32.GetWindowTextLengthW(h)
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, buf, n + 1)
        if buf.value == title and u32.IsWindowVisible(h):
            found.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if found else 0


def grab(x: int, y: int, w: int, h: int) -> bytes:
    sdc = u32.GetDC(None)
    mdc = g32.CreateCompatibleDC(sdc)
    bmp = g32.CreateCompatibleBitmap(sdc, w, h)
    g32.SelectObject(mdc, bmp)
    g32.BitBlt(mdc, 0, 0, w, h, sdc, x, y, 0x00CC0020)  # SRCCOPY

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                    ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                    ("a", W.LONG), ("b", W.LONG), ("c", W.DWORD), ("d", W.DWORD)]
    bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bih), 0)
    g32.DeleteObject(bmp), g32.DeleteDC(mdc), u32.ReleaseDC(None, sdc)
    return buf.raw


def write_png(path: str, w: int, h: int, bgra: bytes) -> None:
    rows = b"".join(b"\0" + bytes(bgra[i:i + w * 4][j + k] for j in range(0, w * 4, 4) for k in (2, 1, 0))
                    for i in range(0, w * h * 4, w * 4))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--window")
ap.add_argument("--taskbar", action="store_true", help="capture the bottom 64 px of the primary screen")
a = ap.parse_args()
sw, sh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
if a.window:
    hwnd = find_window(a.window)
    if not hwnd:
        raise SystemExit(f"no visible window titled {a.window!r}")
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    r = W.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    x, y, w, h = max(0, r.left), max(0, r.top), min(sw, r.right) - max(0, r.left), min(sh, r.bottom) - max(0, r.top)
elif a.taskbar:
    x, y, w, h = 0, sh - 64, sw, 64
else:
    x, y, w, h = 0, 0, sw, sh
write_png(a.out, w, h, grab(x, y, w, h))
print("saved", a.out, f"{w}x{h}")
