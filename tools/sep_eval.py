"""Compare separators on the held-out TEST split (roadmap step 3) and optionally install the winner.

Both models are run exactly like the renderer runs Demucs (--two-stems vocals: voice = "vocals",
game = sum of the other stems) on the same deterministic synthetic mixtures:
  - voiced mixes (game + Discord/mic):  game SI-SDR  -> how cleanly voices are removed   (higher = better)
                                        voice SI-SDR -> how well the voice is isolated   (higher = better)
  - game-only mixes:                    leak dB, p90 -> game (incl. hunter screams) wrongly removed as voice
                                                        (lower = better; p90 over 0.5 s windows catches screams)

    venv\\Scripts\\python.exe tools\\sep_eval.py                       # base model only (baseline numbers)
    venv\\Scripts\\python.exe tools\\sep_eval.py --run 20261210_120000 # base vs that run's best.th
    ... --install       copy the run to models\\ in the app root (appdirs) as "huntvoice" if it beats the base (see GATE)
    ... --wavs 4        also write 4 example mixes + outputs per model to listen to

Results: training\\eval\\<stamp>.json in the app root (appdirs)
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from sep_common import SR, Pool, leak_db, load_separator, models_dir, separate, si_sdr  # adds the repo root to sys.path
from hunt_companion import appdirs

# The fine-tuned model is installed only if it removes voices at least as well as the base
# and does not remove more game audio (screams) than the base.
GATE = {"game_sisdr_min_gain": 0.0, "leak_p90_max_worse": 0.5}


def write_wav(path: Path, x: np.ndarray):
    y = (np.clip(x, -1, 1).T * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(y.tobytes())


def evaluate(name: str, model, fixed, device: str, wav_dir: Path | None, n_wavs: int) -> dict:
    game_sdr, voice_sdr, leak, leak90 = [], [], [], []
    t0 = time.time()
    for i, (mix, game, voice) in enumerate(fixed):
        v_est, g_est = separate(model, mix, device)
        if np.abs(voice).max() > 0:
            game_sdr.append(si_sdr(g_est, game))
            voice_sdr.append(si_sdr(v_est, voice))
        else:
            a, b = leak_db(v_est, game)
            leak.append(a), leak90.append(b)
        if wav_dir and i < n_wavs:
            write_wav(wav_dir / f"{i:02d}_mix.wav", mix)
            write_wav(wav_dir / f"{i:02d}_{name}_game.wav", g_est)
        print(f"\r  {name}: {i + 1}/{len(fixed)}", end="", flush=True)
    print(f"  ({time.time() - t0:.0f} s)")
    f = lambda xs: round(float(np.mean(xs)), 2) if xs else None
    return {"game_sisdr": f(game_sdr), "voice_sisdr": f(voice_sdr), "leak_db": f(leak), "leak_p90_db": f(leak90),
            "n_voiced": len(game_sdr), "n_game_only": len(leak)}


def install(dirs: appdirs.Dirs, best: Path, run_name: str) -> Path:
    """Put the checkpoint in a Demucs local repo as bag 'huntvoice' (demucs --repo <dir> -n huntvoice)."""
    d = models_dir(dirs)
    d.mkdir(parents=True, exist_ok=True)
    old = d / "old"
    for p in d.glob("*.th"):  # one model per signature in a repo: keep earlier ones aside
        old.mkdir(exist_ok=True)
        shutil.move(str(p), str(old / p.name))
    sig = "hv" + run_name.replace("-", "").replace("_", "")  # no '-': demucs would read it as a checksum
    shutil.copy2(best, d / f"{sig}.th")
    (d / "huntvoice.yaml").write_text(f"models: ['{sig}']\n", encoding="utf-8")
    return d / f"{sig}.th"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, default=None,
                    help="one folder holding everything (default: Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion)")
    ap.add_argument("--run", help="training run folder name (or path) whose best.th is compared")
    ap.add_argument("--model", action="append", help="extra model: .th path or 'huntvoice' (installed one)")
    ap.add_argument("--split", default="test")
    ap.add_argument("--count", type=int, default=40, help="fixed mixtures (30 %% game only)")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--wavs", type=int, default=0, help="write N examples per model to listen to")
    ap.add_argument("--install", action="store_true", help="install --run as 'huntvoice' if it passes the gate")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()
    dirs = appdirs.resolve(args.base)

    import torch
    device = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    pool = Pool(dirs, args.split)
    print(f"test data: {pool}  device: {device}")
    if pool.game_minutes < 2 or not pool.voice:
        print("! the test split is very small - numbers will be noisy until more replays are recorded")
    fixed = pool.fixed_set(args.count, args.seconds, args.seed)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = dirs.training / "eval"
    wav_dir = out_dir / f"{stamp}_wavs" if args.wavs else None
    if wav_dir:
        wav_dir.mkdir(parents=True, exist_ok=True)

    candidates = [("base", "htdemucs_ft")]
    best = None
    if args.run:
        run = Path(args.run) if Path(args.run).is_absolute() else dirs.training / "runs" / args.run
        best = run / "best.th"
        if not best.exists():
            raise SystemExit(f"no best.th in {run}")
        candidates.append(("run", str(best)))
    for i, m in enumerate(args.model or []):
        candidates.append((f"model{i + 1}", m))

    results = {}
    for name, spec in candidates:
        model = load_separator(spec, dirs, device)
        results[name] = {"model": spec, **evaluate(name, model, fixed, device, wav_dir, args.wavs)}
        del model

    print(f"\n{'':8}{'game SI-SDR':>13}{'voice SI-SDR':>14}{'leak dB':>10}{'leak p90':>10}")
    for name, r in results.items():
        print(f"{name:8}{r['game_sisdr']!s:>13}{r['voice_sisdr']!s:>14}{r['leak_db']!s:>10}{r['leak_p90_db']!s:>10}")

    verdict = None
    if "run" in results:
        b, r = results["base"], results["run"]
        ok_sdr = b["game_sisdr"] is None or r["game_sisdr"] >= b["game_sisdr"] + GATE["game_sisdr_min_gain"]
        ok_leak = b["leak_p90_db"] is None or r["leak_p90_db"] <= b["leak_p90_db"] + GATE["leak_p90_max_worse"]
        verdict = "better" if ok_sdr and ok_leak else "not better"
        print(f"\nrun vs base: {verdict} (voice removal {'ok' if ok_sdr else 'WORSE'}, "
              f"scream retention {'ok' if ok_leak else 'WORSE'})")
        if args.install:
            if verdict == "better":
                print(f"installed -> {install(dirs, best, run.name)}  "
                      "(enable it with config separator = huntvoice)")
            else:
                print("not installed: it does not pass the gate")

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{stamp}.json").write_text(json.dumps(
        {"split": args.split, "count": args.count, "seconds": args.seconds, "seed": args.seed,
         "test_minutes": round(pool.game_minutes, 2), "results": results, "verdict": verdict, "gate": GATE},
        indent=1), encoding="utf-8")
    print(f"results -> {out_dir / f'{stamp}.json'}" + (f"\nexamples -> {wav_dir}" if wav_dir else ""))


if __name__ == "__main__":
    main()
