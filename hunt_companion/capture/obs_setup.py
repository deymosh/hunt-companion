"""Configure OBS for Hunt Companion (idempotent; safe to re-run).

  - enables obs-websocket (port 4455, password kept/generated, auth on)
  - writes a separate "HuntCompanion" profile: Advanced output, H.264 by GPU vendor
    (NVENC / AMF / QuickSync / x264), MKV, tracks 1+2+3, replay buffer 45 s, 1080p60
  - creates a "HuntCompanion" scene collection with scene "Hunt":
      Hunt Game Capture (video)        - no audio tracks
      Hunt Audio  (HuntGame.exe app)   -> track 1 only  (game, voice-free)
      Discord Audio (Discord.exe app)  -> track 2 only
      Mic (default input device)       -> track 3 only
    and takes the global Desktop/Mic devices off every track (they would leak voices into track 1)
  - then (unless --no-test) starts the replay buffer, saves one replay and checks it has 3 audio tracks

Your own OBS profile/scene collection are not modified (switch back via Profile / Scene Collection menus).
OBS must be closed to write its config: it is closed if running (force-closed only when it is idle).
"""
from __future__ import annotations

import argparse
import configparser
import json
import logging
import secrets
import subprocess
import sys
import time
from pathlib import Path

from hunt_companion import appdirs, processes
from hunt_companion.capture import obs as oc

BUFFER_DIR = appdirs.MEDIA_ROOT / "obs_buffer"  # video: stays with the clips, not in the app root


def encode_window(title: str, cls: str, exe: str) -> str:
    """OBS stores a window as 'title:class:exe' with '#' and ':' escaped."""
    esc = lambda s: s.replace("#", "#22").replace(":", "#3A")
    return f"{esc(title)}:{esc(cls)}:{exe}"


HUNT_WINDOW = encode_window("Hunt: Showdown 1896", "CryENGINE", oc.HUNT_EXE)
DISCORD_WINDOW = encode_window("Discord", "Chrome_WidgetWin_1", oc.DISCORD_EXE)


def close_obs() -> None:
    if not processes.running("obs64.exe"):
        return
    print("closing OBS ...")
    subprocess.run(["taskkill", "/IM", "obs64.exe"], capture_output=True)  # WM_CLOSE first
    for _ in range(20):
        time.sleep(1)
        if not processes.running("obs64.exe"):
            return
    # Minimised to tray, OBS ignores WM_CLOSE. Force it only if nothing is being recorded.
    cl = oc.connect()
    if cl is None:
        sys.exit("OBS did not close and its state can't be checked - close it from the tray icon, then re-run")
    busy = [n for n, req in [("stream", "GetStreamStatus"), ("recording", "GetRecordStatus"),
                             ("replay buffer", "GetReplayBufferStatus")]
            if cl.send(req, raw=True).get("outputActive")]
    if busy:
        sys.exit(f"OBS is busy ({', '.join(busy)}) - stop it and close OBS, then re-run")
    subprocess.run(["taskkill", "/F", "/IM", "obs64.exe"], capture_output=True)
    time.sleep(2)


def enable_websocket() -> None:
    cfg = oc.ws_settings()
    cfg.update(server_enabled=True, auth_required=True, server_port=cfg.get("server_port", 4455),
               alerts_enabled=cfg.get("alerts_enabled", False), first_load=False)
    if not cfg.get("server_password"):
        cfg["server_password"] = secrets.token_urlsafe(12)
    oc.WS_CFG.parent.mkdir(parents=True, exist_ok=True)
    oc.WS_CFG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"websocket enabled on port {cfg['server_port']} (password in {oc.WS_CFG})")


def write_profile(quality: str = "balanced") -> None:
    pdir = oc.OBS_CFG / "basic" / "profiles" / oc.PROFILE
    pdir.mkdir(parents=True, exist_ok=True)
    vendor = oc.gpu_vendor()
    BUFFER_DIR.mkdir(parents=True, exist_ok=True)
    ini = configparser.ConfigParser(interpolation=None)
    ini.optionxform = str  # OBS keys are case sensitive
    if (pdir / "basic.ini").exists():
        ini.read(pdir / "basic.ini", encoding="utf-8-sig")
    values = {
        "General": {"Name": oc.PROFILE},
        "Video": {"BaseCX": "1920", "BaseCY": "1080", "OutputCX": "1920", "OutputCY": "1080",
                  "FPSType": "0", "FPSCommon": "60"},
        "Audio": {"SampleRate": "48000", "ChannelSetup": "Stereo"},
        "Output": {"Mode": "Advanced", "FilenameFormatting": "%CCYY-%MM-%DD %hh-%mm-%ss"},
        "AdvOut": {"RecType": "Standard", "RecFilePath": str(BUFFER_DIR), "RecFormat2": "mkv",
                   "RecEncoder": oc.OBS_ENCODERS[vendor], "RecTracks": "7",  # bitmask: tracks 1,2,3
                   "Track1Bitrate": "192", "Track2Bitrate": "160", "Track3Bitrate": "160",
                   "RecRB": "true", "RecRBTime": str(oc.REPLAY_SECONDS), "RecRBSize": "1024",
                   "RecRBPrefix": "Replay"},
    }
    for sec, kv in values.items():
        if not ini.has_section(sec):
            ini.add_section(sec)
        for k, v in kv.items():
            ini.set(sec, k, v)
    with open(pdir / "basic.ini", "w", encoding="utf-8") as f:
        ini.write(f, space_around_delimiters=False)
    # Encoder by GPU vendor (NVENC / AMD AMF / Intel QSV / x264) and the capture quality preset.
    # Replays only keep their audio by default; full-match recordings (manual mode) use the video.
    enc = oc.encoder_settings(vendor, quality)
    (pdir / "recordEncoder.json").write_text(json.dumps(enc), encoding="utf-8")
    print(f"profile written: {pdir} (encoder {oc.OBS_ENCODERS[vendor]}, {quality}: {enc['rate_control']}"
          f"{' ' + str(enc['bitrate']) + ' kbps' if 'bitrate' in enc else ''})")


def configure_scene(cl) -> None:
    send = lambda req, data=None: cl.send(req, data, raw=True)
    cols = send("GetSceneCollectionList")
    if oc.COLLECTION not in cols["sceneCollections"]:
        send("CreateSceneCollection", {"sceneCollectionName": oc.COLLECTION})
        time.sleep(2)
    elif cols["currentSceneCollectionName"] != oc.COLLECTION:
        send("SetCurrentSceneCollection", {"sceneCollectionName": oc.COLLECTION})
        time.sleep(2)
    if send("GetProfileList")["currentProfileName"] != oc.PROFILE:
        send("SetCurrentProfile", {"profileName": oc.PROFILE})
        time.sleep(1)

    scenes = [s["sceneName"] for s in send("GetSceneList")["scenes"]]
    if oc.SCENE not in scenes:
        send("CreateScene", {"sceneName": oc.SCENE})
    send("SetCurrentProgramScene", {"sceneName": oc.SCENE})

    off = {str(i): False for i in range(1, 7)}
    inputs = {
        "Hunt Game Capture": ("game_capture", {"capture_mode": "window", "window": HUNT_WINDOW,
                                               "priority": oc.WINDOW_PRIORITY_EXE, "capture_audio": False,
                                               "capture_cursor": False}, None),
        "Hunt Audio": ("wasapi_process_output_capture",
                       {"window": HUNT_WINDOW, "priority": oc.WINDOW_PRIORITY_EXE}, 1),
        "Discord Audio": ("wasapi_process_output_capture",
                          {"window": DISCORD_WINDOW, "priority": oc.WINDOW_PRIORITY_EXE}, 2),
        "Mic": ("wasapi_input_capture", {"device_id": "default"}, 3),
    }
    existing = {i["inputName"] for i in send("GetInputList")["inputs"]}
    for name, (kind, settings, track) in inputs.items():
        if name in existing:
            send("SetInputSettings", {"inputName": name, "inputSettings": settings, "overlay": True})
        else:
            send("CreateInput", {"sceneName": oc.SCENE, "inputName": name, "inputKind": kind,
                                 "inputSettings": settings, "sceneItemEnabled": True})
        if track is not None:
            send("SetInputAudioTracks", {"inputName": name, "inputAudioTracks": {**off, str(track): True}})
            send("SetInputMute", {"inputName": name, "inputMuted": False})
    if "Hunt Game Capture" not in existing:  # fit the capture to the 1080p canvas
        item = send("GetSceneItemId", {"sceneName": oc.SCENE, "sourceName": "Hunt Game Capture"})["sceneItemId"]
        send("SetSceneItemTransform", {"sceneName": oc.SCENE, "sceneItemId": item, "sceneItemTransform": {
            "boundsType": "OBS_BOUNDS_SCALE_INNER", "boundsWidth": 1920.0, "boundsHeight": 1080.0}})

    # Global audio devices (Desktop Audio, Mic/Aux) record onto ALL tracks by default -> take them off.
    special = send("GetSpecialInputs")
    for key, name in special.items():
        if name:
            send("SetInputAudioTracks", {"inputName": name, "inputAudioTracks": off})
            print(f"  global device {name!r}: removed from all tracks")
    print(f"scene {oc.SCENE!r}: {', '.join(inputs)}")


def check(cl) -> None:
    send = lambda req, data=None: cl.send(req, data, raw=True)
    for cat, name in [("Output", "Mode"), ("AdvOut", "RecEncoder"), ("AdvOut", "RecTracks"),
                      ("AdvOut", "RecRB"), ("AdvOut", "RecRBTime"), ("AdvOut", "RecFormat2")]:
        v = send("GetProfileParameter", {"parameterCategory": cat, "parameterName": name})["parameterValue"]
        print(f"  {cat}.{name} = {v}")
    v = send("GetVideoSettings")
    print(f"  video {v['baseWidth']}x{v['baseHeight']} -> {v['outputWidth']}x{v['outputHeight']} "
          f"@ {v['fpsNumerator']}/{v['fpsDenominator']}")


def test_save(cl) -> None:
    if not cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
        cl.send("StartReplayBuffer", raw=True)
    print("replay buffer running; recording 8 s for a test save ...")
    time.sleep(8)
    before = None
    try:
        before = cl.send("GetLastReplayBufferReplay", raw=True).get("savedReplayPath")
    except Exception:
        pass
    cl.send("SaveReplayBuffer", raw=True)
    path = None
    for _ in range(40):
        time.sleep(0.5)
        try:
            p = cl.send("GetLastReplayBufferReplay", raw=True).get("savedReplayPath")
        except Exception:
            continue
        if p and p != before:
            path = Path(p)
            break
    if not path:
        sys.exit("FAILED: replay buffer did not save a file")
    time.sleep(1.5)
    from hunt_companion.shorts import FFPROBE  # reuse its ffprobe lookup
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,codec_name",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    streams = [l for l in r.stdout.split() if l]
    print(f"  test replay: {path.name}: {streams}")
    path.unlink(missing_ok=True)
    n_audio = sum("audio" in s for s in streams)
    if n_audio != 3:
        sys.exit(f"FAILED: expected 3 audio tracks, got {n_audio}")
    print("OK: video + 3 audio tracks")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-test", action="store_true", help="skip the test replay save")
    ap.add_argument("--close", action="store_true", help="close OBS afterwards (default: leave it idle in the tray)")
    ap.add_argument("--quality", choices=("high", "balanced", "small"),
                    help="video quality preset (default: Settings > Capture, else balanced)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not args.quality:
        from hunt_companion import config
        args.quality = config.load()["capture"]["quality"]

    if not oc.obs_exe():
        sys.exit("OBS not installed: winget install OBSProject.OBSStudio")
    close_obs()
    enable_websocket()
    write_profile(args.quality)
    oc.launch(start_replay=False)
    cl = oc.ensure_running(start_replay=False)
    configure_scene(cl)
    cl.send("SetVideoSettings", {"baseWidth": 1920, "baseHeight": 1080, "outputWidth": 1920,
                                 "outputHeight": 1080, "fpsNumerator": 60, "fpsDenominator": 1}, raw=True)
    check(cl)
    if not args.no_test:
        test_save(cl)
    if cl.send("GetReplayBufferStatus", raw=True).get("outputActive"):
        cl.send("StopReplayBuffer", raw=True)  # the watcher turns it on while Hunt is running
        time.sleep(1)
    if args.close:
        close_obs()
    print("OBS setup done.")


if __name__ == "__main__":
    main()
