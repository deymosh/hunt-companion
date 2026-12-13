#!/usr/bin/env python3
"""Download the copyright-safe default music test pack for Hunt Companion.

Audio is never committed: this script fetches it into
%USERPROFILE%\\Videos\\Hunt Clips\\music, writes a .licence.json record next
to each track and refreshes music\\LICENSES.md.

Usage:
    python tools/music_pack.py            # download missing tracks (idempotent)
    python tools/music_pack.py --list     # print the manifest, download nothing
    python tools/music_pack.py --remove   # delete only files this script made

Exit code 1 if any track failed to download or failed its sha256 check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the checkout, for hunt_companion
from hunt_companion import appdirs  # noqa: E402

USER_AGENT = "HuntCompanion-music-pack/1.0"
MUSIC_DIR = appdirs.MEDIA_ROOT / "music"
TIMEOUT = 60  # seconds per request
RETRIES = 2  # extra attempts after the first one
CHUNK = 1 << 16

# id, title, artist, year, source_page, url, licence, licence_url,
# attribution (None when not required), note, filename, sha256.
# A sha256 starting with "TBD" means "not pinned yet": the first download
# records the hash so it can be pasted in here; later runs enforce it.
ENTRIES = [
    {
        "id": "pd-keeps-on-a-rainin",
        "title": "Keeps on a-rainin'",
        "artist": "Bessie Smith",
        "year": 1923,
        "source_page": "https://archive.org/details/loc-jukebox-670203-keeps-on-a-rainin",
        "url": "https://archive.org/download/loc-jukebox-670203-keeps-on-a-rainin/jukebox-670203_keeps-on-a-rainin.mp3",
        "licence": "Public Domain Mark 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "attribution": None,
        "note": "US public domain: sound recording first published 1923; protection ended under the Music Modernization Act (17 U.S.C. Sec. 1401). Library of Congress National Jukebox via Internet Archive.",
        "filename": "pd - Bessie Smith - Keeps on a-rainin.mp3",
        "sha256": "7c81b589bc1f9cd6a2a47baf511bd6381584c1d124008d89e37c8897ff04b4d9",
    },
    {
        "id": "pd-rainy-weather-blues",
        "title": "Rainy weather blues",
        "artist": "Bessie Smith",
        "year": 1924,
        "source_page": "https://archive.org/details/loc-jukebox-674130-rainy-weather-blues",
        "url": "https://archive.org/download/loc-jukebox-674130-rainy-weather-blues/jukebox-674130_rainy-weather-blues.mp3",
        "licence": "Public Domain Mark 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "attribution": None,
        "note": "US public domain: sound recording first published 1924; protection ended under the Music Modernization Act (17 U.S.C. Sec. 1401). Library of Congress National Jukebox via Internet Archive.",
        "filename": "pd - Bessie Smith - Rainy weather blues.mp3",
        "sha256": "09c26972dd91fb2e4c1e1cc79e88e1219e7df4c072035509dfc21c3a43ccad44",
    },
    {
        "id": "pd-st-louis-blues",
        "title": "St. Louis blues",
        "artist": "Ted Lewis Jazz Band",
        "year": 1922,
        "source_page": "https://archive.org/details/loc-jukebox-669595-st-louis-blues",
        "url": "https://archive.org/download/loc-jukebox-669595-st-louis-blues/jukebox-669595_st-louis-blues.mp3",
        "licence": "Public Domain Mark 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "attribution": None,
        "note": "US public domain: sound recording first published 1922; protection ended under the Music Modernization Act (17 U.S.C. Sec. 1401). Library of Congress National Jukebox via Internet Archive.",
        "filename": "pd - Ted Lewis Jazz Band - St. Louis blues.mp3",
        "sha256": "68fb9ae116e277d31eda50be5b64d74e2db5ec623f999c0c4a2ccf63af0019b3",
    },
    {
        "id": "pd-crazy-blues",
        "title": "Crazy blues",
        "artist": "Original Dixieland Jazz Band",
        "year": 1921,
        "source_page": "https://archive.org/details/loc-jukebox-188857-crazy-blues",
        "url": "https://archive.org/download/loc-jukebox-188857-crazy-blues/jukebox-188857_crazy-blues.mp3",
        "licence": "Public Domain Mark 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/mark/1.0/",
        "attribution": None,
        "note": "US public domain: sound recording first published 1921; protection ended under the Music Modernization Act (17 U.S.C. Sec. 1401). Library of Congress National Jukebox via Internet Archive.",
        "filename": "pd - Original Dixieland Jazz Band - Crazy blues.mp3",
        "sha256": "53551b554a5d67849a4c0753881cdc7b666da427101bc03a1bc1b03d1901dd43",
    },
    {
        "id": "cc0-drunken-saloon",
        "title": "Drunken Saloon",
        "artist": "iamoneabe",
        "year": None,
        "source_page": "https://opengameart.org/content/drunken-saloon",
        "url": "https://opengameart.org/sites/default/files/drunken_saloon_0.mp3",
        "licence": "CC0 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "attribution": None,
        "note": "No attribution necessary. Author's optional credit link: https://allmylinks.com/iamoneabe",
        "filename": "cc0 - Drunken Saloon.mp3",
        "sha256": "6cea4a3565c6aeed74603fed61bdbb052ae26ac547522e954673b6ac826d05ab",
    },
    {
        "id": "cc0-mister-blues",
        "title": "Mister Blues",
        "artist": "iamoneabe",
        "year": None,
        "source_page": "https://opengameart.org/content/mister-blues",
        "url": "https://opengameart.org/sites/default/files/mister_blues_0.mp3",
        "licence": "CC0 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "attribution": None,
        "note": "CC0; no attribution required. Author confirmed in the comments: 'The song is CC ZERO (AKA Public Domain)'.",
        "filename": "cc0 - Mister Blues.mp3",
        "sha256": "175c407405c9dee9939810473218f7ad32d4d5eabd0622858513c5a5e92bacf8",
    },
    {
        "id": "cc0-banjo-something",
        "title": "Banjo_something",
        "artist": "G_P",
        "year": None,
        "source_page": "https://opengameart.org/content/banjosomething",
        "url": "https://opengameart.org/sites/default/files/banjo_something.mp3",
        "licence": "CC0 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "attribution": None,
        "note": "CC0; no attribution required.",
        "filename": "cc0 - Banjo_something.mp3",
        "sha256": "4a04a8bf82d16fe131c3c2db7d5d1bc6d943cf91b4750a1cbec9ddfbbe16739c",
    },
    {
        "id": "ccby-black-tea-rag",
        "title": "Black Tea Rag",
        "artist": "decimnet",
        "year": None,
        "source_page": "https://opengameart.org/content/black-tea-rag",
        "url": "https://opengameart.org/sites/default/files/blacktearag_0.mp3",
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "attribution": '"Black Tea Rag" by decimnet, licensed CC BY 4.0: https://opengameart.org/content/black-tea-rag',
        "note": "CC BY 4.0: the attribution line must appear in the Short's description whenever this track is used.",
        "filename": "ccby - Black Tea Rag.mp3",
        "sha256": "074b44a61e322a44d1e29f50ce7e91c42f9d73a56e3a4e42617e25cbef5156c7",
    },
]

INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def expected_sha(entry: dict) -> str:
    sha = (entry.get("sha256") or "").strip().lower()
    if not sha or sha.startswith("tbd"):
        return ""
    return sha


def safe_filename(name: str) -> str:
    """Reject anything that could escape the music folder."""
    if not name or name != Path(name).name or INVALID_NAME.search(name):
        raise ValueError(f"unsafe manifest filename: {name!r}")
    return name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(entry: dict, dest: Path) -> str:
    """Fetch entry['url'] to dest atomically; return the sha256 of the bytes."""
    expected = expected_sha(entry)
    tmp = dest.with_name(dest.name + ".part")
    last_error = ""
    for attempt in range(RETRIES + 1):
        try:
            tmp.unlink(missing_ok=True)
            req = urllib.request.Request(
                entry["url"], headers={"User-Agent": USER_AGENT}
            )
            digest = hashlib.sha256()
            size = 0
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp, open(
                tmp, "wb"
            ) as fh:
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    fh.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            if size == 0:
                raise RuntimeError("server returned 0 bytes")
            sha = digest.hexdigest()
            if expected and sha != expected:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(
                    f"sha256 mismatch (expected {expected}, got {sha}); "
                    "the remote file changed - refusing to keep it"
                )
            os.replace(tmp, dest)
            return sha
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code} {exc.reason}"
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            last_error = str(exc)
            if "sha256 mismatch" in last_error:
                break  # deterministic; repeating the request will not help
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        if attempt < RETRIES:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{entry['id']}: {last_error}")


def record_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".licence.json")


def write_record(entry: dict, dest: Path, sha: str, keep_time: bool = False) -> None:
    path = record_path(dest)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    if keep_time and path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("sha256") == sha and old.get("downloaded_at"):
                stamp = old["downloaded_at"]
        except (OSError, ValueError):
            pass
    record = {
        "title": entry["title"],
        "artist": entry["artist"],
        "year": entry["year"],
        "licence": entry["licence"],
        "licence_url": entry["licence_url"],
        "source_page": entry["source_page"],
        "url": entry["url"],
        "sha256": sha,
        "downloaded_at": stamp,
        "attribution": entry["attribution"],
        "note": entry["note"],
    }
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _md_cell(value) -> str:
    return str(value).replace("|", "\\|")


def write_licenses() -> None:
    """Refresh LICENSES.md from the .licence.json records in the music folder."""
    target = MUSIC_DIR / "LICENSES.md"
    rows = []
    attributions = []
    seen = set()
    ordered = [e["filename"] for e in ENTRIES]
    names = ordered + sorted(
        p.name[: -len(".licence.json")]
        for p in MUSIC_DIR.glob("*.licence.json")
        if p.name[: -len(".licence.json")] not in ordered
    )
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        path = MUSIC_DIR / (name + ".licence.json")
        if not path.exists():
            continue
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows.append(
            "| {file} | {title} | {artist} | {year} | [{lic}]({lic_url}) | "
            "[source]({page}) |".format(
                file=_md_cell(name),
                title=_md_cell(rec.get("title", "")),
                artist=_md_cell(rec.get("artist", "")),
                year=rec.get("year") or "-",
                lic=_md_cell(rec.get("licence", "")),
                lic_url=rec.get("licence_url", ""),
                page=rec.get("source_page", ""),
            )
        )
        if rec.get("attribution"):
            attributions.append(rec["attribution"])

    if not rows:
        target.unlink(missing_ok=True)
        return

    lines = [
        "# Music licences",
        "",
        "Tracks downloaded by `tools/music_pack.py` into this folder. The audio "
        "is never committed to the repo; re-run the script to fetch it.",
        "",
        "| File | Title | Artist | Year | Licence | Source |",
        "| --- | --- | --- | --- | --- | --- |",
        *rows,
        "",
        "## Attribution (paste into a Short's description)",
        "",
    ]
    if attributions:
        lines.extend(f"- {line}" for line in attributions)
    else:
        lines.append("No track in this pack currently requires attribution.")
    lines.extend(
        [
            "",
            "Tracks under the Public Domain Mark or CC0 need no attribution; "
            "the lines above are the only ones a Short must carry.",
            "",
        ]
    )
    text = "\n".join(lines)
    if not target.exists() or target.read_text(encoding="utf-8") != text:
        target.write_text(text, encoding="utf-8")


def cmd_list() -> int:
    for entry in ENTRIES:
        sha = expected_sha(entry)
        pin = sha[:12] + "..." if sha else "not pinned yet"
        year = entry["year"] or "year unknown"
        print(f"{entry['id']}: {entry['title']} - {entry['artist']} ({year})")
        print(f"  licence: {entry['licence']}  sha256: {pin}")
        print(f"  file:    {entry['filename']}")
        print(f"  url:     {entry['url']}")
    print(f"\n{len(ENTRIES)} tracks; target folder: {MUSIC_DIR}")
    return 0


def cmd_remove() -> int:
    removed = 0
    kept = 0
    for entry in ENTRIES:
        dest = MUSIC_DIR / safe_filename(entry["filename"])
        rec_path = record_path(dest)
        tmp = dest.with_name(dest.name + ".part")
        if tmp.exists():
            tmp.unlink()
        if not rec_path.exists():
            print(f"[keep] {dest.name} (no .licence.json record: not ours)")
            kept += 1
            continue
        try:
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print(f"[keep] {dest.name} (unreadable .licence.json record)")
            kept += 1
            continue
        if rec.get("url") != entry["url"]:
            print(f"[keep] {dest.name} (record does not match the manifest)")
            kept += 1
            continue
        dest.unlink(missing_ok=True)
        rec_path.unlink(missing_ok=True)
        print(f"[rm  ] {dest.name}")
        removed += 1
    write_licenses()
    print(f"\n{removed} removed, {kept} left alone. Music folder: {MUSIC_DIR}")
    return 0


def cmd_download() -> int:
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    downloaded = 0
    skipped = 0
    failed = 0
    for entry in ENTRIES:
        dest = MUSIC_DIR / safe_filename(entry["filename"])
        expected = expected_sha(entry)
        try:
            if dest.exists():
                current = sha256_file(dest)
                if expected and current == expected:
                    write_record(entry, dest, current, keep_time=True)
                    print(f"[skip] {dest.name}")
                    skipped += 1
                    continue
                if not expected:
                    write_record(entry, dest, current, keep_time=True)
                    print(
                        f"[skip] {dest.name} (adopted sha256={current}; "
                        "pin it in the manifest)"
                    )
                    skipped += 1
                    continue
                print(f"[reget] {dest.name} (on-disk sha256 does not match)")
            sha = download(entry, dest)
            write_record(entry, dest, sha)
            size_mb = dest.stat().st_size / 1e6
            extra = "" if expected else f", sha256={sha} (pin it in the manifest)"
            print(f"[get ] {dest.name} ({size_mb:.2f} MB{extra})")
            downloaded += 1
        except Exception as exc:  # one bad track must not stop the rest
            print(f"[fail] {dest.name}: {exc}")
            failed += 1
    write_licenses()
    print(
        f"\n{downloaded} downloaded, {skipped} skipped, {failed} failed. "
        f"Music folder: {MUSIC_DIR}"
    )
    if failed:
        return 1
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Download the copyright-safe Hunt Companion music test pack."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="print the manifest only")
    group.add_argument(
        "--remove", action="store_true", help="delete only files this script created"
    )
    parser.add_argument("--dest", type=Path, help="music folder (default: Videos\\Hunt Clips\\music)")
    args = parser.parse_args(argv)
    if args.dest:
        global MUSIC_DIR
        MUSIC_DIR = args.dest
    if args.list:
        return cmd_list()
    if args.remove:
        return cmd_remove()
    return cmd_download()


if __name__ == "__main__":
    sys.exit(main())
