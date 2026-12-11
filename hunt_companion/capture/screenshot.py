"""One screenshot of Hunt, kept in memory (never written to disk).

1. OBS (GetSourceScreenshot of the HuntCompanion scene's game capture): OBS hooks the game's own
   frames, so this works in exclusive fullscreen too, and our overlay is never in it.
2. GDI: the screen area under Hunt's window. Works in borderless windowed mode, when OBS isn't
   running; exclusive fullscreen gives a black image, which is rejected.
"""
from __future__ import annotations

import base64
import ctypes
import struct
from ctypes import wintypes as W

OBS_SOURCE = "Hunt Game Capture"
HUNT_CLASS, HUNT_TITLE = "CryENGINE", "Hunt: Showdown 1896"


def from_obs(cl) -> bytes | None:
    """BMP bytes of the game capture source, or None (OBS down, source missing, no frame yet). BMP,
    not PNG: OBS returns it in 0.13 s instead of 0.97 s, and the summary reader needs the pixels."""
    if cl is None:
        return None
    try:
        r = cl.send("GetSourceScreenshot", {"sourceName": OBS_SOURCE, "imageFormat": "bmp"}, raw=True)
    except Exception:
        return None
    data = (r or {}).get("imageData", "")
    if "," not in data:
        return None
    bmp = base64.b64decode(data.split(",", 1)[1])
    if bmp[:2] != b"BM" or len(bmp) < 10_000:  # an empty source gives a tiny blank image
        return None
    return None if blank(bmp[54:]) else bmp


def _bmp(width: int, height: int, bgra: bytes) -> bytes:
    """A 32-bit top-down BMP file in memory (Windows' OCR decoder reads it directly)."""
    info = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, len(bgra), 2835, 2835, 0, 0)
    head = struct.pack("<2sIHHI", b"BM", 14 + len(info) + len(bgra), 0, 0, 14 + len(info))
    return head + info + bgra


def blank(bgra: bytes, step: int = 4099) -> bool:
    """True if a sample of the pixels is (nearly) all black: exclusive fullscreen through GDI."""
    sample = bgra[::step]
    return not sample or max(sample) < 16


def hunt_rect() -> tuple[int, int, int, int] | None:
    """Screen rectangle of Hunt's client area, or None if the window isn't there or is minimised."""
    u32 = ctypes.windll.user32
    hwnd = u32.FindWindowW(HUNT_CLASS, None) or u32.FindWindowW(None, HUNT_TITLE)
    if not hwnd or u32.IsIconic(hwnd):
        return None
    rc = W.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = W.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    w, h = rc.right - rc.left, rc.bottom - rc.top
    return (pt.x, pt.y, w, h) if w > 0 and h > 0 else None


def from_screen(rect: tuple[int, int, int, int] | None = None) -> bytes | None:
    """BMP bytes of a screen area (default: Hunt's window), or None if there's nothing to read."""
    rect = rect or hunt_rect()
    if not rect:
        return None
    x, y, w, h = rect
    u32, g32 = ctypes.windll.user32, ctypes.windll.gdi32
    g32.CreateCompatibleDC.restype = W.HDC
    g32.CreateDIBSection.restype = W.HBITMAP
    g32.SelectObject.restype = W.HGDIOBJ
    u32.GetDC.restype = W.HDC
    screen = u32.GetDC(None)
    mem = g32.CreateCompatibleDC(W.HDC(screen))
    bits = ctypes.c_void_p()

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                    ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                    ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                    ("biClrImportant", W.DWORD)]

    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bmp = g32.CreateDIBSection(W.HDC(mem), ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
    try:
        old = g32.SelectObject(W.HDC(mem), W.HGDIOBJ(bmp))
        # SRCCOPY without CAPTUREBLT leaves layered windows (our own overlay) out of the copy
        ok = g32.BitBlt(W.HDC(mem), 0, 0, w, h, W.HDC(screen), x, y, 0x00CC0020)
        g32.SelectObject(W.HDC(mem), W.HGDIOBJ(old))
        data = ctypes.string_at(bits, w * h * 4) if ok else b""
    finally:
        g32.DeleteObject(W.HGDIOBJ(bmp))
        g32.DeleteDC(W.HDC(mem))
        u32.ReleaseDC(None, W.HDC(screen))
    if not data or blank(data):
        return None
    return _bmp(w, h, data)


def grab(cl=None) -> tuple[bytes, str] | None:
    """(image bytes, 'obs' | 'screen') or None."""
    bmp = from_obs(cl)
    if bmp:
        return bmp, "obs"
    bmp = from_screen()
    return (bmp, "screen") if bmp else None
