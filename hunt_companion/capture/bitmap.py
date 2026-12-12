"""Just enough of an image library for the summary reader: small grey crops of a BMP held in memory,
bright-pixel components and their holes. Pure Python, no extra packages; crops are a few thousand
pixels, so this stays fast."""
from __future__ import annotations

import struct
from dataclasses import dataclass


class Bitmap:
    """An uncompressed 24- or 32-bit BMP (OBS's 'bmp' screenshot, screenshot.from_screen)."""

    def __init__(self, data: bytes):
        if data[:2] != b"BM":
            raise ValueError("not a BMP")
        off = struct.unpack_from("<I", data, 10)[0]
        w, h, _, bpp, comp = struct.unpack_from("<iiHHI", data, 18)
        if bpp not in (24, 32) or comp not in (0, 3):
            raise ValueError(f"unsupported BMP ({bpp} bit, compression {comp})")
        self.data, self.off, self.bpp = data, off, bpp // 8
        self.width, self.height = w, abs(h)
        self.top_down = h < 0
        self.stride = (w * self.bpp + 3) & ~3

    def crop(self, x: int, y: int, w: int, h: int) -> bytes:
        """A 32-bit BMP of the rectangle (clipped to the image), for reading one part on its own."""
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + w), min(self.height, y + h)
        out = bytearray()
        for yy in range(y0, y1):
            r = yy if self.top_down else self.height - 1 - yy
            base = self.off + r * self.stride
            px = self.data[base + x0 * self.bpp: base + x1 * self.bpp]
            if self.bpp == 4:
                out += px
            else:
                row = bytearray(len(px) // 3 * 4)
                row[0::4], row[1::4], row[2::4], row[3::4] = px[0::3], px[1::3], px[2::3], b"\xff" * (len(px) // 3)
                out += row
        w, h = x1 - x0, y1 - y0
        info = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, len(out), 2835, 2835, 0, 0)
        return struct.pack("<2sIHHI", b"BM", 14 + 40 + len(out), 0, 0, 54) + info + bytes(out)

    def gray(self, x: int, y: int, w: int, h: int) -> list[list[int]]:
        """Rows of 0-255 luma for the rectangle, clipped to the image."""
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + w), min(self.height, y + h)
        rows = []
        for yy in range(y0, y1):
            r = yy if self.top_down else self.height - 1 - yy
            base = self.off + r * self.stride
            px = self.data[base + x0 * self.bpp: base + x1 * self.bpp]
            b, g, rr = px[0::self.bpp], px[1::self.bpp], px[2::self.bpp]
            rows.append([(29 * bb + 150 * gg + 77 * r_) >> 8 for bb, gg, r_ in zip(b, g, rr)])
        return rows


@dataclass
class Blob:
    """A connected group of bright pixels: its box (x0, y0, x1, y1 exclusive), pixel count, holes."""
    x0: int
    y0: int
    x1: int
    y1: int
    n: int
    pixels: set

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0


def blobs(rows: list[list[int]], thresh: int = 128, min_px: int = 4) -> list[Blob]:
    """Bright 8-connected components, left to right."""
    h = len(rows)
    w = len(rows[0]) if h else 0
    seen = [[False] * w for _ in range(h)]
    out = []
    for y in range(h):
        for x in range(w):
            if seen[y][x] or rows[y][x] < thresh:
                continue
            stack, px = [(x, y)], set()
            seen[y][x] = True
            while stack:
                cx, cy = stack.pop()
                px.add((cx, cy))
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and rows[ny][nx] >= thresh:
                            seen[ny][nx] = True
                            stack.append((nx, ny))
            if len(px) >= min_px:
                xs, ys = [p[0] for p in px], [p[1] for p in px]
                out.append(Blob(min(xs), min(ys), max(xs) + 1, max(ys) + 1, len(px), px))
    return sorted(out, key=lambda b: b.x0)


def holes(b: Blob) -> list[tuple[int, int, int, int]]:
    """Boxes (x0, y0, x1, y1, relative to the blob) of dark areas the blob fully encloses."""
    w, h = b.w + 2, b.h + 2
    ink = {(x - b.x0 + 1, y - b.y0 + 1) for x, y in b.pixels}
    outside, stack = {(0, 0)}, [(0, 0)]
    while stack:  # flood the background from the padded border (4-connected: ink is 8-connected)
        x, y = stack.pop()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in outside and (nx, ny) not in ink:
                outside.add((nx, ny))
                stack.append((nx, ny))
    inner = {(x, y) for x in range(w) for y in range(h)} - outside - ink
    found = []
    while inner:
        seed = inner.pop()
        comp, stack = {seed}, [seed]
        while stack:
            x, y = stack.pop()
            for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if p in inner:
                    inner.discard(p)
                    comp.add(p)
                    stack.append(p)
        xs, ys = [p[0] - 1 for p in comp], [p[1] - 1 for p in comp]
        found.append((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    return found


def is_plus(b: Blob) -> bool:
    """A '+': about as wide as tall, its centre lit, its corners dark."""
    if not (0.6 <= b.w / max(1, b.h) <= 1.6) or b.w < 3:
        return False
    cx, cy = b.x0 + b.w // 2, b.y0 + b.h // 2
    corners = [(b.x0, b.y0), (b.x1 - 1, b.y0), (b.x0, b.y1 - 1), (b.x1 - 1, b.y1 - 1)]
    return (cx, cy) in b.pixels and sum(c in b.pixels for c in corners) <= 1


def digit(b: Blob) -> int | None:
    """The digit a blob of Hunt's number font shows, or None if it doesn't look like one.
    Measured on the rewards row at 1080p (docs/internals.md): every digit is 15-16 px tall, a 1 is
    4 px wide, the others 7-11. The holes tell most apart: two = 8; one = 0 (nearly full height), 9
    (top), 4 (middle) or 6 (bottom). Without a hole: 1 (narrow), 5 (a stroke down the left of the
    upper part), 7 (no ink at the bottom right), 2 (ink in the left half of the lower part), else 3."""
    ratio = b.h / max(1, b.w)
    if not 1.2 <= ratio <= 5.0 or b.h < 7:
        return None
    hs = holes(b)
    if len(hs) == 2:
        return 8
    if len(hs) > 2:
        return None
    if hs:
        _, y0, _, y1 = hs[0]
        if y1 - y0 >= 0.6 * b.h:
            return 0
        if y0 < 0.22 * b.h:
            return 9
        if y0 > 0.45 * b.h:
            return 6
        return 4
    if ratio >= 2.8:
        return 1

    def ink(fx0: float, fx1: float, fy0: float, fy1: float) -> bool:
        return any(fx0 * b.w <= x - b.x0 < fx1 * b.w and fy0 * b.h <= y - b.y0 < fy1 * b.h for x, y in b.pixels)

    if ink(0, 0.35, 0.15, 0.4):
        return 5
    if not ink(0.6, 1, 0.7, 1):
        return 7
    if ink(0, 0.5, 0.6, 0.8):
        return 2
    return 3


def is_zero(b: Blob) -> bool:
    """A '0': taller than wide, one hole that fills most of its height around the middle. A 6, 9 or
    8 has its hole(s) above or below the middle, a 4 a small one."""
    if not (1.2 <= b.h / max(1, b.w) <= 2.6):
        return False
    hs = holes(b)
    if len(hs) != 1:
        return False
    x0, y0, x1, y1 = hs[0]
    mid = (y0 + y1) / 2 / b.h
    return (y1 - y0) >= 0.5 * b.h and 0.35 <= mid <= 0.65
