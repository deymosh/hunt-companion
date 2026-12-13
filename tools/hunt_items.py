#!/usr/bin/env python3
"""Build a local snapshot of Hunt: Showdown 1896 item data from huntshowdown.wiki.gg.

Source: https://huntshowdown.wiki.gg  (MediaWiki API only, no HTML scraping)
Licence: CC BY-SA 4.0 (verified at runtime via api.php siteinfo rightsinfo)

Output (default ``%LOCALAPPDATA%\\HuntCompanion\\data\\items.json``)::

    {
      "source": "huntshowdown.wiki.gg",
      "licence": "CC BY-SA 4.0",
      "licence_url": "https://creativecommons.org/licenses/by-sa/4.0",
      "attribution": "Item data from huntshowdown.wiki.gg (CC BY-SA 4.0). "
                     "Hunt: Showdown 1896 is (c) Crytek GmbH.",
      "fetched_at": "<ISO-8601 UTC>",
      "game_version": "2.10" | null,
      "items": [
        {
          "id": "<slug>",              # stable slug, unique within the file
          "name": "Mosin-Nagant Avtomat",
          "category": "weapon" | "tool" | "consumable" | "trait" | "ammo",
          "type": "rifle",             # weapon class; tool/consumable subtype;
                                       # trait category; ammo section. May be null.
          "slot": 5,                   # weapon size in slots (1-5), else null
          "price": 850,                # Hunt Dollars, else null
          "base": "mosin-nagant",      # id of the parent/base weapon for variants
          "ammo": ["Special Long", "Incendiary Ammo", "Spitzer Ammo"],
          "trait_cost": null,          # upgrade points for traits, else null
          "wiki_url": "https://huntshowdown.wiki.gg/wiki/Mosin-Nagant/Avtomat",
          "revision_id": 12345,        # page revision used
          "revision_time": "2026-..."
        }
      ],
      "ammo": [                        # convenience index of the ammo entries
        {"id": "ammo-incendiary-ammo", "name": "Incendiary Ammo",
         "type": "custom", "price": 70, "used_by": ["mosin-nagant", ...]}
      ],
      "warnings": [{"title": "...", "reason": "..."}]
    }

Notes on provenance / inference
-------------------------------
* Prices, slots, ammo classes and trait costs come straight from the infobox
  parameters ``Price``, ``Size``, ``Ammo Type``, ``Cost`` of
  ``Infobox Weapon`` / ``Infobox Tool`` / ``Infobox Consumable`` /
  ``Infobox Trait``.
* Weapon ``type`` (rifle / shotgun / pistol / bow / crossbow / melee / special)
  is **inferred** from the page name and the first sentence of its Description
  section, plus the exact "Melee Weapons" list on the Weapons page. The wiki
  has no infobox parameter for it. Items where it could not be inferred get
  ``type: null`` and a warning.
* Tool and consumable ``type`` is taken from their wiki categories
  (``Melee Tools``, ``Healing Consumables``, ...), lower-cased.
* ``ammo`` lists the base ammo class (``Ammo Type``) plus every custom ammo
  name shown in the page's "Ammo Types" section.
* Ammo prices come from the "Ammo Types" sections of weapon pages
  ("Incendiary Ammo - 70 Hunt Dollars").  The same custom ammo costs
  different amounts for different ammo classes/handgun vs rifle, so an ammo
  entry keeps a price only when every observed value agrees; otherwise
  ``price`` is null.  Ammo listed as Scarce also has ``price: null``.
* ``game_version`` is read from the "Current game version" box on the wiki
  main page (``{{Update|2.10}}``).
* Only facts are kept: names, numbers, categories. No prose from the wiki.

Usage:
    python tools/hunt_items.py [--refresh] [--out PATH] [--limit N] [--stats]

The script is polite: one API request per second, batched content queries
(50 titles), ``maxlag=5``, and exponential backoff on 429/5xx/ratelimited.
Raw API responses are cached in ``<data>/_wiki_cache`` so development reruns
do not hit the wiki again; ``--refresh`` bypasses the cache.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the checkout, for hunt_companion
from hunt_companion import appdirs  # noqa: E402

WIKI_API = "https://huntshowdown.wiki.gg/api.php"
WIKI_BASE = "https://huntshowdown.wiki.gg/wiki/"
USER_AGENT = "HuntCompanion-items/1.0 (personal, non-commercial; local snapshot)"
MIN_INTERVAL = 1.0  # seconds between network requests
BATCH = 50          # MediaWiki limit for page content queries

DEFAULT_DATA_DIR = appdirs.APP_ROOT / "data"
DEFAULT_OUT = DEFAULT_DATA_DIR / "items.json"
CACHE_DIR = DEFAULT_DATA_DIR / "_wiki_cache"

CATEGORIES = {
    "weapon": "Weapons",
    "tool": "Tools",
    "consumable": "Consumables",
    "trait": "Traits",
}
INFOBOX = {
    "weapon": "Infobox Weapon",
    "tool": "Infobox Tool",
    "consumable": "Infobox Consumable",
    "trait": "Infobox Trait",
}
CAT_ORDER = ["weapon", "tool", "consumable", "trait", "ammo"]

LICENCE_FALLBACK_URL = "https://creativecommons.org/licenses/by-sa/4.0"
ATTRIBUTION = (
    "Item data from huntshowdown.wiki.gg (CC BY-SA 4.0). "
    "Hunt: Showdown 1896 is © Crytek GmbH."
)

# Tool / consumable category prefixes -> subtype.
SUBTYPES = [
    "Melee", "Healing", "Explosive", "Fire", "Poison", "Rending",
    "Throwable", "Placeable", "Noise", "Vision", "Light",
]
# Weapon classification keywords, checked in this order.
TYPE_KEYWORDS = [
    ("crossbow", "crossbow"),
    ("bow", "bow"),
    ("revolver", "pistol"),
    ("pistol", "pistol"),
    ("shotgun", "shotgun"),
    ("rifle", "rifle"),
    ("carbine", "rifle"),
    ("harpoon launcher", "special"),
    ("launcher", "special"),
]
# Fallback from the infobox Ammo Type value when the description has no keyword.
AMMO_TYPE_FALLBACK = {
    "shell": "shotgun",
    "shells": "shotgun",
    "bolt": "crossbow",
    "compact bolt": "crossbow",
    "arrow": "bow",
    "special": "special",
    "oil": "special",
}


# --------------------------------------------------------------------------
# small text utilities
# --------------------------------------------------------------------------

COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
REF_RE = re.compile(r"<ref[^>]*>.*?</ref\s*>|<ref[^>]*/\s*>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub("", text)


def template_spans(text: str):
    """Yield (start, end) of every outermost ``{{...}}`` span."""
    i = 0
    n = len(text)
    while i < n:
        j = text.find("{{", i)
        if j < 0:
            return
        end = find_template_end(text, j)
        if end < 0:
            return
        yield j, end
        i = end


def remove_templates(text: str) -> str:
    out: list[str] = []
    i = 0
    for start, end in template_spans(text):
        out.append(text[i:start])
        i = end
    out.append(text[i:])
    return "".join(out)


def render_wiki_text(text: str, show_template_names: bool = False) -> str:
    """Remove templates, or keep the display argument of item templates.

    ``{{Weapon|Mosin-Nagant|Avtomat}}`` displays "Avtomat", ``{{Tool|Knife}}``
    displays "Knife" and ``{{Ammo_Icon|...}}`` displays nothing. The wiki has
    a few malformed template calls (a stray ``}``), so this uses balanced
    scanning rather than a regex.
    """
    out: list[str] = []
    i = 0
    for start, end in template_spans(text):
        out.append(text[i:start])
        if show_template_names:
            inner = text[start + 2:end - 2]
            parts = split_top_level(inner, "|")
            tname = clean_text(parts[0]).lower() if parts else ""
            positional = [
                clean_text(p) for p in parts[1:] if find_top_level_eq(p) < 0
            ]
            if tname in ("weapon", "tool", "consumable", "trait", "hunter") and positional:
                out.append(positional[-1])
        i = end
    out.append(text[i:])
    return "".join(out)


def clean_text(value: str) -> str:
    """Turn one infobox value into plain text (links, refs, templates, tags)."""
    if value is None:
        return ""
    v = strip_comments(value)
    v = REF_RE.sub("", v)
    v = re.sub(r"<br\s*/?>", " ", v, flags=re.I)
    v = TAG_RE.sub(" ", v)
    v = remove_templates(v)
    for _ in range(4):
        new = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]]*)\]\]", r"\1", v)
        if new == v:
            break
        v = new
    v = v.replace("'''", "").replace("''", "")
    v = re.sub(r"\s+", " ", v).strip()
    return v


def clean_heading(heading: str) -> str:
    """Plain text of a wiki heading, keeping the display text of item links."""
    heading = strip_comments(heading)
    # First pass keeps the visible name of {{Weapon|...}} etc.; then strip
    # whatever templates are left (icons) and clean the remaining text.
    heading = render_wiki_text(heading, show_template_names=True)
    return clean_text(heading)


def find_template_end(text: str, start: int) -> int:
    """Index just past the matching ``}}`` for the ``{{`` at *start*."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        if text.startswith("{{", i):
            depth += 1
            i += 2
        elif text.startswith("}}", i):
            depth -= 1
            i += 2
            if depth <= 0:
                return i
        else:
            i += 1
    return -1


def split_top_level(text: str, sep: str = "|") -> list[str]:
    """Split on *sep* at template/link depth zero."""
    parts: list[str] = []
    buf: list[str] = []
    curly = bracket = 0
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("{{", i):
            curly += 1
            buf.append("{{")
            i += 2
            continue
        if text.startswith("}}", i):
            curly -= 1
            buf.append("}}")
            i += 2
            continue
        if text.startswith("[[", i):
            bracket += 1
            buf.append("[[")
            i += 2
            continue
        if text.startswith("]]", i):
            bracket -= 1
            buf.append("]]")
            i += 2
            continue
        ch = text[i]
        if ch == sep and curly == 0 and bracket == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def find_top_level_eq(text: str) -> int:
    curly = bracket = 0
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("{{", i):
            curly += 1
            i += 2
            continue
        if text.startswith("}}", i):
            curly -= 1
            i += 2
            continue
        if text.startswith("[[", i):
            bracket += 1
            i += 2
            continue
        if text.startswith("]]", i):
            bracket -= 1
            i += 2
            continue
        if text[i] == "=" and curly == 0 and bracket == 0:
            return i
        i += 1
    return -1


def norm_param(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip().lower()


def parse_template(text: str, start: int) -> tuple[str, dict[str, str], list[str]]:
    """Parse the template starting at *start* (which points at ``{{``)."""
    end = find_template_end(text, start)
    if end < 0:
        return "", {}, []
    inner = text[start + 2:end - 2]
    parts = split_top_level(inner, "|")
    name = clean_text(parts[0]) if parts else ""
    named: dict[str, str] = {}
    positional: list[str] = []
    for part in parts[1:]:
        eq = find_top_level_eq(part)
        if eq < 0:
            positional.append(part)
        else:
            named[norm_param(part[:eq])] = part[eq + 1:]
    return name, named, positional


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "item"


def parse_int(value: str) -> int | None:
    m = re.search(r"\d[\d,]*", value or "")
    if not m:
        return None
    return int(m.group(0).replace(",", ""))


# --------------------------------------------------------------------------
# API client
# --------------------------------------------------------------------------

class WikiError(RuntimeError):
    pass


class WikiClient:
    def __init__(self, cache_dir: Path, refresh: bool = False):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.refresh = refresh
        self._last = 0.0
        self.requests = 0  # network requests actually made

    def _throttle(self) -> None:
        wait = MIN_INTERVAL - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _path(self, params: dict) -> Path:
        key = hashlib.sha1(
            json.dumps(params, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return self.cache_dir / (key + ".json")

    def api(self, params: dict) -> dict:
        full = {"format": "json", "formatversion": "2", "maxlag": "5"}
        full.update(params)
        path = self._path(full)

        if not self.refresh and path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass

        body = urllib.parse.urlencode(full).encode("utf-8")
        last_error = "unknown"
        for attempt in range(6):
            self._throttle()
            self.requests += 1
            req = urllib.request.Request(
                WIKI_API,
                data=body,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
            retry = False
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    raw = resp.read()
                data = json.loads(raw.decode("utf-8"))
                err = data.get("error")
                if err:
                    code = str(err.get("code", ""))
                    last_error = f"{code}: {err.get('info', '')}"
                    if code in ("maxlag", "ratelimited", "readonly", "internal_api_error_DBQueryError"):
                        retry = True
                    else:
                        raise WikiError(f"API error for {params}: {last_error}")
                else:
                    path.write_bytes(raw)
                    return data
            except urllib.error.HTTPError as exc:
                last_error = f"HTTP {exc.code}"
                if exc.code == 429 or 500 <= exc.code < 600:
                    retry = True
                else:
                    raise WikiError(f"HTTP {exc.code} for {params}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = f"network: {exc}"
                retry = True

            if not retry:
                raise WikiError(f"request failed for {params}: {last_error}")
            wait = min(60.0, 2.0 ** (attempt + 1))
            print(f"  retry {attempt + 1} in {wait:.0f}s ({last_error})", file=sys.stderr)
            time.sleep(wait)
        raise WikiError(f"giving up on {params}: {last_error}")


def chunks(seq: list, size: int):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def fetch_category_titles(client: WikiClient, category: str) -> list[str]:
    titles: list[str] = []
    params = {
        "action": "query",
        "list": "categorymembers",
        "cmtitle": "Category:" + category,
        "cmlimit": "500",
        "cmtype": "page",
    }
    while True:
        data = client.api(params)
        for member in data.get("query", {}).get("categorymembers", []):
            if member.get("ns") == 0:
                titles.append(member["title"])
        if "continue" not in data:
            break
        params = {**params, **data["continue"]}
    # de-duplicate, keep order
    seen = set()
    out = []
    for t in titles:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def fetch_pages(client: WikiClient, titles: list[str]) -> dict[str, dict]:
    pages: dict[str, dict] = {}
    for chunk in chunks(titles, BATCH):
        data = client.api({
            "action": "query",
            "prop": "revisions",
            "rvprop": "content|ids|timestamp",
            "rvslots": "main",
            "titles": "|".join(chunk),
        })
        for page in data.get("query", {}).get("pages", []):
            pages[page["title"]] = page
    return pages


def fetch_page_categories(client: WikiClient, titles: list[str]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {t: [] for t in titles}
    for chunk in chunks(titles, BATCH):
        params = {
            "action": "query",
            "prop": "categories",
            "cllimit": "max",
            "clshow": "!hidden",
            "titles": "|".join(chunk),
        }
        while True:
            data = client.api(params)
            for page in data.get("query", {}).get("pages", []):
                cats = result.setdefault(page["title"], [])
                for cat in page.get("categories", []):
                    title = cat["title"]
                    if title.startswith("Category:"):
                        title = title[len("Category:"):]
                    cats.append(title)
            if "continue" not in data:
                break
            params = {**params, **data["continue"]}
    return result


# --------------------------------------------------------------------------
# wikitext parsing
# --------------------------------------------------------------------------

def page_content(page: dict) -> str | None:
    try:
        return page["revisions"][0]["slots"]["main"]["content"]
    except (KeyError, IndexError, TypeError):
        return None


def page_revision(page: dict) -> tuple[int | None, str | None]:
    try:
        rev = page["revisions"][0]
        return rev.get("revid"), rev.get("timestamp")
    except (KeyError, IndexError, TypeError):
        return None, None


def find_infobox(content: str, name: str) -> dict[str, str] | None:
    pattern = re.compile(
        r"\{\{\s*" + r"\s+".join(re.escape(p) for p in name.split()) + r"(?=[\s|}])",
        re.I,
    )
    m = pattern.search(content)
    if not m:
        return None
    _, named, _ = parse_template(content, m.start())
    return named


def get(params: dict[str, str], key: str) -> str:
    return params.get(key, "")


def description_text(content: str) -> str:
    m = re.search(r"==+\s*Description\s*==+\s*(.*?)(?=\n==[^=]|\Z)", content, re.S | re.I)
    if m:
        return clean_text(m.group(1))
    return ""


def infer_weapon_type(name: str, description: str, ammo_type: str,
                      melee_titles: set[str], title: str) -> str | None:
    if title in melee_titles:
        return "melee"
    # a weapon's own name is the strongest signal ("Officer Carbine" is a
    # carbine even though its description also says "pistol")
    name_l = name.lower()
    for keyword, value in (("crossbow", "crossbow"), ("carbine", "rifle"),
                           ("rifle", "rifle"), ("bow", "bow")):
        if re.search(r"\b" + re.escape(keyword), name_l):
            return value
    haystack = f"{name} {description}".lower()
    for keyword, value in TYPE_KEYWORDS:
        if re.search(r"\b" + re.escape(keyword) + r"\b", haystack):
            return value
    return AMMO_TYPE_FALLBACK.get(ammo_type.strip().lower())


def parse_ammo_types_section(content: str) -> list[tuple[str, int | None]]:
    """Custom ammo names and (optional) prices from an "Ammo Types" section."""
    m = re.search(
        r"==+\s*Ammo\s*Types?\s*==+\s*(.*?)(?=\n==[^=]|\Z)", content, re.S | re.I
    )
    if not m:
        return []
    section = m.group(1)
    out: list[tuple[str, int | None]] = []
    seen = set()
    for line in section.splitlines():
        if "{{" not in line:
            continue
        price = None
        pm = re.search(r"(\d[\d,]*)\s*\{\{\s*Hunt[ _]?Dollars", line, re.I)
        if pm:
            price = int(pm.group(1).replace(",", ""))
        for tm in re.finditer(r"\{\{\s*Ammo(?:[ _]?Icon)?\s*\|([^{}]*)\}\}", line, re.I):
            inner = tm.group(1)
            parts = split_top_level(inner, "|")
            # first positional argument is the ammo name for {{Ammo|...}};
            # for {{Ammo Icon|icon|name}} it is the second positional.
            positional = []
            for part in parts:
                if find_top_level_eq(part) < 0:
                    positional.append(clean_text(part))
            if not positional:
                continue
            template_name = clean_text(tm.group(0)[2:].split("|")[0]).lower()
            if "icon" in template_name:
                ammo_name = positional[1] if len(positional) > 1 else positional[0]
            else:
                ammo_name = positional[0]
            ammo_name = re.sub(r"\s+", " ", ammo_name).strip()
            if not ammo_name:
                continue
            if ammo_name not in seen:
                seen.add(ammo_name)
                out.append((ammo_name, price))
    return out


def parse_ammo_page(content: str) -> list[dict]:
    """Ammo entries from the Ammo page headings (regular / special / custom)."""
    entries: list[dict] = []
    seen = set()
    top = None
    family = None
    for line in strip_comments(content).splitlines():
        hm = re.match(r"^\s*(={2,4})\s*(.+?)\s*\1\s*$", line)
        if not hm:
            continue
        level = len(hm.group(1))
        heading = clean_heading(hm.group(2))
        if not heading:
            continue
        if level == 2:
            top = heading
            family = None
            continue
        if top is None:
            continue
        top_l = top.lower()
        if top_l in ("regular ammo", "special ammo", "custom ammo"):
            if level == 3:
                entry = {
                    "name": heading,
                    "type": top_l.split()[0],
                    "family": None,
                }
                key = heading.casefold()
                if key not in seen:
                    seen.add(key)
                    entries.append(entry)
        elif "other custom ammo" in top_l:
            if level == 3:
                family = heading
            elif level == 4:
                entry = {
                    "name": heading,
                    "type": "custom",
                    "family": family,
                }
                key = (family or "").casefold() + "\x00" + heading.casefold()
                if key not in seen:
                    seen.add(key)
                    entries.append(entry)
    return entries


def category_subtype(categories: list[str], suffix: str) -> str | None:
    for cat in categories:
        words = cat.split()
        if len(words) < 2:
            continue
        if not any(w.startswith(suffix[:5]) for w in words[1:]):
            continue
        if words[0] in SUBTYPES:
            return words[0].lower()
    return None


# --------------------------------------------------------------------------
# build
# --------------------------------------------------------------------------

def build(client: WikiClient, limit: int | None = None) -> dict:
    warnings: list[dict] = []

    # licence (verify, but keep the canonical text even if the call fails)
    licence_url = LICENCE_FALLBACK_URL
    try:
        info = client.api({"action": "query", "meta": "siteinfo", "siprop": "rightsinfo"})
        rights = info.get("query", {}).get("rightsinfo", {})
        api_url = rights.get("url") or ""
        if "by-sa/4.0" in api_url:
            licence_url = api_url
        elif api_url:
            warnings.append({"title": "siteinfo", "reason": f"unexpected licence {api_url!r}"})
    except WikiError as exc:
        warnings.append({"title": "siteinfo", "reason": str(exc)})

    # game version from the main page "Current game version" box
    game_version = None
    try:
        main_pages = fetch_pages(client, ["Hunt: Showdown 1896 Wiki"])
        main_page = next(iter(main_pages.values()), None)
        main_content = page_content(main_page) if main_page else None
        if main_content:
            m = re.search(r"Current game version(.{0,2000})", main_content, re.S | re.I)
            if m:
                um = re.search(r"\{\{\s*Update\s*\|\s*([^}|]+)", m.group(1), re.I)
                if um:
                    game_version = clean_text(um.group(1))
    except WikiError as exc:
        warnings.append({"title": "main page", "reason": str(exc)})

    # melee weapon list from the Weapons page
    melee_titles: set[str] = set()
    try:
        wp = fetch_pages(client, ["Weapons"])
        weapons_page = next(iter(wp.values()), None)
        wc = page_content(weapons_page) if weapons_page else None
        if wc:
            mm = re.search(
                r"={3,4}\s*Melee Weapons\s*={3,4}(.*?)(?=\n==[^=]|\Z)", wc, re.S | re.I
            )
            if mm:
                melee_titles = set(re.findall(r"link=([^|\n]+)", mm.group(1)))
    except WikiError as exc:
        warnings.append({"title": "Weapons page", "reason": str(exc)})

    # gather titles per category
    titles_by_cat: dict[str, list[str]] = {}
    for key, cat in CATEGORIES.items():
        try:
            titles = fetch_category_titles(client, cat)
        except WikiError as exc:
            warnings.append({"title": f"Category:{cat}", "reason": str(exc)})
            titles = []
        if limit is not None:
            titles = titles[:limit]
        titles_by_cat[key] = titles

    all_titles: list[str] = []
    for key in ("weapon", "tool", "consumable", "trait"):
        all_titles.extend(titles_by_cat[key])

    print(f"fetching {len(all_titles)} pages ...", file=sys.stderr)
    pages = fetch_pages(client, all_titles)
    print("fetching page categories ...", file=sys.stderr)
    cats_by_title = fetch_page_categories(client, all_titles)

    items: list[dict] = []
    title_by_id: dict[str, str] = {}
    used_ids: set[str] = set()
    ammo_prices: dict[str, list[int]] = {}
    item_titles: dict[str, str] = {}

    for category in ("weapon", "tool", "consumable", "trait"):
        for title in titles_by_cat[category]:
            page = pages.get(title)
            content = page_content(page) if page else None
            if not page:
                warnings.append({"title": title, "reason": "page not returned by API"})
                continue
            if page.get("missing"):
                warnings.append({"title": title, "reason": "page missing"})
                continue
            if content is None:
                warnings.append({"title": title, "reason": "no wikitext"})
                continue
            if content.lstrip().upper().startswith("#REDIRECT"):
                warnings.append({"title": title, "reason": "redirect skipped"})
                continue

            params = find_infobox(content, INFOBOX[category])
            if params is None:
                warnings.append({"title": title, "reason": f"no {INFOBOX[category]}"})
                continue

            name = clean_text(get(params, "title")) or title.split("/")[-1]

            price = None
            raw_price = clean_text(get(params, "price"))
            if raw_price:
                price = parse_int(raw_price)
                if price is None and "scarc" not in raw_price.lower():
                    warnings.append({"title": title, "reason": f"unparsed price {raw_price!r}"})

            slot = None
            if category == "weapon":
                raw_size = clean_text(get(params, "size"))
                slot = parse_int(raw_size) if raw_size else None

            ammo_type = clean_text(get(params, "ammo type"))
            custom_ammo: list[str] = []
            if category in ("weapon", "tool"):
                for ammo_name, ammo_price in parse_ammo_types_section(content):
                    if ammo_name.casefold() != ammo_type.casefold():
                        custom_ammo.append(ammo_name)
                    if ammo_price is not None:
                        ammo_prices.setdefault(ammo_name, []).append(ammo_price)

            ammo_list: list[str] = []
            if ammo_type:
                ammo_list.append(ammo_type)
            for a in custom_ammo:
                if a not in ammo_list:
                    ammo_list.append(a)

            trait_cost = None
            if category == "trait":
                raw_cost = clean_text(get(params, "cost"))
                if raw_cost:
                    trait_cost = parse_int(raw_cost)
                # Sealed Cost is paid in pledge marks, not upgrade points.

            item_type = None
            if category == "weapon":
                item_type = infer_weapon_type(
                    name, description_text(content), ammo_type, melee_titles, title
                )
                if item_type is None:
                    warnings.append({"title": title, "reason": "weapon type not inferred"})
            elif category == "tool":
                item_type = category_subtype(cats_by_title.get(title, []), "Tools")
                if item_type is None:
                    warnings.append({"title": title, "reason": "tool subtype not found"})
            elif category == "consumable":
                item_type = category_subtype(cats_by_title.get(title, []), "Consumables")
                if item_type is None:
                    warnings.append({"title": title, "reason": "consumable subtype not found"})
            elif category == "trait":
                item_type = clean_text(get(params, "category")).lower() or None

            base_title = None
            if category == "weapon" and title.count("/") >= 2:
                base_title = title.rsplit("/", 1)[0]  # resolved to an id later

            rev_id, rev_time = page_revision(page)
            slug_base = title.split("/", 1)[1] if "/" in title else title
            slug = slugify(slug_base)
            candidate = slug
            n = 2
            while candidate in used_ids:
                candidate = f"{slug}-{n}"
                n += 1
            used_ids.add(candidate)

            item = {
                "id": candidate,
                "name": name,
                "category": category,
                "type": item_type,
                "slot": slot,
                "price": price,
                "base": None,
                "ammo": ammo_list,
                "trait_cost": trait_cost,
                "wiki_url": WIKI_BASE + urllib.parse.quote(title.replace(" ", "_")),
                "revision_id": rev_id,
                "revision_time": rev_time,
            }
            items.append(item)
            title_by_id[candidate] = title
            item_titles[candidate] = title
            if base_title:
                item["_base_title"] = base_title

    # resolve variant base titles -> ids (fall back to the family root)
    id_by_title = {title: item_id for item_id, title in item_titles.items()}
    for item in items:
        base_title = item.pop("_base_title", None)
        if not base_title:
            continue
        parent_id = id_by_title.get(base_title)
        if parent_id is None:
            root = "/".join(base_title.split("/")[:2])
            parent_id = id_by_title.get(root)
        item["base"] = parent_id

    # ---- ammo page: ammo types and their observed prices ----
    ammo_items: list[dict] = []
    try:
        ammo_pages = fetch_pages(client, ["Ammo"])
        ammo_page = next(iter(ammo_pages.values()), None)
        ammo_content = page_content(ammo_page) if ammo_page else None
    except WikiError as exc:
        warnings.append({"title": "Ammo page", "reason": str(exc)})
        ammo_page = None
        ammo_content = None

    if ammo_content:
        rev_id, rev_time = page_revision(ammo_page)
        for entry in parse_ammo_page(ammo_content):
            name = entry["name"]
            prices = ammo_prices.get(name, [])
            if not prices:
                # try a tolerant lookup (case, plural "Shells")
                low = name.casefold()
                for key, values in ammo_prices.items():
                    if key.casefold() == low:
                        prices = values
                        break
            price = None
            if prices and len(set(prices)) == 1:
                # shared ammo prices differ by ammo class; keep only
                # prices that are unambiguous across all weapon pages
                price = prices[0]
            slug = "ammo-" + slugify(name)
            candidate = slug
            n = 2
            while candidate in used_ids:
                candidate = f"{slug}-{n}"
                n += 1
            used_ids.add(candidate)
            item = {
                "id": candidate,
                "name": name,
                "category": "ammo",
                "type": entry["type"],
                "slot": None,
                "price": price,
                "base": None,
                "ammo": [],
                "trait_cost": None,
                "wiki_url": WIKI_BASE + "Ammo",
                "revision_id": rev_id,
                "revision_time": rev_time,
            }
            ammo_items.append(item)
            if entry.get("family"):
                item["_family"] = entry["family"]

    # used_by for the ammo index
    ammo_lookup: dict[str, str] = {}
    for item in ammo_items:
        ammo_lookup[item["name"].casefold()] = item["id"]

    def match_ammo(name: str) -> str | None:
        low = re.sub(r"\s+", " ", name).strip().casefold()
        candidates = [low]
        if not low.endswith(" ammo"):
            candidates.append(low + " ammo")
        if low in ("shell", "shells"):
            candidates.append("shells")
        if low.endswith("s"):
            candidates.append(low[:-1])
        else:
            candidates.append(low + "s")
        for cand in candidates:
            if cand in ammo_lookup:
                return ammo_lookup[cand]
        return None

    used_by: dict[str, list[str]] = {item["id"]: [] for item in ammo_items}
    for item in items:
        if item["category"] not in ("weapon", "tool"):
            continue
        for ammo_name in item["ammo"]:
            ammo_id = match_ammo(ammo_name)
            if ammo_id and item["id"] not in used_by[ammo_id]:
                used_by[ammo_id].append(item["id"])

    ammo_index = []
    for item in sorted(ammo_items, key=lambda i: i["name"].casefold()):
        entry = {
            "id": item["id"],
            "name": item["name"],
            "type": item["type"],
            "price": item["price"],
            "used_by": sorted(used_by.get(item["id"], [])),
        }
        if item.get("_family"):
            entry["family"] = item["_family"]
        ammo_index.append(entry)

    for item in ammo_items:
        item.pop("_family", None)

    # merge and sort items
    items.extend(ammo_items)
    items.sort(key=lambda i: (CAT_ORDER.index(i["category"]), i["name"].casefold()))

    # warnings sorted by title
    warnings.sort(key=lambda w: (w["title"].casefold(), w["reason"]))

    data = {
        "source": "huntshowdown.wiki.gg",
        "licence": "CC BY-SA 4.0",
        "licence_url": licence_url,
        "attribution": ATTRIBUTION,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "game_version": game_version,
        "items": items,
        "ammo": ammo_index,
        "warnings": warnings,
    }
    return data


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------

def write_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def price_changes(old_path: Path, data: dict) -> dict:
    """Prices that differ from the previous items.json (new items and removed ones too).

    When a refresh finds no change, the last recorded set is kept so the app can keep showing
    "prices changed in patch X" until the next real change."""
    try:
        old = json.loads(old_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"since": None, "items": []}
    before = {i["id"]: i for i in old.get("items", []) if i.get("category") in ("weapon", "tool", "consumable")}
    now = {i["id"]: i for i in data["items"] if i.get("category") in ("weapon", "tool", "consumable")}
    changes = []
    for iid, item in now.items():
        prev = before.get(iid)
        if prev is None:
            changes.append({"id": iid, "name": item["name"], "old": None, "new": item["price"]})
        elif prev.get("price") != item.get("price"):
            changes.append({"id": iid, "name": item["name"], "old": prev.get("price"), "new": item["price"]})
    for iid, prev in before.items():
        if iid not in now:
            changes.append({"id": iid, "name": prev["name"], "old": prev.get("price"), "new": None})
    if not changes:
        return old.get("price_changes") or {"since": None, "items": []}
    return {"since": old.get("game_version") or old.get("fetched_at"), "detected_at": data.get("fetched_at"),
            "items": sorted(changes, key=lambda c: c["name"])}


def print_stats(data: dict) -> None:
    items = data["items"]
    by_cat: dict[str, list[dict]] = {c: [] for c in CAT_ORDER}
    for item in items:
        by_cat.setdefault(item["category"], []).append(item)
    variants = [i for i in by_cat["weapon"] if i["base"]]
    no_price = {c: [i for i in by_cat[c] if i["price"] is None] for c in CAT_ORDER}
    no_cost = [i for i in by_cat["trait"] if i["trait_cost"] is None]
    no_type = [i for i in items if i["type"] is None]

    print(f"source: {data['source']}  licence: {data['licence']} ({data['licence_url']})")
    print(f"game_version: {data['game_version']}   fetched_at: {data['fetched_at']}")
    print(f"total items: {len(items)}")
    for cat in CAT_ORDER:
        cat_items = by_cat[cat]
        extra = ""
        if cat == "weapon":
            extra = f" ({len(variants)} variants)"
        print(f"  {cat:10s} {len(cat_items):4d}{extra}")
        print(f"    without price: {len(no_price[cat])}")
    print(f"traits without upgrade-point cost: {len(no_cost)}")
    print(f"items without an inferred type: {len(no_type)}")
    print(f"warnings: {len(data['warnings'])}")
    print(f"ammo index entries: {len(data['ammo'])}")
    for item in items:
        if item["name"] == "Mosin-Nagant Avtomat":
            print(f"sanity check: Mosin-Nagant Avtomat price = {item['price']}, slot = {item['slot']}, base = {item['base']}")


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true",
                        help="ignore the API response cache (still records new responses)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help=f"output path (default: {DEFAULT_OUT})")
    parser.add_argument("--limit", type=int, default=None,
                        help="dev limit: parse at most N pages per category")
    parser.add_argument("--stats", action="store_true",
                        help="print counts per category and missing prices")
    args = parser.parse_args(argv)

    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be positive")

    client = WikiClient(CACHE_DIR, refresh=args.refresh)
    print(f"calling {WIKI_API} (cache: {CACHE_DIR}) ...", file=sys.stderr)
    try:
        data = build(client, limit=args.limit)
    except WikiError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    data["price_changes"] = price_changes(args.out, data)
    write_atomic(args.out, data)
    if data["price_changes"]["items"]:
        print(f"price changes since {data['price_changes']['since']}: {len(data['price_changes']['items'])}")
    print(f"wrote {args.out} ({args.out.stat().st_size:,} bytes, "
          f"{len(data['items'])} items, {client.requests} network requests)")
    if args.stats:
        print_stats(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
