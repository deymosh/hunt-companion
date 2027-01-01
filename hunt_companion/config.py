"""Hunt Companion settings: %LOCALAPPDATA%\\HuntCompanion\\config.json (appdirs), shared by the app
and the watcher.

Command-line flags still win over the file; the file only changes the defaults. Unknown keys are
kept (forward compatible); missing ones fall back to DEFAULTS.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

DEFAULTS: dict = {
    "watcher": {
        "use_obs": True,           # start OBS + replay buffer with Hunt (separate audio tracks)
        "keep_buffer": False,      # leave the replay buffer running after Hunt closes
        "keep_obs_video": False,   # keep the OBS replay's video (~146 MB each); off = audio tracks only (~3 MB)
        # delete NVIDIA's own file once our copy in raw\ is verified (same size); NVIDIA's gallery
        # then no longer lists it. Off keeps both copies.
        "remove_nvidia_original": False,
    },
    "capture": {
        # full-match recording (manual mode: mark kills/deaths on a timeline afterwards)
        #   auto  record when nothing else makes clips: NVIDIA Highlights isn't available (AMD/Intel GPU,
        #         Highlights off) and moments is off
        #   on    always record (NVIDIA users can add marks NVIDIA missed, and keep longer lead-ins)
        #   off   never
        "record_matches": "auto",
        # save moments from OBS's replay buffer when NVIDIA Highlights isn't making clips: each death by
        # itself, and the last 45 s on keep_key (kills: Game.log never names them). Off until what OBS
        # costs the game is measured in a match.
        "moments": False,
        # held only during a match with moments on, so it can be the summary key too. "" = off.
        "keep_key": "F8",
        "quality": "balanced",     # high (CQP 23, ~11.7 GB/h) | balanced (13 Mbps, ~5.9 GB/h) | small (8 Mbps, ~3.6 GB/h)
        "keep_after_cut": "fights",  # fights: 2 days after you last marked it, keep each marked fight +-30 s | all
        "keep_days": 7.0,          # recordings with no marks are deleted after this many days
        "max_gb": 100.0,           # oldest recordings are deleted beyond this total
    },
    "summary": {
        # auto: read the summary screen once when Game.log says it opened | hotkey: only on the hotkey
        "mode": "auto",
        # pressed on Hunt's post-match summary screen: one screenshot, read with the Windows OCR into
        # the match (XP, Hunt Dollars, kills, assists). Registered only while Hunt runs and no match
        # is being played, so in a match the key stays Hunt's. "" = off.
        "hotkey": "F8",
    },
    "overlay": {
        # see-through windows over Hunt (borderless window mode), never taking a click:
        # notes: match start, clips saved, recording state and the summary, each fading out
        "notes": False,
        # counter: this match's kills (oxblood tally marks) and deaths, and the session's, from the
        # NVIDIA clips; shown from match start until the summary closes
        "counter": False,
    },
    "app": {
        "close_to_tray": True,     # closing the window keeps Hunt Companion in the tray
        "start_at_logon": True,    # start Hunt Companion in the tray at logon (app/startup.py)
        # once a day, ask GitHub for the latest release; nothing about the player is sent
        "check_updates": True,
    },
}
CHOICES = {("capture", "record_matches"): ("auto", "on", "off"),
           ("summary", "mode"): ("auto", "hotkey"),
           ("capture", "quality"): ("high", "balanced", "small"),
           ("capture", "keep_after_cut"): ("fights", "all")}
HOTKEYS = (("summary", "hotkey"), ("capture", "keep_key"))
RANGES = {("capture", "keep_days"): (1.0, 365.0), ("capture", "max_gb"): (5.0, 5000.0)}


def path(base: Path | None = None) -> Path:
    """config.json in the app root (appdirs), or in an explicit --base."""
    from hunt_companion import appdirs
    return appdirs.resolve(base).config


def _merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def validate(cfg: dict) -> dict:
    """Coerce known keys to their type/range/choices; bad values fall back to the default."""
    out = copy.deepcopy(cfg)
    for sec, keys in DEFAULTS.items():
        s = out.setdefault(sec, {})
        if not isinstance(s, dict):
            s = out[sec] = {}
        for k, d in keys.items():
            v = s.get(k, d)
            try:
                if isinstance(d, bool):
                    v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
                elif isinstance(d, float):
                    v = float(v)
                    lo, hi = RANGES.get((sec, k), (float("-inf"), float("inf")))
                    v = min(hi, max(lo, v))
                else:
                    v = str(v)
                    if (sec, k) in CHOICES and v not in CHOICES[(sec, k)]:
                        v = d
                if (sec, k) in HOTKEYS and v:
                    from hunt_companion.capture.hotkey import normalize
                    v = normalize(v)
            except (TypeError, ValueError):
                v = d
            s[k] = v
    return out


def load(base: Path | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    p = path(base)
    try:
        saved = json.loads(p.read_text("utf-8"))
        if isinstance(saved, dict):  # [] or null is as broken as bad JSON
            _merge(cfg, saved)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        pass  # a broken file must never stop capture: use defaults
    return validate(cfg)


def save(cfg: dict, base: Path | None = None) -> dict:
    cfg = validate(_merge(load(base), cfg))
    p = path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), "utf-8")
    os.replace(tmp, p)  # atomic: readers never see half a file
    return cfg
