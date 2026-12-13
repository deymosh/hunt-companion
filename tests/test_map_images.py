"""PNG header, content and up-to-date checks of tools/map_images.py (no network)."""
import json
import struct
import sys
import zlib
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import map_images  # noqa: E402


def make_png(width, height, pad=0):
    """Minimal PNG: signature plus one IHDR chunk (no image data), padded to a size."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    chunk = struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr
    chunk += struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
    return map_images.PNG_SIGNATURE + chunk + b"\0" * pad


def test_png_size_reads_ihdr():
    assert map_images.png_size(make_png(2048, 2048)) == (2048, 2048)
    assert map_images.png_size(make_png(1920, 1080)) == (1920, 1080)


def test_png_size_rejects_non_png():
    assert map_images.png_size(b"<!doctype html>") is None
    assert map_images.png_size(b"") is None
    assert map_images.png_size(map_images.PNG_SIGNATURE) is None
    assert map_images.png_size(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32) is None


def test_verify_checks_size_and_stub():
    info = {"width": 2048, "height": 2048}
    map_images.verify(make_png(2048, 2048, map_images.MIN_BYTES), info)
    with pytest.raises(RuntimeError, match="size mismatch"):
        map_images.verify(make_png(1024, 1024, map_images.MIN_BYTES), info)
    with pytest.raises(RuntimeError, match="bytes"):
        map_images.verify(make_png(2048, 2048), info)
    with pytest.raises(RuntimeError, match="not a PNG"):
        map_images.verify(b"<!doctype html><title>404</title>", info)


def test_is_current_follows_the_recorded_revision(tmp_path):
    png = tmp_path / "cemetery.png"
    png.write_bytes(make_png(64, 64))
    assert not map_images.is_current(png, "ab" * 20)  # no record yet
    png.with_suffix(".source.json").write_text(json.dumps({"sha1": "ab" * 20}), "utf-8")
    assert map_images.is_current(png, "AB" * 20)
    assert not map_images.is_current(png, "cd" * 20)  # the wiki has a new upload


def test_is_current_missing_file(tmp_path):
    assert not map_images.is_current(tmp_path / "missing.png", "0" * 40)
