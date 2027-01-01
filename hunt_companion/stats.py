"""Stats aggregations over the match list the app builds (`App.match_stats`): each value names its
source and coverage, because the sources start on different dates: Game.log covers every match,
NVIDIA clips start with clip capture and summary screens start with summary reading.

Pure functions over plain dicts (the JSON form of a match plus `minutes`, `kills`, `deaths` and
`summary`), so they are testable without Game.log or clips."""
from __future__ import annotations

from datetime import datetime, timedelta
from statistics import median

from hunt_companion.gamelog import NOT_PLAYED

NIGHT_START_H = 6  # a "night" runs 06:00 to 06:00, so a session past midnight stays one session
# Finished matches in the rolling extraction rate. Measured on 33 nights (542 matches): a night
# holds 4 to 32 matches (median 14), so one night alone swings the rate by +-13 points (binomial
# standard error at 36 %). 30 matches is about two nights and +-9 points: see docs/internals.md.
EXTRACT_WINDOW = 30
# Summary values the Stats tab averages, in display order. "xp" is the summary's total XP
# (xp_total, else the bloodline row alone, see summary_value).
SUMMARY_KEYS = ("dollars", "xp", "bounty", "monsters", "blood_bonds", "judgment_marks", "battle_pass")
OUTCOMES = ("extracted", "died")
# Waits an hour of the day needs before its median is shown: on 971 waits the 04:00 hour (30 of them)
# is steady, while the hours with 1 to 4 waits are one odd night each.
WAIT_MIN_N = 10
# Bounty on the summary screen that means you carried a token out. On 142 Bounty Hunt summaries a death
# never showed more than 275 (clues and cash), and extractions with a token started at 358.
BOUNTY_CARRIED = 300


def night_of(start: datetime) -> str:
    return (start - timedelta(hours=NIGHT_START_H)).date().isoformat()


def played(matches: list[dict]) -> list[dict]:
    """Matches you played: failed joins and the shooting range are listed in the app, never counted."""
    return [m for m in matches if m.get("kind") not in NOT_PLAYED]


def mark_captured(matches: list[dict]) -> None:
    """Set each match's "captured": were clips being saved that night? A night without a single clip is
    one with the watcher or NVIDIA Highlights off, so its 0 kills and 0 deaths mean "unknown"."""
    nights = {night_of(datetime.fromisoformat(m["start"])) for m in matches if m.get("has_clips")}
    for m in matches:
        m["captured"] = night_of(datetime.fromisoformat(m["start"])) in nights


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
    """Kills and deaths per map over the captured matches (mark_captured) since clip capture began.
    Deaths come only from clips, so a K/D over older matches would divide recent kills by
    nothing. Returns {"since", "maps": {map_name: {matches, kills, deaths}}, "all": {...}}."""
    maps: dict[str, dict] = {}
    total = {"matches": 0, "kills": 0, "deaths": 0}
    if since:
        for m in played(matches):
            if m["start"] < since or not m.get("captured", True):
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


def wait_stats(matches: list[dict]) -> dict:
    """The wait before a match (gamelog.Wait), in seconds: the median, the slowest tenth, the median
    of the last EXTRACT_WINDOW matches, the time it took in all against the match time of the same
    matches, and the median per local hour. Medians, because one long wait (12 min, measured) would
    move a mean. An hour with fewer than WAIT_MIN_N waits keeps its count but gets no median."""
    got = sorted((m for m in played(matches) if m.get("wait") is not None), key=lambda m: m["start"])
    hours: list[list[int]] = [[] for _ in range(24)]
    for m in got:
        hours[datetime.fromisoformat(m["start"]).hour].append(m["wait"])
    by_hour = [{"hour": h, "n": len(w), "median": round(median(w)) if len(w) >= WAIT_MIN_N else None}
               for h, w in enumerate(hours)]
    known = [h for h in by_hour if h["median"] is not None]
    waits = sorted(m["wait"] for m in got)
    return {
        "n": len(got),
        "since": got[0]["start"] if got else None,
        "median": round(median(waits)) if waits else None,
        "p90": waits[int(0.9 * (len(waits) - 1))] if waits else None,
        "recent": round(median(m["wait"] for m in got[-EXTRACT_WINDOW:])) if got else None,
        "recent_n": min(len(got), EXTRACT_WINDOW),
        "total": sum(waits),
        "played": round(60 * sum(m.get("minutes") or 0 for m in got)),
        "by_hour": by_hour,
        "quickest": min(known, key=lambda h: h["median"]) if len(known) > 1 else None,
        "slowest": max(known, key=lambda h: h["median"]) if len(known) > 1 else None,
    }


def by_mode(matches: list[dict]) -> list[dict]:
    """The matches with a known mode, named after it instead of their map: what map_summary and
    clip_window_kd count per map, they count per mode on this list."""
    return [{**m, "map_name": m["mode"]} for m in matches if m.get("mode")]


def mode_stats(matches: list[dict]) -> dict:
    """{mode: {matches, minutes (in all), extracted, died}} for the modes in gamelog.MODES. Matches
    with no known mode stay out."""
    out: dict[str, dict] = {}
    for m in played(matches):
        if not m.get("mode"):
            continue
        e = out.setdefault(m["mode"], {"matches": 0, "minutes": 0.0, "extracted": 0, "died": 0})
        e["matches"] += 1
        e["minutes"] = round(e["minutes"] + (m.get("minutes") or 0), 1)
        if m.get("outcome") in OUTCOMES:
            e[m["outcome"]] += 1
    return out


def records(matches: list[dict]) -> dict:
    """Your best (and worst) so far. A record held by one match is {"value", "id", "start",
    "map_name"}; on a tie the first match to set it keeps it. None = nothing to show yet.
      kills      most hunters killed in a match
      quickest   fewest minutes to an extraction that carried a bounty (BOUNTY_CARRIED, so only
                 matches whose summary was read), Bounty Hunt only: a Clash is always short
      longest    most minutes in a match
      wait       longest wait for a match, in seconds
      run        most extractions in a row, over matches with a known result
      untouched  extractions without a single death screen, of all extractions
      night      most matches in one night, with its minutes"""
    p = sorted(played(matches), key=lambda m: m["start"])

    def best(pool: list[dict], key: str, low: bool = False) -> dict | None:
        pool = [m for m in pool if m.get(key)]
        if not pool:
            return None
        top = min(pool, key=lambda m: m[key]) if low else max(pool, key=lambda m: m[key])
        return {"value": top[key], "id": top.get("id"), "start": top["start"], "map_name": top.get("map_name")}

    run: list[dict] = []
    top_run: list[dict] = []
    for m in p:
        if m.get("outcome") not in OUTCOMES:
            continue
        run = [*run, m] if m["outcome"] == "extracted" else []
        if len(run) > len(top_run):
            top_run = run
    out = [m for m in p if m.get("outcome") == "extracted"]
    nights: dict[str, dict] = {}
    for m in p:
        key = night_of(datetime.fromisoformat(m["start"]))
        n = nights.setdefault(key, {"night": key, "value": 0, "minutes": 0.0})
        n["value"] += 1
        n["minutes"] += m.get("minutes") or 0
    night = max(nights.values(), key=lambda n: n["value"]) if nights else None
    return {
        "kills": best(p, "kills"),
        "quickest": best([m for m in out if m.get("mode") == "hunt"
                          and (summary_value(m.get("summary"), "bounty") or 0) >= BOUNTY_CARRIED], "minutes", low=True),
        "longest": best(p, "minutes"),
        "wait": best(p, "wait"),
        "run": {"value": len(top_run), "start": top_run[0]["start"], "end": top_run[-1]["start"]} if top_run else None,
        "untouched": {"value": sum(not m.get("death_screens") for m in out), "of": len(out)} if out else None,
        "night": {**night, "minutes": round(night["minutes"], 1)} if night else None,
    }


def coverage(matches: list[dict], clips_since: str | None) -> dict:
    """Where each source starts: Game.log (every played match), clips, summary screens."""
    p = played(matches)
    read = [m for m in p if m.get("summary")]
    clipped = [m for m in p if clips_since and m["start"] >= clips_since and m.get("captured", True)]
    return {
        "gamelog_since": min((m["start"] for m in p), default=None),
        "gamelog_matches": len(p),
        "clips_since": clips_since,
        "clips_until": max((m["start"] for m in clipped), default=None),
        "clip_matches": len(clipped),
        "summary_since": min((m["start"] for m in read), default=None),
        "summary_matches": len(read),
    }
