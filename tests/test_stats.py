"""Stats aggregations over synthetic match dicts: night boundaries, totals, per-hour means,
outcome splits, rolling extraction rates and source coverage."""
from datetime import datetime

import pytest

from hunt_companion import stats


def m(start: str, **kw) -> dict:
    """A match in the JSON shape `App.match_stats` builds, with sensible defaults."""
    match = {
        "id": start.replace("-", "").replace(":", "").replace("T", "_"),
        "start": start,
        "end": start,
        "map_name": "Lawson Delta",
        "kind": "normal",
        "outcome": "extracted",
        "minutes": 10.0,
        "kills": 0,
        "deaths": 0,
        "summary": None,
    }
    match.update(kw)
    return match


# ---- night_of -----------------------------------------------------------------------------------
@pytest.mark.parametrize("hour, minute, night", [
    (5, 59, "2026-12-10"),  # before 06:00 belongs to the previous date
    (6, 0, "2026-12-11"),   # 06:00 starts the same date
    (0, 0, "2026-12-10"),   # after midnight still the previous night
    (23, 59, "2026-12-11"),
])
def test_night_of_splits_at_six(hour, minute, night):
    assert stats.night_of(datetime(2026, 12, 11, hour, minute)) == night


# ---- played -------------------------------------------------------------------------------------
def test_played_drops_failed_joins_and_the_range():
    matches = [
        m("2026-12-10T20:00:00", kind="normal"),
        m("2026-12-10T21:00:00", kind="short"),
        m("2026-12-10T22:00:00", kind="open"),
        m("2026-12-10T23:00:00", kind="aborted"),
        m("2026-12-10T23:30:00", kind="range"),
    ]
    assert [x["kind"] for x in stats.played(matches)] == ["normal", "short", "open"]


# ---- summary_value ------------------------------------------------------------------------------
def test_summary_value_xp_prefers_xp_total():
    assert stats.summary_value({"xp": 1000, "xp_total": 5000}, "xp") == 5000


def test_summary_value_xp_falls_back_to_bloodline_row():
    assert stats.summary_value({"xp": 1000}, "xp") == 1000


def test_summary_value_xp_falls_back_when_total_is_not_a_number():
    assert stats.summary_value({"xp_total": None, "xp": 1000}, "xp") == 1000


def test_summary_value_missing_summary_is_none():
    assert stats.summary_value(None, "dollars") is None


def test_summary_value_rejects_bools_strings_and_missing_keys():
    assert stats.summary_value({"dollars": True}, "dollars") is None
    assert stats.summary_value({"dollars": False}, "dollars") is None
    assert stats.summary_value({"dollars": "150"}, "dollars") is None
    assert stats.summary_value({}, "dollars") is None


def test_summary_value_accepts_floats():
    assert stats.summary_value({"dollars": 12.5}, "dollars") == 12.5


# ---- summary_stats ------------------------------------------------------------------------------
def summary_matches() -> list[dict]:
    return [
        m("2026-12-01T20:00:00", outcome="extracted", minutes=10.0,
          summary={"dollars": 200, "xp": 3000}),
        m("2026-12-02T20:00:00", outcome="died", minutes=30.0,
          summary={"dollars": 100, "xp": 1000}),
        m("2026-12-03T20:00:00", outcome="extracted", minutes=None,
          summary={"dollars": 0, "xp": 500}),
        m("2026-12-04T20:00:00", outcome="died", kind="aborted", minutes=10.0,
          summary={"dollars": 999, "xp": 999}),
        m("2026-12-05T20:00:00", outcome=None, minutes=20.0, summary={"dollars": 300}),
    ]


def test_summary_stats_counts_only_matches_that_read_the_key():
    out = stats.summary_stats(summary_matches())
    dollars, xp = out["dollars"], out["xp"]
    assert (dollars["n"], dollars["total"], dollars["per_match"]) == (4, 600, 150.0)
    assert (xp["n"], xp["total"], xp["per_match"]) == (3, 4500, 1500.0)


def test_summary_stats_ignores_aborted_matches():
    out = stats.summary_stats(summary_matches())
    assert out["dollars"]["total"] == 600  # the aborted match's 999 is not in it
    assert out["dollars"]["n"] == 4


def test_summary_stats_since_is_the_earliest_start():
    matches = [
        m("2026-12-03T20:00:00", summary={"dollars": 10}),
        m("2026-12-01T20:00:00", summary={"dollars": 20}),
    ]
    assert stats.summary_stats(matches)["dollars"]["since"] == "2026-12-01T20:00:00"


def test_summary_stats_per_hour_uses_only_matches_with_minutes():
    matches = [
        m("2026-12-01T20:00:00", minutes=10.0, summary={"dollars": 100}),
        m("2026-12-02T20:00:00", minutes=None, summary={"dollars": 200}),
    ]
    dollars = stats.summary_stats(matches)["dollars"]
    # the untimed match counts in the mean over matches but not in the hourly rate
    assert (dollars["n"], dollars["total"], dollars["per_match"]) == (2, 300, 150.0)
    assert dollars["per_hour"] == 600.0  # 100 per 10 minutes


def test_summary_stats_by_outcome_splits_extracted_and_died():
    matches = [
        m("2026-12-01T20:00:00", outcome="extracted", summary={"dollars": 100}),
        m("2026-12-02T20:00:00", outcome="extracted", summary={"dollars": 300}),
        m("2026-12-03T20:00:00", outcome="died", summary={"dollars": 50}),
        m("2026-12-04T20:00:00", outcome=None, summary={"dollars": 999}),
    ]
    dollars = stats.summary_stats(matches)["dollars"]
    assert dollars["n"] == 4
    assert dollars["by_outcome"]["extracted"] == {"n": 2, "per_match": 200.0}
    assert dollars["by_outcome"]["died"] == {"n": 1, "per_match": 50.0}


def test_summary_stats_best_is_the_highest_positive_value_with_its_id():
    matches = summary_matches()
    best = stats.summary_stats(matches)["dollars"]["best"]
    assert best["value"] == 300  # the aborted 999 stays out
    assert best["id"] == matches[4]["id"]
    assert best["start"] == "2026-12-05T20:00:00"
    assert best["map_name"] == "Lawson Delta"


def test_summary_stats_all_zero_values_have_no_best():
    matches = [
        m("2026-12-01T20:00:00", summary={"dollars": 0}),
        m("2026-12-02T20:00:00", summary={"dollars": 0}),
    ]
    dollars = stats.summary_stats(matches)["dollars"]
    assert (dollars["n"], dollars["per_match"]) == (2, 0.0)
    assert dollars["best"] is None


def test_summary_stats_key_nobody_read_is_empty():
    out = stats.summary_stats([m("2026-12-01T20:00:00", summary={"dollars": 5})])["bounty"]
    assert out["n"] == 0
    assert out["since"] is None
    assert out["per_match"] is None
    assert out["per_hour"] is None
    assert out["best"] is None
    assert out["by_outcome"] == {"extracted": {"n": 0, "per_match": None},
                                 "died": {"n": 0, "per_match": None}}


def test_summary_stats_without_summaries_reads_nothing():
    out = stats.summary_stats([m("2026-12-01T20:00:00"), m("2026-12-02T20:00:00")])
    assert out["dollars"]["n"] == 0
    assert out["dollars"]["per_match"] is None


# ---- map_summary --------------------------------------------------------------------------------
def test_map_summary_means_per_map():
    matches = [
        m("2026-12-01T20:00:00", map_name="Lawson Delta", summary={"dollars": 200, "xp": 3000}),
        m("2026-12-02T20:00:00", map_name="Lawson Delta", summary={"dollars": 100, "xp": 1000}),
        m("2026-12-03T20:00:00", map_name="Stillwater Bayou", summary={"dollars": 300, "xp": 2000}),
        m("2026-12-04T20:00:00", map_name="Stillwater Bayou", kind="aborted",
          summary={"dollars": 500, "xp": 5000}),
        m("2026-12-05T20:00:00", map_name=None, summary={"dollars": 50}),
    ]
    out = stats.map_summary(matches)
    assert out["Lawson Delta"] == {"dollars": {"n": 2, "per_match": 150.0},
                                   "xp": {"n": 2, "per_match": 2000.0}}
    assert out["Stillwater Bayou"] == {"dollars": {"n": 1, "per_match": 300.0},
                                       "xp": {"n": 1, "per_match": 2000.0}}
    assert out["Unknown"] == {"dollars": {"n": 1, "per_match": 50.0}}  # no xp read there


def test_map_summary_keys_argument_limits_the_values():
    matches = [m("2026-12-01T20:00:00", summary={"dollars": 100, "xp": 1000})]
    assert stats.map_summary(matches, keys=("xp",)) == {
        "Lawson Delta": {"xp": {"n": 1, "per_match": 1000.0}}}


# ---- clip_window_kd -----------------------------------------------------------------------------
def test_clip_window_kd_counts_only_matches_after_since():
    matches = [
        m("2026-12-09T20:00:00", kills=1, deaths=0),
        m("2026-12-10T20:00:00", kills=2, deaths=1),
        m("2026-12-11T20:00:00", kills=3, deaths=2, kind="aborted"),
        m("2026-12-12T00:00:00", kills=None, deaths=None),
    ]
    out = stats.clip_window_kd(matches, "2026-12-10")
    assert out["since"] == "2026-12-10"
    assert out["all"] == {"matches": 2, "kills": 2, "deaths": 1}
    assert out["maps"]["Lawson Delta"] == {"matches": 2, "kills": 2, "deaths": 1}


def test_clip_window_kd_groups_per_map():
    matches = [
        m("2026-12-11T20:00:00", map_name="Lawson Delta", kills=2, deaths=1),
        m("2026-12-11T21:00:00", map_name="Stillwater Bayou", kills=0, deaths=2),
        m("2026-12-11T22:00:00", map_name=None, kills=1, deaths=0),
    ]
    out = stats.clip_window_kd(matches, "2026-12-11")
    assert out["maps"]["Lawson Delta"] == {"matches": 1, "kills": 2, "deaths": 1}
    assert out["maps"]["Stillwater Bayou"] == {"matches": 1, "kills": 0, "deaths": 2}
    assert out["maps"]["Unknown"] == {"matches": 1, "kills": 1, "deaths": 0}
    assert out["all"] == {"matches": 3, "kills": 3, "deaths": 3}


def test_clip_window_kd_without_since_is_empty():
    matches = [m("2026-12-11T20:00:00", kills=2, deaths=1)]
    assert stats.clip_window_kd(matches, None) == {
        "since": None, "maps": {}, "all": {"matches": 0, "kills": 0, "deaths": 0}}


# ---- extraction_trend ---------------------------------------------------------------------------
def test_extraction_trend_rolls_over_window_across_nights():
    matches = [  # shuffled: the result must be chronological by night
        m("2026-12-12T21:00:00", outcome="extracted"),
        m("2026-12-10T20:00:00", outcome="extracted"),
        m("2026-12-11T20:00:00", outcome="died"),
        m("2026-12-10T22:00:00", outcome="extracted"),
        m("2026-12-12T20:00:00", outcome="extracted"),
        m("2026-12-10T21:00:00", outcome="died"),
        m("2026-12-12T22:00:00", outcome=None),
    ]
    a, b, c = stats.extraction_trend(matches, window=3)
    assert [a["night"], b["night"], c["night"]] == ["2026-12-10", "2026-12-11", "2026-12-12"]
    assert (a["n"], a["extracted"], a["rate"], a["rolling"], a["rolling_n"]) == (3, 2, 66.7, 66.7, 3)
    # night B slides the window on: [ext, died, ext] -> [died, ext, died]
    assert (b["n"], b["extracted"], b["rate"], b["rolling"], b["rolling_n"]) == (1, 0, 0.0, 33.3, 3)
    # night C ends on [died, ext, ext] after two matches of the night
    assert (c["n"], c["extracted"], c["rate"], c["rolling"], c["rolling_n"]) == (2, 2, 100.0, 66.7, 3)


def test_extraction_trend_nights_start_at_six():
    matches = [
        m("2026-12-11T05:59:00", outcome="extracted"),
        m("2026-12-11T06:00:00", outcome="died"),
    ]
    trend = stats.extraction_trend(matches)
    assert [n["night"] for n in trend] == ["2026-12-10", "2026-12-11"]
    assert [n["rate"] for n in trend] == [100.0, 0.0]


def test_extraction_trend_excludes_unknown_outcomes_and_aborted_matches():
    matches = [
        m("2026-12-10T20:00:00", outcome=None),
        m("2026-12-10T21:00:00", outcome="unknown"),
        m("2026-12-10T22:00:00", outcome="extracted", kind="aborted"),
        m("2026-12-10T23:00:00", outcome="extracted"),
    ]
    trend = stats.extraction_trend(matches)
    assert len(trend) == 1
    assert (trend[0]["n"], trend[0]["rate"], trend[0]["rolling_n"]) == (1, 100.0, 1)


# ---- coverage -----------------------------------------------------------------------------------
def coverage_matches() -> list[dict]:
    return [
        m("2026-12-11T20:00:00", summary={"dollars": 1}),
        m("2026-12-10T20:00:00", summary={"dollars": 2}),
        m("2026-12-12T20:00:00", summary=None),
        m("2026-12-09T20:00:00", kind="aborted", summary={"dollars": 3}),
    ]


def test_coverage_reports_each_sources_start():
    assert stats.coverage(coverage_matches(), "2026-12-11") == {
        "gamelog_since": "2026-12-10T20:00:00",
        "gamelog_matches": 3,
        "clips_since": "2026-12-11",
        "clips_until": "2026-12-12T20:00:00",
        "clip_matches": 2,
        "summary_since": "2026-12-10T20:00:00",
        "summary_matches": 2,
    }


def test_coverage_without_clips_counts_none():
    out = stats.coverage(coverage_matches(), None)
    assert out["clips_since"] is None
    assert out["clip_matches"] == 0


def test_coverage_without_matches():
    assert stats.coverage([], None) == {
        "gamelog_since": None,
        "gamelog_matches": 0,
        "clips_since": None,
        "clips_until": None,
        "clip_matches": 0,
        "summary_since": None,
        "summary_matches": 0,
    }


# ---- waits, modes and records --------------------------------------------------------------------
def waits_at(hour: int, *seconds: int) -> list[dict]:
    return [m(f"2026-12-10T{hour:02}:{i:02}:00", wait=w) for i, w in enumerate(seconds)]


def test_wait_stats_medians_per_hour():
    got = stats.wait_stats([*waits_at(18, *[80] * 10), *waits_at(22, *[120] * 9, 700), *waits_at(23, 5, 5)])
    assert got["n"] == 22
    assert got["by_hour"][18] == {"hour": 18, "n": 10, "median": 80}
    assert got["by_hour"][22]["median"] == 120  # one 700 s wait doesn't move it
    assert got["by_hour"][23] == {"hour": 23, "n": 2, "median": None}  # too few to say
    assert got["quickest"]["hour"] == 18
    assert got["slowest"]["hour"] == 22
    assert got["total"] == 800 + 1780 + 10
    assert got["played"] == 22 * 600


def test_wait_stats_skip_unknown_waits_and_matches_not_played():
    got = stats.wait_stats([m("2026-12-10T20:00:00"), m("2026-12-10T21:00:00", wait=60),
                            m("2026-12-10T22:00:00", wait=999, kind="range")])
    assert (got["n"], got["median"]) == (1, 60)


def test_wait_stats_without_waits():
    got = stats.wait_stats([m("2026-12-10T20:00:00")])
    assert got["n"] == 0
    assert got["median"] is got["p90"] is got["recent"] is got["quickest"] is None


def test_mode_stats():
    got = stats.mode_stats([m("2026-12-10T20:00:00", mode="hunt", minutes=20.0),
                            m("2026-12-10T21:00:00", mode="clash", minutes=6.0, outcome="died"),
                            m("2026-12-10T22:00:00", mode="clash", minutes=8.0, outcome=None),
                            m("2026-12-10T23:00:00", mode=None)])
    assert got == {"hunt": {"matches": 1, "minutes": 20.0, "extracted": 1, "died": 0},
                   "clash": {"matches": 2, "minutes": 14.0, "extracted": 0, "died": 1}}


def test_by_mode_counts_kd_per_mode():
    got = stats.clip_window_kd(stats.by_mode([m("2026-12-10T20:00:00", mode="clash", kills=3, deaths=1),
                                              m("2026-12-10T21:00:00", mode=None, kills=9)]), "2026-12-10T00:00:00")
    assert got["maps"] == {"clash": {"matches": 1, "kills": 3, "deaths": 1}}


def test_records():
    got = stats.records([
        m("2026-12-10T20:00:00", mode="hunt", minutes=12.0, kills=2, death_screens=["x"], wait=90, summary={"bounty": 420}),
        m("2026-12-10T21:00:00", mode="hunt", minutes=9.0, kills=5, death_screens=[], summary={"bounty": 50}),
        m("2026-12-10T22:00:00", mode="hunt", minutes=3.5, kills=5, outcome="died", death_screens=["x"], summary={"bounty": 275}),
        m("2026-12-11T20:00:00", mode="clash", minutes=5.0, death_screens=[], wait=200, summary={"bounty": 400}),
        m("2026-12-11T21:00:00", mode="range", kind="range", minutes=90.0, kills=40, outcome=None),
    ])
    assert (got["kills"]["value"], got["kills"]["start"]) == (5, "2026-12-10T21:00:00")  # the first to reach 5
    assert got["quickest"]["value"] == 12.0  # 9 min carried no bounty, 5 min was a Clash
    assert got["longest"]["value"] == 12.0
    assert got["wait"]["value"] == 200
    assert got["run"] == {"value": 2, "start": "2026-12-10T20:00:00", "end": "2026-12-10T21:00:00"}
    assert got["untouched"] == {"value": 2, "of": 3}
    assert got["night"] == {"night": "2026-12-10", "value": 3, "minutes": 24.5}


def test_records_of_nothing():
    assert set(stats.records([]).values()) == {None}


# ---- captured nights ----------------------------------------------------------------------------
def test_a_night_without_clips_is_unknown_not_zero():
    ms = [m("2026-12-10T22:00:00", has_clips=True, kills=2, deaths=1),
          m("2026-12-11T02:00:00", has_clips=False),              # same night: a quiet match, a real 0
          m("2026-12-12T22:00:00", has_clips=False, kills=5)]     # 5 from the summary, deaths unknown
    stats.mark_captured(ms)
    assert [x["captured"] for x in ms] == [True, True, False]
    assert stats.clip_window_kd(ms, "2026-12-10T00:00:00")["all"] == {"matches": 2, "kills": 2, "deaths": 1}
    cov = stats.coverage(ms, "2026-12-10T22:00:00")
    assert (cov["clip_matches"], cov["clips_until"]) == (2, "2026-12-11T02:00:00")
