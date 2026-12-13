#!/usr/bin/env python3
r"""Build the voice-vs-game separator dataset from OBS replays.

Each OBS replay (.mkv) has three audio streams: a:0 Hunt game audio, a:1
Discord voices, a:2 mic. This tool extracts them as WAVs into a stable
train/valid/test layout, groups replays into clusters (one split per cluster,
so overlapping replays cannot leak) and writes an index with loudness stats:

    training\dataset\<split>\<id>\{game,discord,mic}.wav  44.1 kHz stereo
    training\dataset\extra\<split>\<hash>.wav             extra speech
    training\dataset\index.json

in the app root (appdirs).

Re-running only adds new replays; existing items and extra files keep their
split, so the test set stays frozen. --rebuild starts over from scratch.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, wave
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hunt_companion import appdirs, shorts as hs  # noqa: E402

SR = 44100
TRACKS = ("game", "discord", "mic")
SPLITS = ("train", "valid", "test")
OBS_EXT, EXTRA_EXT = ".obs.mkv", {".wav", ".flac", ".mp3", ".ogg", ".m4a"}
CLUSTER_GAP = 120.0    # s without a replay -> new cluster
NEAR_DUP = 10.0        # s after the last kept replay -> same fight
SILENT_GAME = 1e-4     # game RMS below this: Application Audio Capture missed Hunt
ACTIVE_TH = 10 ** (-45 / 20)   # -45 dBFS
FRAME = 0.05           # s, activity frame


def hash_split(key):
    h = int(hashlib.sha1(key.encode("utf-8")).hexdigest(), 16) % 100
    return "test" if h < 15 else "valid" if h < 27 else "train"


def run(cmd, what):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=hs.NOWIN)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:] or f"{what} failed")
    return r.stdout


def audio_streams(src):
    out = run([hs.FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries",
               "stream=index", "-of", "json", str(src)], "ffprobe")
    return len(json.loads(out or "{}").get("streams", []))


def convert(src, dst, stream):
    dst.parent.mkdir(parents=True, exist_ok=True)
    run([hs.FFMPEG, "-v", "error", "-y", "-i", str(src), "-map", f"0:a:{stream}",
         "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)], "ffmpeg")


def load_wav(path):
    with wave.open(str(path), "rb") as w:
        ch, sr, n = w.getnchannels(), w.getframerate(), w.getnframes()
        data = w.readframes(n)
    a = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
    return (a.reshape(-1, ch).mean(axis=1) if ch > 1 else a), sr


def wav_stats(a, sr):
    """(overall RMS, fraction of 50 ms frames above -45 dBFS)."""
    if not len(a):
        return 0.0, 0.0
    fl = max(1, int(sr * FRAME))
    n = len(a) // fl
    fr = np.sqrt(np.mean(a[:n * fl].reshape(n, fl) ** 2, axis=1))
    return float(np.sqrt(np.mean(a * a))), float(np.mean(fr > ACTIVE_TH)) if n else 0.0


def read_stats(folder):
    dur, rms, act = 0.0, {}, {}
    for k in TRACKS:
        a, sr = load_wav(folder / f"{k}.wav")
        dur = max(dur, len(a) / sr)
        rms[k], act[k] = wav_stats(a, sr)
    return dur, rms, act


def parse_replays(raw):
    out = []
    for p in sorted(raw.glob("*" + OBS_EXT)):
        # NAME_RE expects a .DVR.mp4 ending; parse the whole name, never a fragment.
        m = hs.NAME_RE.search(p.name[:-len(OBS_EXT)] + ".mp4")
        if not m:
            print(f"skip (name does not match NAME_RE): {p.name}")
            continue
        g = m.groups()
        dt = datetime(int(g[0]), int(g[1]), int(g[2]), int(g[3]), int(g[4]), int(g[5]))
        out.append({"id": f"{g[0]}{g[1]}{g[2]}_{g[3]}{g[4]}{g[5]}_{int(g[6]):02d}",
                    "path": p, "name": p.name, "dt": dt,
                    "time": dt.strftime("%Y-%m-%d %H:%M:%S")})
    out.sort(key=lambda r: (r["dt"], r["name"]))
    return out


def cluster_replays(replays):
    prev = None
    for r in replays:
        isolated = prev is None or (r["dt"] - prev["dt"]).total_seconds() > CLUSTER_GAP
        r["cluster"] = r["id"] if isolated else prev["cluster"]
        prev = r


def prepare_item(r, split, out, old_it):
    """Reuse cached stats or extract the three tracks; raises ValueError to skip."""
    folder = out / split / r["id"]
    if all((folder / f"{k}.wav").exists() for k in TRACKS):
        if old_it and "dur" in old_it:
            return {"dur": old_it["dur"], "rms": old_it["rms"], "active": old_it["active"]}
        dur, rms, act = read_stats(folder)
    else:
        n = audio_streams(r["path"])
        if n < 3:
            raise ValueError(f"{n} audio stream(s), need 3")
        shutil.rmtree(folder, ignore_errors=True)
        try:
            for k, stream in zip(TRACKS, (0, 1, 2)):
                convert(r["path"], folder / f"{k}.wav", stream)
            dur, rms, act = read_stats(folder)
            if rms["game"] < SILENT_GAME:
                raise ValueError("game track silent (Hunt capture not hooked)")
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        print(f"extracted {r['id']} ({split})  {dur:.1f}s")
    return {"dur": dur, "rms": rms, "active": act}


def build(dirs, args):
    out = dirs.training / "dataset"
    idx_path = out / "index.json"
    if args.rebuild and not args.dry_run and out.exists():
        shutil.rmtree(out)
        print(f"rebuild: cleared {out}")
    old = {}
    if idx_path.exists() and not args.rebuild:
        old = json.loads(idx_path.read_text(encoding="utf-8"))
    old_items = {it["id"]: it for it in old.get("items", [])}
    old_extra = {e["source"]: e for e in old.get("extra_voice", [])}

    replays, seen = [], set()
    for r in parse_replays(dirs.raw / "obs"):
        if r["id"] in seen:  # two files would share one output folder
            print(f"skip (duplicate id {r['id']}): {r['name']}")
        else:
            seen.add(r["id"])
            replays.append(r)
    cluster_replays(replays)

    # An existing cluster keeps the split of its first indexed item.
    cluster_split = {}
    for r in replays:
        if r["id"] in old_items:
            cluster_split.setdefault(r["cluster"], old_items[r["id"]]["split"])
    new_clusters = [c for c in dict.fromkeys(r["cluster"] for r in replays)
                    if c not in cluster_split]
    for c in new_clusters:
        cluster_split[c] = hash_split(c)
    all_clusters = list(dict.fromkeys(r["cluster"] for r in replays))

    # With 3+ clusters ensure valid and test get one each, moving only NEW clusters,
    # so an index written by an earlier run is never reshuffled.
    present = {cluster_split[c] for c in all_clusters}
    if len(all_clusters) >= 3:
        for want in ("test", "valid"):
            if want not in present:
                for c in reversed(new_clusters):
                    if cluster_split[c] == "train":
                        cluster_split[c] = want
                        present.add(want)
                        print(f"promote cluster {c} -> {want}")
                        break

    items, skipped, last_kept = [], [], {}  # last_kept: cluster -> (dt, id)
    for r in replays:
        cid, rid = r["cluster"], r["id"]
        old_it, lk = old_items.get(rid), last_kept.get(cid)
        split = old_it["split"] if old_it else cluster_split[cid]
        reason = None
        if old_it is None and lk and (r["dt"] - lk[0]).total_seconds() < NEAR_DUP:
            reason = f"near-duplicate of {lk[1]}"
        elif args.dry_run:
            print(f"[dry] {rid}  cluster {cid}  {split}  "
                  f"({'kept' if old_it else 'new'})  {r['name']}")
        else:
            try:
                st = prepare_item(r, split, out, old_it)
            except Exception as e:
                reason = str(e)
            else:
                items.append({"id": rid, "split": split, "replay": r["name"],
                              "time": r["time"], "cluster": cid, "dur": round(st["dur"], 2),
                              "rms": {k: round(v, 5) for k, v in st["rms"].items()},
                              "active": {k: round(v, 4) for k, v in st["active"].items()}})
        if reason:
            skipped.append({"replay": r["name"], "reason": reason})
            print(f"skip {rid}: {reason}")
        else:
            last_kept[cid] = (r["dt"], rid)

    # Replays gone from raw\obs stay indexed: their wavs are still on disk.
    current = {it["id"] for it in items}
    items += [it for it in old_items.values() if it["id"] not in current]
    items.sort(key=lambda it: (it["time"], it["id"]))
    extra = process_extra(dirs, out, old_extra, args.dry_run)
    skipped.sort(key=lambda s: s["replay"])
    if args.dry_run:
        print(f"\n[dry] {len(items)} indexed item(s), {len(skipped)} skip(s); nothing written")
        return 0
    tmp = idx_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"version": 1, "sr": SR, "items": items,
                               "extra_voice": extra, "skipped": skipped},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, idx_path)
    summary(items, extra)
    print(f"\nindex written: {idx_path}")
    return 0


def process_extra(dirs, out, old_extra, dry):
    src_dir = dirs.training / "extra_voice"
    if not src_dir.is_dir():
        return []
    entries = []
    for p in sorted(q for q in src_dir.rglob("*")
                    if q.is_file() and q.suffix.lower() in EXTRA_EXT):
        rel = p.relative_to(dirs.app).as_posix()
        prev = old_extra.get(rel)
        if prev and (out / prev["file"]).exists():
            entries.append(prev)
            continue
        split = prev["split"] if prev else hash_split(rel)
        name = hashlib.sha1(rel.encode("utf-8")).hexdigest()[:12]
        dst = out / "extra" / split / f"{name}.wav"
        if dry:
            print(f"[dry] {rel}  -> extra/{split}/{name}.wav")
            continue
        try:
            convert(p, dst, 0)
            a, sr = load_wav(dst)
        except Exception as e:
            print(f"skip extra {rel}: {e}")
            continue
        dur = len(a) / sr
        if dur < 2.0:
            dst.unlink(missing_ok=True)
            print(f"skip extra {rel}: shorter than 2 s")
            continue
        entries.append({"file": f"extra/{split}/{name}.wav", "source": rel,
                        "split": split, "dur": round(dur, 2),
                        "active": round(wav_stats(a, sr)[1], 4)})
        print(f"extra {rel} -> {split}  {dur:.1f}s")
    return entries


def summary(items, extra):
    print("\nSummary")
    for s in SPLITS:
        its = [i for i in items if i["split"] == s]
        game = sum(i["dur"] for i in its) / 60
        disc = sum(i["dur"] * i["active"]["discord"] for i in its) / 60
        mic = sum(i["dur"] * i["active"]["mic"] for i in its) / 60
        print(f"  {s:5s} {len(its):2d} items | game {game:6.2f} min | "
              f"discord-active {disc:6.2f} min | mic-active {mic:6.2f} min")
    print(f"  extra {len(extra):2d} files | {sum(e['dur'] for e in extra) / 60:6.2f} min"
          f" | active {sum(e['dur'] * e['active'] for e in extra) / 60:6.2f} min")
    for s in ("test", "valid"):
        if not any(i["split"] == s for i in items):
            print(f"WARNING: {s} split is empty")


def main():
    ap = argparse.ArgumentParser(description="Build the voice-vs-game separation dataset.")
    ap.add_argument("--base", type=Path, default=None,
                    help="one folder holding everything (default: Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    ap.add_argument("--rebuild", action="store_true",
                    help="delete the dataset folder and recompute everything")
    args = ap.parse_args()
    return build(appdirs.resolve(args.base), args)


if __name__ == "__main__":
    sys.exit(main())
