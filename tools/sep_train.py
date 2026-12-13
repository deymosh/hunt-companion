"""Fine-tune the Demucs vocals specialist into a "voice vs game" separator (roadmap step 3).

Starts from the vocals model inside htdemucs_ft (the one the renderer uses) and trains it on synthetic mixes
from tools/sep_dataset.py: game = OBS track 1 (screams included), voice = Discord/mic/extra speech.
The loss covers what the renderer actually uses with --two-stems vocals: the vocals output (voice) and the
sum of the other three outputs (game).

    venv\\Scripts\\python.exe tools\\sep_dataset.py              # (re)build the dataset from OBS replays
    venv\\Scripts\\python.exe tools\\sep_train.py --smoke        # 2 CPU steps: checks the whole pipeline
    venv\\Scripts\\python.exe tools\\sep_train.py                # real run (needs CUDA: setup.ps1 -Gpu)
    venv\\Scripts\\python.exe tools\\sep_train.py --resume RUN   # continue a run
    venv\\Scripts\\python.exe tools\\sep_eval.py --run RUN       # compare with the base model on the test split

Runs go to training\\runs\\<stamp>\\ in the app root (appdirs) (best.th = Demucs checkpoint, last.pt = resume state, log.jsonl).
Nothing is installed for the renderer here: sep_eval.py --install does that only if the run beats the base.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import torch

from sep_common import SR, Pool, si_sdr  # also puts the repo root on sys.path
from hunt_companion import appdirs


def batch(pool: Pool, rng, size: int, n: int, device: str):
    ex = [pool.example(rng, n) for _ in range(size)]
    mix, game, voice = (torch.from_numpy(np.stack(x)).to(device) for x in zip(*ex))
    return mix, game, voice


def loss_fn(out: torch.Tensor, vi: int, game: torch.Tensor, voice: torch.Tensor) -> torch.Tensor:
    v = out[:, vi]
    g = out.sum(1) - v
    return (v - voice).abs().mean() + (g - game).abs().mean()


@torch.no_grad()
def validate(model, fixed, vi: int, device: str, bs: int) -> dict:
    model.eval()
    losses, sdr_game, leak = [], [], []
    for i in range(0, len(fixed), bs):
        mix, game, voice = (torch.from_numpy(np.stack(x)).to(device) for x in zip(*fixed[i:i + bs]))
        out = model(mix)
        losses.append(float(loss_fn(out, vi, game, voice)) * len(mix))
        for k in range(len(mix)):
            v_est = out[k, vi].float().cpu().numpy()
            g_est = out[k].sum(0).float().cpu().numpy() - v_est
            if float(voice[k].abs().max()) > 0:
                sdr_game.append(si_sdr(g_est, game[k].cpu().numpy()))
            else:  # game only: energy wrongly sent to "voice", relative to the game
                g = game[k].cpu().numpy()
                leak.append(10 * math.log10((float((v_est ** 2).sum()) + 1e-12) / (float((g ** 2).sum()) + 1e-12)))
    model.train()
    return {"loss": sum(losses) / len(fixed), "game_sisdr": float(np.mean(sdr_game)) if sdr_game else None,
            "leak_db": float(np.mean(leak)) if leak else None}


def save_demucs(model, args, path: Path) -> Path:
    """Demucs package (same format as the downloaded models): loadable by demucs.states.load_model."""
    from demucs.states import serialize_model
    from omegaconf import OmegaConf
    pkg = serialize_model(model, OmegaConf.create({k: str(v) for k, v in vars(args).items()}), half=True)
    torch.save(pkg, path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, default=None,
                    help="one folder holding everything (default: Videos\\Hunt Clips + %%LOCALAPPDATA%%\\HuntCompanion)")
    ap.add_argument("--steps", type=int, default=6000, help="optimizer steps")
    ap.add_argument("--batch", type=int, default=2, help="examples per forward pass")
    ap.add_argument("--accum", type=int, default=4, help="gradient accumulation (effective batch = batch*accum)")
    ap.add_argument("--lr", type=float, default=3e-5, help="low on purpose: fine-tuning, not training")
    ap.add_argument("--seconds", type=float, default=0, help="example length (default: the model's 7.8 s)")
    ap.add_argument("--valid-every", type=int, default=250)
    ap.add_argument("--valid-n", type=int, default=32, help="fixed validation mixtures")
    ap.add_argument("--no-extra", action="store_true", help="ignore extra speech files")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--resume", help="run folder name (or path) to continue")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--smoke", action="store_true", help="2 tiny CPU steps to check the pipeline, no real training")
    args = ap.parse_args()
    dirs = appdirs.resolve(args.base)

    device = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    if args.smoke:
        args.steps, args.batch, args.accum, args.valid_every, args.valid_n = 2, 1, 1, 2, 2
        args.seconds = args.seconds or 2.0
    elif device == "cpu":
        raise SystemExit("training on CPU would take days: run setup.ps1 -Gpu (CUDA PyTorch) first, "
                         "or use --smoke to only test the pipeline")

    train, valid = Pool(dirs, "train", not args.no_extra), Pool(dirs, "valid", not args.no_extra)
    print(f"data: {train}\n      {valid}")
    if not train.voice:
        raise SystemExit("no voice sources in the train split (no Discord/mic activity, no extra speech)")

    from demucs.pretrained import get_model
    bag = get_model("htdemucs_ft")
    vi_bag = bag.sources.index("vocals")
    # the bag's weight matrix says which specialist owns which source
    spec = max(range(len(bag.models)), key=lambda i: bag.weights[i][vi_bag])  # noqa: F821 (max() runs before the del below)
    model = copy.deepcopy(bag.models[spec]).to(device)
    del bag
    vi = model.sources.index("vocals")
    n = int((args.seconds or float(model.segment)) * SR)

    runs = dirs.training / "runs"
    if args.resume:
        run = Path(args.resume) if Path(args.resume).is_absolute() else runs / args.resume
        state = torch.load(run / "last.pt", map_location=device)
        model.load_state_dict(state["model"])
    else:
        run = runs / (datetime.now().strftime("%Y%m%d_%H%M%S") + ("_smoke" if args.smoke else ""))
        state = None
    run.mkdir(parents=True, exist_ok=True)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    step, best = 0, float("inf")
    if state:
        opt.load_state_dict(state["opt"])
        step, best = state["step"], state["best"]
    rng = np.random.default_rng(args.seed + step)
    fixed = valid.fixed_set(args.valid_n, n / SR)
    log = open(run / "log.jsonl", "a", encoding="utf-8")

    if step == 0:
        v = validate(model, fixed, vi, device, args.batch)
        print(f"base model on valid: {v}")
        log.write(json.dumps({"step": 0, **v}) + "\n")
        best = v["loss"]
        save_demucs(model, args, run / "best.th")

    model.train()
    t0, running = time.time(), []
    while step < args.steps:
        opt.zero_grad(set_to_none=True)
        for _ in range(args.accum):
            mix, game, voice = batch(train, rng, args.batch, n, device)
            loss = loss_fn(model(mix), vi, game, voice) / args.accum
            loss.backward()
            running.append(float(loss) * args.accum)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
        # cosine decay to 10 % of the start rate
        for g in opt.param_groups:
            g["lr"] = args.lr * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * step / max(args.steps, 1))))
        opt.step()
        step += 1
        if step % 25 == 0 or args.smoke:
            rate = step / max(time.time() - t0, 1e-6) if not state else 0
            print(f"step {step}/{args.steps} train {np.mean(running[-25 * args.accum:]):.5f}"
                  + (f"  ({rate:.2f} steps/s)" if rate else ""), flush=True)
        if step % args.valid_every == 0 or step == args.steps:
            v = validate(model, fixed, vi, device, args.batch)
            better = v["loss"] < best
            print(f"  valid {v}{'  * best' if better else ''}", flush=True)
            log.write(json.dumps({"step": step, "train": float(np.mean(running)), **v}) + "\n")
            log.flush()
            running = []
            if better:
                best = v["loss"]
                save_demucs(model, args, run / "best.th")
            torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "step": step, "best": best},
                       run / "last.pt")
    print(f"done: {run}\n  best valid loss {best:.5f} -> {run / 'best.th'}\n"
          f"  next: venv\\Scripts\\python.exe tools\\sep_eval.py --run {run.name}")


if __name__ == "__main__":
    main()
