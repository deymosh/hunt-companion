"""The vertical Short: layouts, kill banner, encoder choice and the final ffmpeg render."""
from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

from hunt_companion.ffmpeg import FFMPEG, NOWIN, probe_duration, run
from hunt_companion.shorts.clips import FPS, Group
from hunt_companion.shorts.cuts import select_expr


OVERLAY_FONT = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "georgiab.ttf"

OVERLAY_SECS = 2.2        # how long the kill banner stays up

def kill_banner(g: Group) -> tuple[float, str] | None:
    kills = [t for t, k in g.events if k]
    if not kills:
        return None
    n = len(kills)
    label = {1: "KILL", 2: "DOUBLE KILL", 3: "TRIPLE KILL"}.get(n, f"{n} KILLS")
    return min(kills), label

def drawtext_banner(t0: float, text: str) -> str:
    """ffmpeg drawtext filter: brass banner that fades in and out at output time t0."""
    font = str(OVERLAY_FONT).replace("\\", "/").replace(":", r"\:")
    if not OVERLAY_FONT.exists():
        return ""
    a, b = t0 + 0.25, t0 + OVERLAY_SECS - 0.3
    alpha = (f"if(lt(t,{t0:.3f}),0,if(lt(t,{a:.3f}),(t-{t0:.3f})/0.25,"
             f"if(lt(t,{b:.3f}),1,if(lt(t,{t0 + OVERLAY_SECS:.3f}),"
             f"({t0 + OVERLAY_SECS:.3f}-t)/0.3,0))))")
    return (f"drawtext=fontfile='{font}':text='{text}':fontcolor=0xE8DCC4:fontsize=66:"
            f"borderw=2:bordercolor=black@0.55:shadowcolor=black@0.7:shadowx=4:shadowy=4:"
            f"x=(w-text_w)/2:y=250:alpha='{alpha}'")

HW_ENCODERS = [  # tried in order; each must actually encode a test frame (driver present, GPU usable)
    ("h264_nvenc", ["-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0"]),                 # NVIDIA
    ("h264_amf", ["-quality", "quality", "-rc", "cqp", "-qp_i", "19", "-qp_p", "21", "-qp_b", "23"]),  # AMD
    ("h264_qsv", ["-preset", "slower", "-global_quality", "20"]),                                # Intel
]

def pick_encoder(skip: tuple[str, ...] = ()) -> list[str]:
    r = run([FFMPEG, "-hide_banner", "-encoders"])
    for name, opts in HW_ENCODERS:
        if name in skip or name not in r.stdout:
            continue
        test = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1",
                               "-c:v", name, "-f", "null", "-"], capture_output=True, creationflags=NOWIN)
        if test.returncode == 0:
            return ["-c:v", name, *opts]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", "18"]

# Foreground over the blurred background. Hunt's action is around the crosshair, so cropping the
# centre makes hunters bigger: "square" shows the middle 1080x1080 at 1:1 (1.78x the "fit" size).
LAYOUTS = {
    "fit":    "[v2]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2",               # whole frame, small
    "4x3":    "[v2]crop=1440:1080,scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2",  # 1.33x
    "square": "[v2]crop=1080:1080[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2",                # 1.78x
    "stack":  "[v2]split[f1][f2];[f1]scale=1080:-2[top];[f2]crop=1080:1080[zoom];"     # full view + zoom
              "[bg][top]overlay=0:150[t1];[t1][zoom]overlay=0:800",
    # panning centre crop; the positions come from follow.build() -> work/<group>/follow.cmd
    "follow": "[v2]sendcmd=f=follow.cmd,crop@fol=1080:1080:0:0[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2",
}

def render_short(merged: Path, segs, game_wav: Path | None, music: Path | None, out: Path, enc: list[str],
                 music_vol: float, layout: str = "square", follow_dir: Path | None = None,
                 overlay: tuple[float, str] | None = None, music_start: float | None = None) -> None:
    if game_wav is None and music is None:
        raise ValueError("a Short needs the game audio or music")
    length = sum(b - a for a, b in segs)
    cmd = [FFMPEG, "-v", "error", "-y", "-i", str(merged)]
    if game_wav is not None:
        cmd += ["-i", str(game_wav)]
    game_idx = 1
    music_idx = 2 if game_wav is not None else 1
    chain = LAYOUTS[layout]
    if overlay:
        banner = drawtext_banner(*overlay)
        if banner:
            chain += "," + banner
    video = (f"[0:v]select='{select_expr(segs)}',setpts=N/FRAME_RATE/TB,split[v1][v2];"
             "[v1]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
             "scale=270:480,boxblur=8:2,scale=1080:1920,eq=brightness=-0.10:saturation=0.8[bg];"
             f"{chain},format=yuv420p[v]")
    if music:
        mdur = probe_duration(music)
        start = music_start if music_start is not None else random.uniform(
            0, max(0.0, min(30.0, mdur - length - 2)))
        cmd += ["-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", str(music)]
        bed = (f"[{music_idx}:a]atrim=0:{length:.3f},asetpts=PTS-STARTPTS,aresample=44100,"
               f"afade=t=in:d=0.4,afade=t=out:st={max(0, length - 1.5):.3f}:d=1.5,volume={music_vol}")
        if game_wav is None:
            audio = bed + ",loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        else:
            audio = (f"[{game_idx}:a]asplit=2[g][gkey];{bed}[m];"
                     "[m][gkey]sidechaincompress=threshold=0.04:ratio=5:attack=5:release=300[md];"
                     "[g][md]amix=inputs=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        audio = f"[{game_idx}:a]loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    cmd += ["-filter_complex", f"{video};{audio}", "-map", "[v]", "-map", "[a]", *enc,
            "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{length:.3f}",
            "-movflags", "+faststart", str(out)]
    run(cmd, cwd=follow_dir)  # sendcmd=f=follow.cmd is relative to the group's work folder
