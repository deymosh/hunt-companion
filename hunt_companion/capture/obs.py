"""Shared OBS helpers: find/launch OBS, read the websocket password, connect, configure.

The HuntCompanion profile + scene collection are separate from the user's own OBS setup.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
from pathlib import Path

log = logging.getLogger("obs")

APPDATA = Path(os.environ.get("APPDATA", ""))
OBS_CFG = APPDATA / "obs-studio"
WS_CFG = OBS_CFG / "plugin_config" / "obs-websocket" / "config.json"
PROFILE = "HuntCompanion"
COLLECTION = "HuntCompanion"
SCENE = "Hunt"
HUNT_EXE = "HuntGame.exe"
DISCORD_EXE = "Discord.exe"
REPLAY_SECONDS = 45  # OBS trims to keyframes (40 s gave 36 s); NVIDIA clip + save lag needs ~27 s
WINDOW_PRIORITY_EXE = 2  # OBS window matching: 0 = class, 1 = title, 2 = executable


def gpu_vendor() -> str:
    """'nvidia' | 'amd' | 'intel' | 'cpu': the best video encoder this PC has (discrete GPUs first)."""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_VideoController | ForEach-Object Name"],
                           capture_output=True, text=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        names = r.stdout.lower()
    except Exception:
        names = ""
    for vendor, keys in (("nvidia", ("nvidia", "geforce", "rtx", "quadro")), ("amd", ("amd", "radeon")),
                         ("intel", ("intel", "arc ", "iris", "uhd graphics"))):
        if any(k in names for k in keys):
            return vendor
    return "cpu"


# OBS encoder ids (OBS 30+) and their settings for the three capture quality presets. Bitrates in
# kbps. 13 Mbps matches NVIDIA's own Highlights clips (measured: no visible difference to CQP 23).
# Keyframes every 2 s so match recordings seek and cut cleanly.
OBS_ENCODERS = {"nvidia": "obs_nvenc_h264_tex", "amd": "h264_texture_amf", "intel": "obs_qsv11_v2", "cpu": "obs_x264"}
QUALITY_KBPS = {"balanced": 13000, "small": 8000}
QUALITY_GB_PER_HOUR = {"high": 11.7, "balanced": 5.9, "small": 3.6}


def encoder_settings(vendor: str, quality: str) -> dict:
    kbps = QUALITY_KBPS.get(quality)
    if vendor == "nvidia":
        base = {"preset2": "p5", "preset": "p5", "tune": "hq", "multipass": "qres", "profile": "high", "bf": 2,
                "keyint_sec": 2}
        return {**base, "rate_control": "CQP", "cqp": 23} if not kbps else \
               {**base, "rate_control": "VBR", "bitrate": kbps, "max_bitrate": int(kbps * 1.5)}
    if vendor == "amd":
        base = {"preset": "quality", "profile": "high", "keyint_sec": 2}
        return {**base, "rate_control": "CQP", "cqp": 23} if not kbps else \
               {**base, "rate_control": "VBR", "bitrate": kbps}
    if vendor == "intel":
        base = {"target_usage": "TU4", "profile": "high", "keyint_sec": 2}
        return {**base, "rate_control": "CQP", "cqp": 23} if not kbps else \
               {**base, "rate_control": "VBR", "bitrate": kbps, "max_bitrate": int(kbps * 1.5)}
    base = {"preset": "veryfast", "profile": "high", "keyint_sec": 2}  # CPU: light preset, the game comes first
    return {**base, "rate_control": "CRF", "crf": 21} if not kbps else {**base, "rate_control": "CBR", "bitrate": kbps}


def obs_exe() -> Path | None:
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        p = Path(base) / "obs-studio" / "bin" / "64bit" / "obs64.exe"
        if base and p.exists():
            return p
    return None


def process_running(exe: str) -> bool:
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH", "/FO", "CSV"],
                       capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return exe.lower() in r.stdout.lower()


def ws_settings() -> dict:
    """obs-websocket's config.json ({} when it is missing, unreadable or not a JSON object)."""
    try:
        cfg = json.loads(WS_CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def connect(timeout: float = 3.0):
    """ReqClient or None if OBS / websocket isn't reachable."""
    from hunt_companion.capture import obs_ws  # imported lazily so --help works without it
    cfg = ws_settings()
    if not cfg.get("server_enabled"):
        return None
    try:
        return obs_ws.ReqClient(host="localhost", port=cfg.get("server_port", 4455),
                             password=cfg.get("server_password", "") if cfg.get("auth_required") else "",
                             timeout=timeout)
    except Exception:
        return None


_VENDOR: str | None = None


def sync_encoder(quality: str | None = None) -> bool:
    """Write the encoder for the chosen capture quality into the HuntCompanion profile.

    OBS reads its profile only at start, so this runs right before launching it (never while it runs:
    OBS would overwrite the file on exit). Returns True when the file changed."""
    global _VENDOR
    pdir = OBS_CFG / "basic" / "profiles" / PROFILE
    if not (pdir / "basic.ini").exists() or process_running("obs64.exe"):
        return False  # no profile yet (obs_setup writes it) or OBS already has its settings loaded
    if quality is None:
        try:
            from hunt_companion import config
            quality = config.load()["capture"]["quality"]
        except Exception:
            quality = "balanced"
    if _VENDOR is None:
        _VENDOR = gpu_vendor()
    enc_path = pdir / "recordEncoder.json"
    want = encoder_settings(_VENDOR, quality)
    try:
        have = json.loads(enc_path.read_text(encoding="utf-8"))
    except Exception:
        have = None
    changed = have != want
    if changed:
        enc_path.write_text(json.dumps(want), encoding="utf-8")
    ini_path = pdir / "basic.ini"
    text = ini_path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    section, enc_id = "", OBS_ENCODERS[_VENDOR]
    for i, line in enumerate(lines):
        if line.startswith("["):
            section = line.strip()
        elif section == "[AdvOut]" and line.startswith("RecEncoder=") and line != f"RecEncoder={enc_id}":
            lines[i] = f"RecEncoder={enc_id}"
            changed = True
    if changed:
        ini_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        log.info("OBS encoder set: %s, %s quality", enc_id, quality)
    return changed


def launch(start_replay: bool = True) -> None:
    exe = obs_exe()
    if not exe:
        raise RuntimeError("OBS not installed (winget install OBSProject.OBSStudio, or run setup.ps1)")
    try:
        sync_encoder()
    except Exception as e:  # never block capture over a settings file
        log.warning("could not sync the OBS encoder settings: %s", e)
    args = [str(exe), "--profile", PROFILE, "--collection", COLLECTION,
            "--minimize-to-tray", "--disable-shutdown-check"]
    if start_replay:
        args.append("--startreplaybuffer")
    # OBS must be started from its bin dir or it can't find its data files.
    subprocess.Popen(args, cwd=exe.parent, creationflags=subprocess.DETACHED_PROCESS)
    log.info("launched OBS (%s profile)", PROFILE)


def ensure_running(start_replay: bool = True, wait: float = 45.0):
    """Connect to OBS, launching it if needed. Returns a ReqClient (raises on failure)."""
    cl = connect()
    if cl is None:
        if not process_running("obs64.exe"):
            launch(start_replay)
        deadline = time.time() + wait
        while cl is None and time.time() < deadline:
            time.sleep(1.0)
            cl = connect()
        if cl is None:
            raise RuntimeError("OBS websocket not reachable - is it enabled? (run: python -m hunt_companion obs-setup)")
    deadline = time.time() + wait
    while True:  # the websocket answers before OBS has loaded its scenes (error 207 "not ready")
        try:
            cur = cl.send("GetProfileList", raw=True).get("currentProfileName")
            break
        except Exception as e:
            if "207" not in str(e) or time.time() > deadline:
                raise
            time.sleep(1.0)
    if cur != PROFILE:
        log.warning("OBS is using profile %r, not %r - replay settings/tracks may be wrong", cur, PROFILE)
    if start_replay:
        if not cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
            cl.send("StartReplayBuffer", raw=True)
        log.info("OBS ready, replay buffer on")
    return cl
