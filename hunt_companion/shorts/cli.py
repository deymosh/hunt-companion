"""The render command: turn NVIDIA Highlights clips (and marked fights) into vertical YouTube Shorts.

Pipeline (all local):
  1. Parse clips (time + event from the filename) and keep the groups that contain a kill.
  2. Merge clips that overlap in time (double kills, kill-then-death) using audio
     cross-correlation to find the exact overlap.
  3. Cut a window around the action and drop death screens (dark, static, confirmed by Game.log).
  4. Game-only audio: when every clip in the group has an OBS replay (raw/obs/<clip stem>.obs.mkv,
     saved by the watcher), use its track 1 (Hunt application audio), aligned to the NVIDIA clip by
     cross-correlation. Otherwise remove the voices (mic + Discord) with Demucs.
  5. Render 1080x1920 60 fps, with music mixed in under the game audio.

  venv\\Scripts\\python.exe -m hunt_companion render [--dry-run] [--only N] [--force] ...
"""
from __future__ import annotations

import argparse
import filecmp
import json
import random
import shutil
import sys
from datetime import datetime
from pathlib import Path
from hunt_companion.shorts import follow
from hunt_companion import gamelog

from hunt_companion.ffmpeg import FFMPEG, probe_duration, require_tools
from hunt_companion.shorts.clips import FPS, group_clips, load_events, load_recordings
from hunt_companion.shorts.align import obs_game_track
from hunt_companion.shorts.cuts import confirm_deaths, death_runs, frame_stats, keep_segments, output_time, trim_black_tail
from hunt_companion.shorts.merge import attach_recording, build_rec_timeline, build_timeline, render_merged, render_rec_merged
from hunt_companion.shorts.voices import extract_audio, separate_voices, separator_model
from hunt_companion.shorts.music import MUSIC_EXT, beat_start, music_features, pick_music
from hunt_companion.shorts.render import LAYOUTS, kill_banner, pick_encoder, render_short


def progress(stage: str, **kw) -> None:
    """Machine-readable progress line for the app / watcher ('@@progress {json}')."""
    print("@@progress " + json.dumps({"stage": stage, **kw}), flush=True)

def main() -> None:
    from hunt_companion import config
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--base", type=Path)
    cfg = config.load(pre.parse_known_args()[0].base)["shorts"]  # config.json = the defaults

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, help="one folder holding everything (raw/, music/, shorts/, work/, ...) "
                                              "instead of Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion")
    ap.add_argument("--all", action="store_true", help="include groups without kills")
    ap.add_argument("--only", help="comma separated clip numbers, e.g. 36,37")
    ap.add_argument("--music-vol", type=float, default=cfg["music_vol"])
    ap.add_argument("--layout", choices=list(LAYOUTS), default=cfg["layout"],
                    help="vertical layout: follow (centre crop panned towards the action, default), "
                         "square (fixed centre crop), 4x3, stack (full + zoom), fit (old)")
    ap.add_argument("--pre-roll", type=float, default=cfg["pre_roll"], help="seconds kept before the first kill")
    ap.add_argument("--post-roll", type=float, default=cfg["post_roll"], help="seconds kept after the last event")
    ap.add_argument("--audio", choices=("auto", "demucs", "keep"), default=cfg["audio"],
                    help="auto: OBS game track, else Demucs; demucs: always Demucs; keep: mixed audio with voices")
    ap.add_argument("--overlay", choices=("off", "kills"), default=cfg["overlay"],
                    help="kills: brass KILL / DOUBLE KILL banner near the kill (default), off: clean")
    ap.add_argument("--separator", choices=("htdemucs_ft", "huntvoice"), default=cfg["separator"],
                    help="voice removal model when Demucs is needed (huntvoice = fine-tuned, see tools/sep_train.py)")
    ap.add_argument("--keep-voices", action="store_true", help="same as --audio keep")
    ap.add_argument("--no-obs", action="store_true", help="same as --audio demucs")
    ap.add_argument("--obs-only", action="store_true",
                    help="only render groups whose OBS game track is usable (no Demucs: light, for between matches)")
    ap.add_argument("--group", help="only this group, by name (e.g. 2026-12-09_011625_kill)")
    ap.add_argument("--recording", help="only fights marked on this full-match recording (id = match start)")
    ap.add_argument("--since", help="only groups whose last clip is at/after this time, 'YYYY-MM-DD HH:MM:SS'")
    ap.add_argument("--force", action="store_true", help="re-render existing shorts")
    ap.add_argument("--dry-run", action="store_true", help="only print the plan")
    args = ap.parse_args()
    require_tools()
    args.keep_voices = args.keep_voices or args.audio == "keep"
    args.no_obs = args.no_obs or args.audio == "demucs"
    if args.obs_only and (args.no_obs or args.keep_voices):
        sys.exit("--obs-only needs the OBS game track (drop --no-obs / --keep-voices)")

    from hunt_companion import appdirs
    dirs = appdirs.resolve(args.base)
    raw, work, shorts, music_dir = dirs.raw, dirs.work, dirs.shorts, dirs.music
    for d in (work, shorts, music_dir):
        d.mkdir(parents=True, exist_ok=True)
    music = [p for p in music_dir.iterdir() if p.suffix.lower() in MUSIC_EXT]
    if not music:
        print(f"! no music in {music_dir} - shorts will have game audio only")
    random.shuffle(music)
    feats: dict[Path, dict] = {}
    used_tracks: set[Path] = set()

    def music_feat(p: Path) -> dict:
        if p not in feats:
            feats[p] = music_features(p, work / "_music.json")
        return feats[p]

    print("scanning clips ...")
    progress("scan")
    try:  # Game.log decides kill/death and confirms death screens; a missing log only means less certainty
        log_matches = gamelog.all_matches(work / "_shorts_log_cache.json", dirs.data)
    except Exception as e:
        print(f"! Game.log not readable ({e}) - kill/death from the clip names, death screens from video only")
        log_matches = []
    events = load_events(raw, log_matches)
    recordings = list({id(c.rec): c.rec for c in events if c.rec}.values()) or load_recordings(raw)
    groups = group_clips(events)
    if not args.all:
        groups = [g for g in groups if any(c.kill for c in g.clips)]
    if args.only:
        want = {int(x) for x in args.only.split(",")}
        groups = [g for g in groups if want & {c.idx for c in g.clips}]
    if args.group:
        groups = [g for g in groups if g.name == args.group]
        if not groups:
            sys.exit(f"no group named {args.group}")
    if args.recording:
        groups = [g for g in groups if any(c.rec is not None and c.rec.id == args.recording for c in g.clips)]
    if args.since:
        since = datetime.fromisoformat(args.since)
        groups = [g for g in groups if g.clips[-1].time >= since]

    plans = []
    todo = [g for g in groups if args.force or not (shorts / f"{g.name}.mp4").exists()]
    for g in groups:
        if g not in todo:
            print(f"= {g.name}: exists, skipping")
    for gi, g in enumerate(todo):
        out = shorts / f"{g.name}.mp4"
        if not args.dry_run:
            progress("prepare", group=g.name, i=gi, n=len(todo))
        name = g.fixed_name = g.name  # frozen: dropping unusable marks below must not rename the Short
        if attach_recording(g, recordings, args.pre_roll, args.post_roll):
            build_rec_timeline(g, args.pre_roll, args.post_roll)
        else:
            g.clips = [c for c in g.clips if not c.is_mark]  # a mark needs its recording
            if not g.clips:
                print(f"- {name}: its recording is gone, skipped")
                continue
            build_timeline(g)
        ids = "+".join(f"#{c.idx:02d}{'K' if c.kill else 'D'}" for c in g.clips)
        src = f" from recording {g.rec.id}" if g.rec else ""
        gdir = work / name
        gdir.mkdir(exist_ok=True)
        merged = (gdir / "merged").with_suffix(".mkv")
        print(f"- {name} [{ids}]{src} offsets={[round(o, 2) for o in g.offsets]}")
        if args.dry_run:
            continue
        game_wavs = None
        rec_clean = False
        if g.rec:  # one file, game track 1 built in: no replay alignment, no Demucs (unless track 1 is silent)
            rec_clean = render_rec_merged(g, merged)
            if not rec_clean and not args.keep_voices:
                if args.obs_only:
                    print("    deferred: recording's game track is silent, needs Demucs")
                    progress("deferred", group=name, reason="recording game track silent")
                    continue
                print("    audio: Demucs (recording's track 1 is silent - Hunt audio capture not hooked?)")
        elif not args.keep_voices and not args.no_obs:
            missing = [c for c in g.clips if not c.obs]
            if missing:
                why = f"no OBS replay for {', '.join(f'#{c.idx:02d}' for c in missing)}"
            else:
                game_wavs = {c.path: gdir / f"obs_game_{c.idx:02d}.wav" for c in g.clips}
                for c in g.clips:
                    why = obs_game_track(c, game_wavs[c.path])
                    if why:
                        game_wavs = None
                        break
            if game_wavs is None:
                if args.obs_only:
                    print(f"    deferred: needs Demucs ({why}) - rendered later (--obs-only)")
                    progress("deferred", group=g.name, reason=why)
                    continue
                print(f"    audio: Demucs ({why})")
        elif args.obs_only:
            print("    deferred: needs Demucs - rendered later (--obs-only)")
            progress("deferred", group=g.name, reason="no OBS track")
            continue
        if not g.rec:
            render_merged(g, merged, game_wavs)
        total = probe_duration(merged)
        has_kill = any(k for _, k in g.events)
        n_kills = sum(1 for _, k in g.events if k)
        if not has_kill:  # --all: centre on the death instead
            g.events = [(t, True) for t, _ in g.events]
        stats = frame_stats(merged)
        deaths, rejected = confirm_deaths(g, death_runs(stats), log_matches)
        if rejected:
            print(f"    not cut (no death UI in Game.log, or a kill): {[(round(a, 1), round(b, 1)) for a, b in rejected]}")
        segs = keep_segments(g, total, deaths, args.pre_roll, args.post_roll)
        segs = trim_black_tail(segs, stats)
        length = sum(b - a for a, b in segs)
        print(f"    death screens={[(round(a, 1), round(b, 1)) for a, b in deaths]} "
              f"keep={[(round(a, 1), round(b, 1)) for a, b in segs]} -> {length:.1f}s")
        overlay = None
        if args.overlay == "kills" and has_kill:
            banner = kill_banner(g)
            if banner and (t0 := output_time(banner[0], segs)) is not None:
                overlay = (t0, banner[1])
        if length < 5:
            print("    too short after trimming, skipped")
            continue
        follow_info = None
        if args.layout == "follow":
            progress("follow", group=g.name)
            follow_info = follow.build(merged, gdir / "follow.cmd", FFMPEG, FPS, segs)
            print(f"    follow crop: mean offset {follow_info['mean_offset']:+.0f} px, "
                  f"off centre {follow_info['off_centre_share']:.0%} of the time")
        clean = game_wavs is not None or rec_clean
        wav = gdir / ("game_obs.wav" if clean else "game.wav")
        extract_audio(merged, segs, wav, track=1 if clean else 0)
        if clean:
            print("    audio: OBS game track (no Demucs needed)")
        plans.append((g, merged, segs, wav, out, clean, follow_info, overlay, n_kills))

    if not plans:
        print("nothing to render")
        if not args.dry_run:
            progress("done", n=0)
        return
    sep_dir = work / "_demucs"
    sep_model = separator_model(args.separator, dirs.models)
    if not args.keep_voices:
        # demucs names output folders after the input file stem, so give each a unique stem.
        # A cached result is reused only if it was made from byte-identical audio.
        staged = []
        for _, _, _, w, _, clean, _, _, _ in plans:
            if clean:
                continue
            s = sep_dir / "in" / f"{w.parent.name}.wav"
            done = (sep_dir / sep_model[0] / w.parent.name / "no_vocals.wav").exists()
            if done and s.exists() and filecmp.cmp(w, s, shallow=False):
                continue
            s.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(w, s)
            staged.append(s)
        if staged:
            progress("demucs", n=len(staged))
            separate_voices(staged, sep_dir, sep_model)

    enc = pick_encoder()
    print(f"rendering with {enc[1]} ...")
    for i, (g, merged, segs, wav, out, clean, follow_info, overlay, n_kills) in enumerate(plans):
        progress("render", group=g.name, i=i, n=len(plans), encoder=enc[1])
        game = wav if args.keep_voices or clean else sep_dir / sep_model[0] / g.name / "no_vocals.wav"
        track = pick_music(music, {p: music_feat(p) for p in music}, n_kills, used_tracks) if music else None
        mstart = None
        if track:
            used_tracks.add(track)
            mstart = beat_start(track, feats[track]["bpm"], sum(b - a for a, b in segs),
                                feats[track].get("beat0", 0.0))
        gdir = work / g.name
        render_short(merged, segs, game, track, out, enc, args.music_vol, args.layout,
                     follow_dir=gdir if follow_info else None, overlay=overlay, music_start=mstart)
        info = {"audio_source": "obs" if clean else ("mix" if args.keep_voices else "demucs"),
                "layout": args.layout, "music": track.name if track else None, "music_vol": args.music_vol,
                "music_start": round(mstart, 2) if mstart is not None else None,
                "music_bpm": feats[track]["bpm"] if track else None,
                "segments": [[round(a, 2), round(b, 2)] for a, b in segs], "rendered": datetime.now().isoformat()}
        if follow_info:
            info["follow"] = follow_info
        if overlay:
            info["overlay"] = overlay[1]
        (work / g.name / "info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
        print(f"  ok {out.name}" + (f"  (music: {track.name})" if track else ""))
        progress("short", group=g.name, path=str(out), audio=info["audio_source"])
    progress("done", n=len(plans))
    print(f"done -> {shorts}")

if __name__ == "__main__":
    main()
