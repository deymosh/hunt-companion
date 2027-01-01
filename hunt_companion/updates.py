"""The latest Hunt Companion release on GitHub, and the release notes for a version.

`check` asks GitHub for the latest release at most once a day and keeps the answer in
data\\update.json, so a slow or rate-limited network never blocks the app: a failed check falls back
to the cached answer. Nothing about the player is sent (a generic User-Agent, no credentials).

`changelog_section` reads a version's section out of CHANGELOG.md; the release workflow uses it as
the release notes.

An installed copy updates itself with the release's installer: `download_installer` fetches it and checks it
against the SHA-256 GitHub publishes for the file, so a broken or swapped download is never run.

Stdlib only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "deymosh/hunt-companion"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
CACHE_SECONDS = 24 * 3600.0
TIMEOUT = 10.0
INSTALLER = "HuntCompanion-Setup.exe"  # the asset installer/build.ps1 makes

_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
_HEADING_RE = re.compile(r"^##\s+\[([^\]]+)\]")


def parse_version(s: str | None) -> tuple[int, int, int] | None:
    """(major, minor, patch) from "1.2.3", "v1.2.3" or "v1.2.3-rc1"; None when malformed.
    A - or + suffix (pre-release or build metadata) is ignored: it counts as that release."""
    m = _VERSION_RE.match(str(s or "").strip())
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def is_newer(latest: str, current: str) -> bool:
    """Whether `latest` is a later release than `current`; False when either is malformed."""
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


def changelog_section(text: str, version: str) -> str | None:
    """The body of the "## [X.Y.Z]" section of a Keep a Changelog file, up to the next "## "
    heading, stripped; None when the file has no section for that version."""
    want = parse_version(version)
    if want is None:
        return None
    body: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            m = _HEADING_RE.match(line)
            if m and parse_version(m[1]) == want:
                inside = True
            continue
        if inside:
            body.append(line)
    return "\n".join(body).strip() if inside else None


def _read(cache: Path) -> dict:
    try:
        d = json.loads(Path(cache).read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(cache: Path, data: dict) -> None:
    cache = Path(cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), "utf-8")
    os.replace(tmp, cache)  # atomic: a crash mid-write never leaves half a cache


def is_fresh(cache: Path, now: float | None = None) -> bool:
    """Whether the cache holds a check younger than a day, so `check` would not use the network."""
    now = time.time() if now is None else now
    try:
        return 0 <= now - float(_read(cache).get("checked")) < CACHE_SECONDS
    except (TypeError, ValueError):
        return False


def cached_info(cache: Path, current: str) -> dict:
    """The cache's answer with no network access (the app paints it while a refresh runs)."""
    return _result(_read(cache), current)


def _fetch_latest() -> dict:
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": "hunt-companion"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        d = json.loads(r.read().decode("utf-8"))
    if not isinstance(d, dict):
        raise ValueError("GitHub returned something that is not a release")
    return d


def _result(data: dict, current: str, error: str | None = None) -> dict:
    latest = data.get("latest")
    out = {"current": current, "latest": latest, "newer": bool(latest and is_newer(latest, current)),
           "url": data.get("url"), "notes": data.get("notes"), "checked": data.get("checked"),
           "installer": data.get("installer")}
    if error:
        out["error"] = error
    return out


def installer_asset(rel: dict) -> dict | None:
    """The installer of a GitHub release: {"url", "sha256"}, or None when it has none we can verify."""
    for a in rel.get("assets") or []:
        url, digest = str(a.get("browser_download_url") or ""), str(a.get("digest") or "")
        if (a.get("name") == INSTALLER and url.startswith(f"https://github.com/{REPO}/releases/download/")
                and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            return {"url": url, "sha256": digest.removeprefix("sha256:")}
    return None


def download_installer(asset: dict, folder: Path, opener=urllib.request.urlopen) -> Path:
    """Download the installer into `folder`. Raises when it isn't the file GitHub describes."""
    folder.mkdir(parents=True, exist_ok=True)
    tmp, dst = folder / (INSTALLER + ".tmp"), folder / INSTALLER
    seen = hashlib.sha256()
    try:
        req = urllib.request.Request(asset["url"], headers={"User-Agent": "hunt-companion"})
        with opener(req, timeout=30) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                seen.update(chunk)
                f.write(chunk)
        if seen.hexdigest() != asset["sha256"]:
            raise RuntimeError("the download doesn't match the release's checksum")
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    return dst


def check(cache: Path, current: str, force: bool = False, now: float | None = None, fetch=None) -> dict:
    """This build against the latest release, from the 24 h cache or a fresh GitHub request.

    A 404 (the repo has no release yet) is cached as `latest: None` so the app stops asking.
    Any other network error keeps the cached answer and adds "error" to it. `fetch` is injectable
    for tests; it returns the GitHub release JSON.
    """
    now = time.time() if now is None else now
    data = _read(cache)
    error = None
    if force or not is_fresh(cache, now):
        try:
            rel = (fetch or _fetch_latest)()
        except urllib.error.HTTPError as e:
            if e.code == 404:  # no release published yet: remember that, don't ask every start
                data = {"checked": now, "latest": None, "url": None, "notes": None, "installer": None}
                try:
                    _write(cache, data)
                except OSError as we:
                    error = f"could not write the cache: {we}"
            else:
                error = f"GitHub answered {e.code}"
        except Exception as e:
            error = str(e) or type(e).__name__
        else:
            data = {"checked": now, "latest": rel.get("tag_name"), "url": rel.get("html_url"),
                    "notes": rel.get("body"), "installer": installer_asset(rel)}
            try:
                _write(cache, data)
            except OSError as e:
                error = f"could not write the cache: {e}"
    return _result(data, current, error)
