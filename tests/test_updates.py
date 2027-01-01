"""Version parsing, the 24 h update cache and the CHANGELOG section used as release notes."""
import hashlib
import io
import json
import urllib.error
from pathlib import Path

import pytest

from hunt_companion import config, updates


def release(tag="v0.2.0"):
    return {"tag_name": tag, "html_url": "https://example.test/releases/0.2.0",
            "body": "What changed", "assets": [{"name": "Other.zip"}, {
                "name": updates.INSTALLER, "digest": "sha256:" + "a" * 64,
                "browser_download_url": f"https://github.com/{updates.REPO}/releases/download/{tag}/{updates.INSTALLER}"}]}


def cache_file(tmp_path, checked, latest="v0.2.0"):
    p = tmp_path / "update.json"
    p.write_text(json.dumps({"checked": checked, "latest": latest, "url": "https://example.test/r",
                             "notes": "n"}), "utf-8")
    return p


@pytest.mark.parametrize("text, expected", [
    ("1.2.3", (1, 2, 3)),
    ("v1.2.3", (1, 2, 3)),
    (" v0.10.1 ", (0, 10, 1)),
    ("v1.2.3-rc1", (1, 2, 3)),
    ("1.2.3+build.5", (1, 2, 3)),
    ("", None),
    ("v1.2", None),
    ("1.2.3.4", None),
    ("abc", None),
    (None, None),
])
def test_parse_version(text, expected):
    assert updates.parse_version(text) == expected


@pytest.mark.parametrize("latest, current, expected", [
    ("v0.2.0", "0.1.0", True),
    ("1.0.0", "0.9.9", True),
    ("v0.1.0", "0.1.0", False),
    ("v0.0.9", "0.1.0", False),
    ("v0.1.1-rc1", "0.1.0", True),
    ("nonsense", "0.1.0", False),
    ("v0.2.0", "nonsense", False),
])
def test_is_newer(latest, current, expected):
    assert updates.is_newer(latest, current) is expected


CHANGELOG = """# Changelog

## [Unreleased]

## [0.2.0] - 2026-12-01

### Added
- New thing

### Fixed
- Old thing

## [0.1.0] - 2026-11-01

- First release
"""


def test_changelog_section_returns_the_section_body():
    assert updates.changelog_section(CHANGELOG, "0.2.0") == "### Added\n- New thing\n\n### Fixed\n- Old thing"


def test_changelog_section_accepts_the_v_prefix():
    assert updates.changelog_section(CHANGELOG, "v0.1.0") == "- First release"


def test_changelog_section_stops_at_the_next_heading():
    section = updates.changelog_section(CHANGELOG, "0.2.0")
    assert "0.1.0" not in section
    assert "First release" not in section


def test_changelog_section_is_none_when_missing():
    assert updates.changelog_section(CHANGELOG, "9.9.9") is None
    assert updates.changelog_section("", "0.1.0") is None
    assert updates.changelog_section(CHANGELOG, "not a version") is None


def test_check_uses_a_fresh_cache_without_fetching(tmp_path):
    p = cache_file(tmp_path, 1000.0)

    def fetch():
        raise AssertionError("a fresh cache must not hit the network")

    res = updates.check(p, "0.1.0", now=1060.0, fetch=fetch)
    assert res["latest"] == "v0.2.0"
    assert res["newer"] is True
    assert "error" not in res


def test_check_refetches_and_rewrites_a_stale_cache(tmp_path):
    p = cache_file(tmp_path, 0.0)
    calls = []

    def fetch():
        calls.append(1)
        return release("v0.3.0")

    now = updates.CACHE_SECONDS + 10
    res = updates.check(p, "0.1.0", now=now, fetch=fetch)
    assert calls == [1]
    assert res["latest"] == "v0.3.0" and res["newer"] is True
    cached = json.loads(p.read_text("utf-8"))
    assert cached["latest"] == "v0.3.0" and cached["checked"] == now
    assert not list(tmp_path.glob("*.tmp"))


def test_check_force_refetches_a_fresh_cache(tmp_path):
    p = cache_file(tmp_path, 1000.0)
    calls = []

    def fetch():
        calls.append(1)
        return release("v0.2.0")

    res = updates.check(p, "0.1.0", force=True, now=1001.0, fetch=fetch)
    assert calls == [1] and res["newer"] is True


def test_check_writes_the_cache_from_the_release_json(tmp_path):
    p = tmp_path / "update.json"
    updates.check(p, "0.1.0", now=1.0, fetch=release)
    assert json.loads(p.read_text("utf-8")) == {
        "checked": 1.0, "latest": "v0.2.0", "url": "https://example.test/releases/0.2.0",
        "notes": "What changed", "installer": updates.installer_asset(release())}


def test_check_404_caches_no_release(tmp_path):
    p = tmp_path / "update.json"

    def fetch():
        raise urllib.error.HTTPError(updates.API, 404, "Not Found", {}, None)

    res = updates.check(p, "0.1.0", now=5.0, fetch=fetch)
    assert res["latest"] is None and res["newer"] is False and "error" not in res
    assert json.loads(p.read_text("utf-8"))["latest"] is None


def test_check_network_error_returns_the_cached_answer(tmp_path):
    p = cache_file(tmp_path, 0.0, latest="v0.5.0")

    def fetch():
        raise urllib.error.URLError("offline")

    res = updates.check(p, "0.1.0", now=updates.CACHE_SECONDS + 10, fetch=fetch)
    assert res["latest"] == "v0.5.0" and res["newer"] is True
    assert "offline" in res["error"]
    # the old timestamp is kept, so the next request tries the network again
    assert json.loads(p.read_text("utf-8"))["checked"] == 0.0


def test_check_ignores_a_broken_cache(tmp_path):
    p = tmp_path / "update.json"
    p.write_text("{not json", "utf-8")
    res = updates.check(p, "0.1.0", now=1.0, fetch=lambda: release("v0.2.0"))
    assert res["newer"] is True


def test_check_updates_default_is_on():
    assert config.validate({})["app"]["check_updates"] is True
    assert config.validate({"app": {"check_updates": "off"}})["app"]["check_updates"] is False


def test_version_has_a_changelog_section():
    import hunt_companion

    changelog = Path(__file__).resolve().parents[1] / "CHANGELOG.md"
    text = changelog.read_text(encoding="utf-8")
    assert updates.changelog_section(text, hunt_companion.__version__) is not None


def test_the_installer_is_found_with_its_checksum():
    a = updates.installer_asset(release())
    assert a["url"].endswith("/v0.2.0/HuntCompanion-Setup.exe") and a["sha256"] == "a" * 64


@pytest.mark.parametrize("change", [
    {"name": "Something-Else.exe"}, {"digest": None}, {"digest": "md5:abc"},
    {"browser_download_url": "https://example.test/HuntCompanion-Setup.exe"}])
def test_an_installer_that_cannot_be_verified_is_ignored(change):
    rel = release()
    rel["assets"][1].update(change)
    assert updates.installer_asset(rel) is None
    assert updates.installer_asset({}) is None


def test_download_checks_the_checksum(tmp_path):
    data = b"MZ installer"
    good = {"url": "https://example.test/x", "sha256": hashlib.sha256(data).hexdigest()}
    opener = lambda req, timeout: io.BytesIO(data)
    exe = updates.download_installer(good, tmp_path / "up", opener)
    assert exe.read_bytes() == data
    exe.unlink()
    with pytest.raises(RuntimeError, match="checksum"):
        updates.download_installer({**good, "sha256": "0" * 64}, tmp_path / "up", opener)
    assert list((tmp_path / "up").iterdir()) == []  # nothing that could be run by mistake
