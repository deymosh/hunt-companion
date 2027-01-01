"""Full-match recording storage: a second file for one match stays a part of the same recording,
and the disk rules act on the parts a trim wrote. Synthetic files only: no ffmpeg, no OBS."""
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from hunt_companion import fights as hs
from hunt_companion.capture import recordings

RID = "2026-12-14_200000"


def test_second_recording_for_one_match_becomes_another_part_with_its_offset(tmp_path, monkeypatch):
    monkeypatch.setattr(recordings.hs, "probe_duration", lambda p: 12.0)
    start = datetime(2026, 12, 14, 20, 0, 0)
    first = tmp_path / "first.mkv"
    first.write_bytes(b"a" * 10)
    recordings.store(tmp_path, first, RID, start, "map", start, "enc", "balanced")
    second = tmp_path / "second.mkv"
    second.write_bytes(b"b" * 20)
    dst = recordings.store(tmp_path, second, RID, start + timedelta(minutes=10), "map", start,
                           "enc", "balanced")

    assert dst.name == f"{RID}.1.rec.mkv"
    meta = json.loads(recordings.meta_path(tmp_path, RID).read_text("utf-8"))
    assert [p["file"] for p in meta["parts"]] == [f"{RID}.rec.mkv", f"{RID}.1.rec.mkv"]
    assert [p["t0"] for p in meta["parts"]] == [0.0, 600.0]
    assert meta["start"] == start.isoformat(timespec="milliseconds")
    recs = hs.load_recordings(tmp_path / "raw")
    assert len(recs) == 1
    assert sum(p.path.stat().st_size for p in recs[0].parts) == 30


def test_store_replaces_a_meta_without_usable_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(recordings.hs, "probe_duration", lambda p: 5.0)
    d = recordings.rec_dir(tmp_path)
    d.mkdir(parents=True)
    recordings.meta_path(tmp_path, RID).write_text('{"id": "%s"}' % RID, "utf-8")
    src = tmp_path / "rec.mkv"
    src.write_bytes(b"x" * 10)
    start = datetime(2026, 12, 14, 20, 0, 0)
    recordings.store(tmp_path, src, RID, start, None, None, "enc", "small")
    meta = json.loads(recordings.meta_path(tmp_path, RID).read_text("utf-8"))
    assert len(meta["parts"]) == 1 and meta["parts"][0]["t0"] == 0.0
    assert meta["trimmed"] is False and meta["quality"] == "small"


def trimmed_by_rules(tmp_path, monkeypatch, max_gb, idle_hours=72):
    """A three-day-old recording whose one mark was set idle_hours ago, after apply_rules."""
    d = recordings.rec_dir(tmp_path)
    d.mkdir(parents=True)
    src = d / f"{RID}.rec.mkv"
    src.write_bytes(b"x" * 1000)
    start = datetime.now() - timedelta(days=3)
    recordings.write_json(recordings.meta_path(tmp_path, RID), {
        "id": RID, "start": start.isoformat(timespec="milliseconds"), "map": None, "log_start": None,
        "parts": [{"file": src.name, "t0": 0.0, "dur": 3600.0}], "encoder": "enc",
        "quality": "balanced", "trimmed": False})
    recordings.write_json(recordings.marks_path(tmp_path, RID), {"marks": [{"t": 600.0, "kind": "kill"}]})

    def fake_pts(p):
        if p.name.endswith(".cut.tmp.mkv"):
            return 2.0
        if ".p" in p.name:
            return 0.0
        return 1.0

    monkeypatch.setattr(recordings, "first_video_pts", fake_pts)
    monkeypatch.setattr(recordings.hs, "probe_duration", lambda p: 600.0 if ".p" in p.name else 3600.0)
    monkeypatch.setattr(recordings.hs, "run", lambda cmd, **kw: Path(cmd[-1]).write_bytes(b"x" * 500))
    old = time.time() - idle_hours * 3600
    os.utime(recordings.marks_path(tmp_path, RID), (old, old))
    recordings.apply_rules(tmp_path, {"keep_days": 7, "keep_after_cut": "fights", "max_gb": max_gb})
    return d


def test_trim_leaves_its_new_parts_in_the_meta(tmp_path, monkeypatch):
    d = trimmed_by_rules(tmp_path, monkeypatch, max_gb=100.0)
    part = d / f"{RID}.p00001.rec.mkv"
    assert part.exists()
    assert not (d / f"{RID}.rec.mkv").exists()
    meta = json.loads(recordings.meta_path(tmp_path, RID).read_text("utf-8"))
    assert [p["file"] for p in meta["parts"]] == [part.name]
    assert meta["trimmed"] is True


def test_a_recording_still_being_marked_is_not_trimmed(tmp_path, monkeypatch):
    d = trimmed_by_rules(tmp_path, monkeypatch, max_gb=100.0, idle_hours=20)
    assert (d / f"{RID}.rec.mkv").exists()


def test_marked_fights_are_never_deleted_for_space(tmp_path, monkeypatch):
    d = trimmed_by_rules(tmp_path, monkeypatch, max_gb=1e-7)  # 100 bytes: far below what is kept
    assert (d / f"{RID}.p00001.rec.mkv").exists()


def test_the_oldest_unmarked_recording_goes_over_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(recordings.hs, "probe_duration", lambda p: 60.0)
    for days, rid in ((3, "old"), (2, "new")):
        src = tmp_path / f"{rid}.mkv"
        src.write_bytes(b"x" * 1000)
        recordings.store(tmp_path, src, rid, datetime.now() - timedelta(days=days), None, None, "enc", "small")
    recordings.apply_rules(tmp_path, {"keep_days": 7, "keep_after_cut": "fights", "max_gb": 1.5e-6})  # 1500 bytes
    assert [r.id for r in hs.load_recordings(tmp_path / "raw")] == ["new"]
