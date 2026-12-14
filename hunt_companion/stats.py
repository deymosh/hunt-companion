"""Stats aggregations over the match list the app builds (`App.match_stats`): each value names its
source and coverage, because the sources start on different dates: Game.log covers every match,
NVIDIA clips start with clip capture and summary screens start with summary reading.

Pure functions over plain dicts (the JSON form of a match plus `minutes`, `kills`, `deaths` and
`summary`), so they are testable without Game.log or clips."""
from __future__ import annotations

from datetime import datetime, timedelta

NIGHT_START_H = 6  # a "night" runs 06:00 to 06:00, so a session past midnight stays one session
# Finished matches in the rolling extraction rate. Measured on 33 nights (542 matches): a night
# holds 4 to 32 matches (median 14), so one night alone swings the rate by +-13 points (binomial
# standard error at 36 %). 30 matches is about two nights and +-9 points: see docs/internals.md.
EXTRACT_WINDOW = 30
# Summary values the Stats tab averages, in display order. "xp" is the summary's total XP
# (xp_total, else the bloodline row alone, see summary_value).
SUMMARY_KEYS = ("dollars", "xp", "bounty", "monsters", "blood_bonds", "judgment_marks", "battle_pass")
OUTCOMES = ("extracted", "died")


def night_of(start: datetime) -> str:
    return (start - timedelta(hours=NIGHT_START_H)).date().isoformat()


def played(matches: list[dict]) -> list[dict]:
    """Matches you played: failed joins (kind "aborted") are listed in the app but never counted."""
    return [m for m in matches if m.get("kind") != "aborted"]


def summary_value(read: dict | None, key: str) -> int | None:
    """One value from a read summary screen. XP is the total row when it was read, else the
    bloodline XP row, the same choice the match list shows."""
    if not read:
        return None
    for k in (("xp_total", "xp") if key == "xp" else (key,)):
        v = read.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v
    return None


def _avg(total: float, n: int) -> float | None:
    return round(total / n, 1) if n else None


def summary_stats(matches: list[dict]) -> dict:
    """Per summary value: how many matches read it, since when, total, mean per match, per hour
    of those matches, the mean when you extracted and when you died, and the best match.
    A value counts only matches whose summary read it: rows read later (Judgment Marks) have
    their own, shorter coverage."""
    out: dict[str, dict] = {}
    for key in SUMMARY_KEYS:
        n = 0
        total = 0.0
        timed_total = 0.0
        minutes = 0.0
        since: str | None = None
        by_outcome = {o: [0, 0.0] for o in OUTCOMES}
        best: dict | None = None
        for m in played(matches):
            v = summary_value(m.get("summary"), key)
            if v is None:
                continue
            n += 1
            total += v
            if since is None or m["start"] < since:
                since = m["start"]
            if m.get("minutes"):
                timed_total += v
                minutes += m["minutes"]
            if m.get("outcome") in by_outcome:
                by_outcome[m["outcome"]][0] += 1
                by_outcome[m["outcome"]][1] += v
            if v > 0 and (best is None or v > best["value"]):
                best = {"value": v, "id": m.get("id"), "start": m["start"], "map_name": m.get("map_name")}
        out[key] = {
            "n": n,
            "since": since,
            "total": total,
            "per_match": _avg(total, n),
            "per_hour": round(timed_total / (minutes / 60), 1) if minutes else None,
            "by_outcome": {o: {"n": c, "per_match": _avg(t, c)} for o, (c, t) in by_outcome.items()},
            "best": best,
        }
    return out


def map_summary(matches: list[dict], keys: tuple[str, ...] = ("dollars", "xp")) -> dict:
    """Mean summary values per map: {map_name: {key: {"n", "per_match"}}}."""
    out: dict[str, dict] = {}
    for m in played(matches):
        for key in keys:
            v = summary_value(m.get("summary"), key)
            if v is None:
                continue
            e = out.setdefault(m.get("map_name") or "Unknown", {}).setdefault(key, {"n": 0, "total": 0.0})
            e["n"] += 1
            e["total"] += v
    for per_map in out.values():
        for e in per_map.values():
            e["per_match"] = _avg(e.pop("total"), e["n"])
    return out


def clip_window_kd(matches: list[dict], since: str | None) -> dict:
    """Kills and deaths per map over the matches that started once clip capture had begun.
    Deaths come only from clips, so a K/D over older matches would divide recent kills by
    nothing. Returns {"since", "maps": {map_name: {matches, kills, deaths}}, "all": {...}}."""
    maps: dict[str, dict] = {}
    total = {"matches": 0, "kills": 0, "deaths": 0}
    if since:
        for m in played(matches):
            if m["start"] < since:
                continue
            e = maps.setdefault(m.get("map_name") or "Unknown", {"matches": 0, "kills": 0, "deaths": 0})
            for d in (e, total):
                d["matches"] += 1
                d["kills"] += m.get("kills") or 0
                d["deaths"] += m.get("deaths") or 0
    return {"since": since, "maps": maps, "all": total}


def extraction_trend(matches: list[dict], window: int = EXTRACT_WINDOW) -> list[dict]:
    """Per night, the extraction rate over the last `window` finished matches up to that night's
    last one (rolling), next to the night's own rate. Matches with no known result stay out, as
    in the extraction rate everywhere else."""
    done = sorted((m for m in played(matches) if m.get("outcome") in OUTCOMES), key=lambda m: m["start"])
    nights: dict[str, dict] = {}
    recent: list[bool] = []
    window = max(1, window)
    for m in done:
        ext = m["outcome"] == "extracted"
        recent.append(ext)
        if len(recent) > window:
            recent.pop(0)
        night = nights.setdefault(night_of(datetime.fromisoformat(m["start"])),
                                  {"night": night_of(datetime.fromisoformat(m["start"])), "n": 0, "extracted": 0})
        night["n"] += 1
        night["extracted"] += ext
        night["rolling"] = round(100 * sum(recent) / len(recent), 1)
        night["rolling_n"] = len(recent)
    for night in nights.values():
        night["rate"] = round(100 * night["extracted"] / night["n"], 1)
    return sorted(nights.values(), key=lambda n: n["night"])


def coverage(matches: list[dict], clips_since: str | None) -> dict:
    """Where each source starts: Game.log (every played match), clips, summary screens."""
    p = played(matches)
    read = [m for m in p if m.get("summary")]
    return {
        "gamelog_since": min((m["start"] for m in p), default=None),
        "gamelog_matches": len(p),
        "clips_since": clips_since,
        "clip_matches": sum(1 for m in p if clips_since and m["start"] >= clips_since),
        "summary_since": min((m["start"] for m in read), default=None),
        "summary_matches": len(read),
    }
