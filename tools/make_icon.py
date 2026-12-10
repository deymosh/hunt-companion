"""Rebuild assets/icon.ico with hand-tuned small sizes (16/20/24/32 px).

A serif "H" downscaled to these sizes reads as "II" in the title bar, tray and toast header, so
these frames are drawn pixel-snapped: brass frame, bone H with thick stems, oxblood crosshair
ticks from 24 px up. Frames of 48 px and larger are kept from the existing file.

  venv\\Scripts\\python.exe tools\\make_icon.py
"""
import struct
import zlib
from pathlib import Path

ICO = Path(__file__).resolve().parent.parent / "assets" / "icon.ico"
BG, BRASS, BONE, OX = (15, 13, 11), (176, 141, 87), (232, 220, 196), (165, 42, 42)


def frame(n: int) -> list[list[tuple]]:
    px = [[BG for _ in range(n)] for _ in range(n)]

    def rect(x0, y0, x1, y1, c):  # inclusive-exclusive
        for y in range(max(0, y0), min(n, y1)):
            for x in range(max(0, x0), min(n, x1)):
                px[y][x] = c
    b = 1 if n < 32 else 2
    rect(0, 0, n, b, BRASS), rect(0, n - b, n, n, BRASS), rect(0, 0, b, n, BRASS), rect(n - b, 0, n, n, BRASS)
    stem = 2 if n < 24 else 3 if n < 32 else 4
    top, bot = round(n * 0.22), n - round(n * 0.22)
    lx = round(n * 0.28)
    rx = n - lx - stem
    rect(lx, top, lx + stem, bot, BONE)
    rect(rx, top, rx + stem, bot, BONE)
    bar = 2 if n < 32 else 3
    my = n // 2 - bar // 2
    rect(lx, my, rx + stem, my + bar, BONE)
    if n >= 20:  # serifs
        rect(lx - 1, top, lx + stem + 1, top + 1, BONE), rect(rx - 1, top, rx + stem + 1, top + 1, BONE)
        rect(lx - 1, bot - 1, lx + stem + 1, bot, BONE), rect(rx - 1, bot - 1, rx + stem + 1, bot, BONE)
    if n >= 24:  # crosshair ticks
        t = max(1, n // 16)
        c = n // 2 - t // 2
        tick = round(n * 0.12)
        rect(c, b + 1, c + t, b + 1 + tick, OX), rect(c, n - b - 1 - tick, c + t, n - b - 1, OX)
        rect(b + 1, c, b + 1 + max(1, tick - 1), c + t, OX)
        rect(n - b - 1 - max(1, tick - 1), c, n - b - 1, c + t, OX)
    return px


def png(px) -> bytes:
    n = len(px)
    raw = b"".join(b"\0" + b"".join(bytes((*c, 255)) for c in row) for row in px)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def read_ico(p: Path) -> list[tuple[int, bytes, bytes]]:
    """(size, 16-byte dir entry minus offset fields, image data) per frame."""
    d = p.read_bytes()
    _, _, count = struct.unpack_from("<HHH", d, 0)
    out = []
    for i in range(count):
        w, h, cc, r, planes, bpp, size, off = struct.unpack_from("<BBBBHHII", d, 6 + 16 * i)
        out.append((w or 256, struct.pack("<BBBBHH", w, h, cc, r, planes, bpp), d[off:off + size]))
    return out


def main():
    keep = [f for f in read_ico(ICO) if f[0] > 64]
    small = [(n, struct.pack("<BBBBHH", n, n, 0, 0, 1, 32), png(frame(n))) for n in (16, 20, 24, 32, 40, 48, 64)]
    frames = sorted(small + keep, key=lambda f: f[0])
    head = struct.pack("<HHH", 0, 1, len(frames))
    off = 6 + 16 * len(frames)
    entries, blobs = b"", b""
    for _, e, data in frames:
        entries += e + struct.pack("<II", len(data), off)
        blobs += data
        off += len(data)
    ICO.write_bytes(head + entries + blobs)
    print("icon.ico frames:", [f[0] for f in frames])


if __name__ == "__main__":
    main()
