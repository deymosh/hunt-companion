#!/usr/bin/env python3
"""Download the blank Hunt: Showdown map images from huntshowdown.wiki.gg.

Images are never committed: this script fetches them into
%LOCALAPPDATA%\\HuntCompanion\\data\\maps and writes a .source.json
record (page, URL, wiki revision sha1, size) next to each one. The wiki's file
pages state the maps are Crytek's art, so they stay on this PC.

Usage:
    python tools/map_images.py            # download missing maps (idempotent)
    python tools/map_images.py --list     # print the manifest, download nothing
    python tools/map_images.py --force    # re-download every map
    python tools/map_images.py --dest DIR # use another folder

Exit code 1 if any map failed to download or failed its content check.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the checkout, for hunt_companion
from hunt_companion import appdirs  # noqa: E402

USER_AGENT = "HuntCompanion-map-images/1.0"
API_URL = "https://huntshowdown.wiki.gg/api.php"
MAPS_DIR = appdirs.APP_ROOT / "data" / "maps"
TIMEOUT = 60  # seconds per request
RETRIES = 2  # extra attempts after the first one
MIN_BYTES = 1 << 20  # a real 2048 px map is 5-7 MB
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# level id, display name, wiki file title.
MAPS = [
    ("cemetery", "Stillwater Bayou", "File:Map Stillwater Bayou Blank.png"),
    ("civilwar", "Lawson Delta", "File:Map Lawson Delta Blank.png"),
    ("creek", "DeSalle", "File:Map DeSalle Blank.png"),
    ("colorado", "Mammon's Gulch", "File:Map Mammons Gulch Blank.png"),
]

OWNER = "Crytek and/or its licensors"
TERMS = (
    "Game art owned by Crytek, as the wiki's file page states. "
    "Downloaded to this PC for personal use; never redistributed."
)


def png_size(data: bytes) -> tuple[int, int] | None:
    """Return (width, height) from a PNG's IHDR chunk, or None if not a PNG."""
    if len(data) < 24 or not data.startswith(PNG_SIGNATURE):
        return None
    if data[12:16] != b"IHDR" or struct.unpack(">I", data[8:12])[0] != 13:
        return None
    return struct.unpack(">II", data[16:24])


def is_current(path: Path, sha1: str) -> bool:
    """True when path exists and its .source.json records the wiki revision `sha1`.

    The wiki's CDN serves an optimised copy of each PNG, so the served bytes never hash to the
    API's sha1 (all four maps differ). That sha1 identifies the uploaded revision instead: a new
    upload changes it and triggers a download."""
    if not path.is_file():
        return False
    try:
        rec = json.loads(path.with_suffix(".source.json").read_text("utf-8"))
    except (OSError, ValueError):
        return False
    return str(rec.get("sha1", "")).lower() == sha1.lower()


def fetch_imageinfo() -> dict:
    """Ask the wiki for url/sha1/size/mime of every map in one request."""
    params = {
        "action": "query",
        "prop": "imageinfo",
        "iiprop": "url|sha1|size|mime",
        "titles": "|".join(title for _, _, title in MAPS),
        "format": "json",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params)
    last_error = ""
    for attempt in range(RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if "error" in payload:
                raise RuntimeError(payload["error"].get("info", "API error"))
            return payload
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code} {exc.reason}"
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, RuntimeError) as exc:
            last_error = str(exc)
        if attempt < RETRIES:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(last_error or "no response")


def page_info(payload: dict, title: str) -> dict | None:
    """Find the imageinfo dict for title, honouring MediaWiki title normalization."""
    query = payload.get("query") or {}
    wanted = {title}
    for norm in query.get("normalized") or []:
        if norm.get("from") == title:
            wanted.add(norm.get("to"))
    for page in (query.get("pages") or {}).values():
        if page.get("title") in wanted:
            info = (page.get("imageinfo") or [{}])[0]
            return info if info else None
    return None


def download(url: str) -> bytes:
    """Fetch url into memory (each map is about 6 MB)."""
    last_error = ""
    for attempt in range(RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = resp.read()
            if not data:
                raise RuntimeError("server returned 0 bytes")
            return data
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code} {exc.reason}"
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            last_error = str(exc)
        if attempt < RETRIES:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(last_error or "download failed")


def verify(data: bytes, info: dict) -> None:
    """Check by content that the bytes are the map: a PNG of the size the wiki states, and not a
    stub (the four maps are 5-7 MB). Raises otherwise."""
    size = png_size(data)
    if size is None:
        raise RuntimeError("not a PNG (signature or IHDR missing)")
    if size != (info["width"], info["height"]):
        raise RuntimeError(
            f"size mismatch (expected {info['width']}x{info['height']}, "
            f"got {size[0]}x{size[1]})"
        )
    if len(data) < MIN_BYTES:
        raise RuntimeError(f"only {len(data)} bytes")


def write_source(dest: Path, map_id: str, name: str, title: str, info: dict) -> None:
    record = {
        "map": map_id,
        "name": name,
        "source_page": "https://huntshowdown.wiki.gg/wiki/" + title.replace(" ", "_"),
        "file_url": info["url"],
        "sha1": info["sha1"].lower(),
        "width": info["width"],
        "height": info["height"],
        "owner": OWNER,
        "terms": TERMS,
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    path = dest.with_suffix(".source.json")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def cmd_list() -> int:
    for map_id, name, title in MAPS:
        print(f"{map_id}.png: {name} - {title}")
    print(f"\n{len(MAPS)} maps; target folder: {MAPS_DIR}")
    return 0


def cmd_download(force: bool) -> int:
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        payload = fetch_imageinfo()
    except Exception as exc:  # API down: every map fails, but report each one
        for map_id, _, _ in MAPS:
            print(f"failed {map_id}.png: {exc}")
        return 1

    downloaded = 0
    skipped = 0
    failed = 0
    for map_id, name, title in MAPS:
        dest = MAPS_DIR / f"{map_id}.png"
        tmp = dest.with_name(dest.name + ".tmp")
        info = page_info(payload, title)
        if not info:
            print(f"failed {dest.name}: no imageinfo on the wiki")
            failed += 1
            continue
        if not force and is_current(dest, info["sha1"]):
            print(f"up to date {dest.name}")
            skipped += 1
            continue
        try:
            data = download(info["url"])
            verify(data, info)
            tmp.write_bytes(data)
            os.replace(tmp, dest)
            write_source(dest, map_id, name, title, info)
            print(f"downloaded {dest.name}")
            downloaded += 1
        except Exception as exc:  # one bad map must not stop the rest
            tmp.unlink(missing_ok=True)
            print(f"failed {dest.name}: {exc}")
            failed += 1

    print(f"\n{downloaded} downloaded, {skipped} up to date, {failed} failed. Maps folder: {MAPS_DIR}")
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Download the blank Hunt: Showdown map images from huntshowdown.wiki.gg."
    )
    parser.add_argument("--list", action="store_true", help="print the manifest only")
    parser.add_argument("--force", action="store_true", help="re-download every map")
    parser.add_argument("--dest", type=Path,
                        help="maps folder (default: %%LOCALAPPDATA%%\\HuntCompanion\\data\\maps)")
    args = parser.parse_args(argv)
    if args.dest:
        global MAPS_DIR
        MAPS_DIR = args.dest
    if args.list:
        return cmd_list()
    return cmd_download(args.force)


if __name__ == "__main__":
    sys.exit(main())
