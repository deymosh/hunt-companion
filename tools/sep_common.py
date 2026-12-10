"""Shared code for the voice/game separator (roadmap step 3): dataset access, synthetic mixes, metrics.

The dataset is built by tools/sep_dataset.py from OBS replays (track 1 = Hunt only, track 2 = Discord,
track 3 = mic) into <base>/training/dataset (layout documented there). A training example is
    mixture = game + voice
where `game` is a chunk of track 1 (so hunter screams count as GAME and must be kept) and `voice` is
a chunk of Discord and/or mic (or of extra speech files) from any replay of the same split.
Because the sources are mixed synthetically, the OBS tracks not being sample-aligned does not matter.
About 1 in 5 examples has no voice at all: that is what teaches the model to leave screams alone.

Caveat: the Discord track also carries a little of the friends' own game audio through their mics.
That is labelled "voice" here; with more data it averages out, and extra clean speech helps.
"""
from __future__ import annotations

import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hunt_companion import shorts as hs  # noqa: E402,F401 (re-exported to sep_train/sep_eval)

SR = 44100
P_NO_VOICE = 0.2           # share of examples with game only (scream retention)
SNR_DB = (-8.0, 10.0)      # voice level relative to game, dB
ACTIVE_DB = -45.0          # a 50 ms frame above this RMS counts as "active"


def dataset_dir(base: Path) -> Path:
    return base / "training" / "dataset"


def models_dir(base: Path) -> Path:
    return base / "models"


def wav_memmap(path: Path) -> np.ndarray:
    """Read-only (frames, channels) int16 view of a PCM16 WAV without loading it into RAM."""
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise ValueError(f"not a WAV file: {path}")
        channels = 2
        while True:
            chunk = f.read(8)
            if len(chunk) < 8:
                raise ValueError(f"no data chunk: {path}")
            cid, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
            if cid == b"fmt ":
                fmt = f.read(size)
                tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
                if tag != 1 or bits != 16 or rate != SR:
                    raise ValueError(f"expected PCM16 {SR} Hz: {path}")
            elif cid == b"data":
                offset = f.tell()
                n = min(size, path.stat().st_size - offset) // (2 * channels)
                return np.memmap(path, np.int16, "r", offset, (n, channels))
            else:
                f.seek(size + (size & 1), 1)


@dataclass
class Source:
    name: str
    audio: np.ndarray       # (frames, 2) int16 memmap
    active: np.ndarray = field(default=None)  # per-50ms-frame activity flags (voice sources)

    @property
    def frames(self) -> int:
        return len(self.audio)


def activity(x: np.ndarray, hop: int = SR // 20) -> np.ndarray:
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, bool)
    m = x[: n * hop].astype(np.float32).mean(1).reshape(n, hop) / 32768.0
    return np.sqrt((m * m).mean(1)) > 10 ** (ACTIVE_DB / 20)


class Pool:
    """All sources of one split, ready for random chunks."""

    def __init__(self, base: Path, split: str, use_extra: bool = True):
        root = dataset_dir(base)
        index_file = root / "index.json"
        if not index_file.exists():
            raise SystemExit(f"no dataset at {root} - run tools/sep_dataset.py first")
        index = json.loads(index_file.read_text(encoding="utf-8"))
        self.split = split
        self.game: list[Source] = []
        self.voice: list[Source] = []
        for it in index["items"]:
            if it["split"] != split:
                continue
            d = root / split / it["id"]
            self.game.append(Source(f"{it['id']}/game", wav_memmap(d / "game.wav")))
            for k in ("discord", "mic"):
                if it.get("active", {}).get(k, 0) > 0.01:   # skip silent mic/Discord tracks
                    a = wav_memmap(d / f"{k}.wav")
                    self.voice.append(Source(f"{it['id']}/{k}", a, activity(a)))
        if use_extra:
            for ev in index.get("extra_voice", []):
                if ev["split"] == split:
                    a = wav_memmap(root / ev["file"])
                    self.voice.append(Source(ev["file"], a, activity(a)))
        if not self.game:
            raise SystemExit(f"split {split!r} has no items")
        self.game_minutes = sum(s.frames for s in self.game) / SR / 60
        self.voice_minutes = sum(s.active.mean() * s.frames for s in self.voice) / SR / 60 if self.voice else 0.0

    def __repr__(self):
        return (f"<{self.split}: {len(self.game)} game ({self.game_minutes:.1f} min), "
                f"{len(self.voice)} voice sources ({self.voice_minutes:.1f} active min)>")

    @staticmethod
    def _chunk(rng: np.random.Generator, s: Source, n: int, want_active: bool) -> np.ndarray:
        """Random n-frame chunk as float32 (2, n); voice chunks prefer windows with speech."""
        best, best_score = 0, -1.0
        for _ in range(8 if want_active else 3):
            start = int(rng.integers(0, max(s.frames - n, 0) + 1))
            if want_active and s.active is not None and len(s.active):
                a = s.active[start // (SR // 20): (start + n) // (SR // 20) + 1]
                score = float(a.mean()) if len(a) else 0.0
            else:
                seg = s.audio[start:start + n:64].astype(np.float32)
                score = float(np.abs(seg).mean())
            if score > best_score:
                best, best_score = start, score
            if want_active and best_score > 0.3:
                break
        x = np.asarray(s.audio[best:best + n], dtype=np.float32).T / 32768.0
        if x.shape[1] < n:  # short source: loop it
            x = np.tile(x, (1, n // max(x.shape[1], 1) + 1))[:, :n]
        if rng.random() < 0.5:
            x = x[::-1]                     # swap channels
        if rng.random() < 0.5:
            x = -x                          # sign flip
        return np.ascontiguousarray(x)

    def example(self, rng: np.random.Generator, n: int, voice: bool | None = None):
        """(mixture, game, voice) float32 arrays of shape (2, n)."""
        game = self._chunk(rng, self.game[int(rng.integers(len(self.game)))], n, False)
        game *= 10 ** (rng.uniform(-6, 3) / 20)
        if voice is None:
            voice = rng.random() >= P_NO_VOICE
        v = np.zeros_like(game)
        if voice and self.voice:
            for _ in range(1 if rng.random() < 0.6 else 2):
                v += self._chunk(rng, self.voice[int(rng.integers(len(self.voice)))], n, True)
            gp, vp = rms(game), rms(v)
            if vp > 1e-6:
                v *= (gp / vp) * 10 ** (rng.uniform(*SNR_DB) / 20) if gp > 1e-6 else 0.1 / vp
        mix = game + v
        peak = float(np.abs(mix).max())
        if peak > 0.99:  # keep it a realistic, unclipped mix
            mix, game, v = mix / peak * 0.99, game / peak * 0.99, v / peak * 0.99
        return mix.astype(np.float32), game.astype(np.float32), v.astype(np.float32)

    def fixed_set(self, count: int, seconds: float, seed: int = 1234, no_voice_share: float = 0.3):
        """Deterministic examples (same dataset + seed -> same mixtures), for validation and tests."""
        rng = np.random.default_rng(seed)
        n = int(seconds * SR)
        k = int(round(count * no_voice_share))
        return [self.example(rng, n, voice=i >= k) for i in range(count)]


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def si_sdr(est: np.ndarray, ref: np.ndarray) -> float:
    """Scale-invariant SDR in dB (channels averaged). Higher is better."""
    est, ref = est.mean(0) - est.mean(), ref.mean(0) - ref.mean()
    a = float(est @ ref) / (float(ref @ ref) + 1e-12)
    t, e = a * ref, est - a * ref
    return 10 * np.log10((float(t @ t) + 1e-12) / (float(e @ e) + 1e-12))


def leak_db(voice_est: np.ndarray, game: np.ndarray, win: float = 0.5) -> tuple[float, float]:
    """For game-only input: how much of the game ended up in the 'voice' output (lower is better).
    Returns (overall dB, 90th percentile over 0.5 s windows): the percentile catches short events
    such as hunter screams that the overall number averages away."""
    v, g = voice_est.mean(0), game.mean(0)
    overall = 10 * np.log10((float(v @ v) + 1e-12) / (float(g @ g) + 1e-12))
    h = int(win * SR)
    n = len(g) // h
    if n == 0:
        return overall, overall
    ve = np.square(v[: n * h].reshape(n, h)).sum(1)
    ge = np.square(g[: n * h].reshape(n, h)).sum(1)
    loud = ge > ge.max() * 1e-3            # ignore near-silent windows
    ratios = 10 * np.log10((ve[loud] + 1e-12) / (ge[loud] + 1e-12)) if loud.any() else np.array([overall])
    return overall, float(np.percentile(ratios, 90))


def load_separator(name: str, base: Path, device: str):
    """'htdemucs_ft' (the base model) or a path to a .th checkpoint saved by sep_train.py.
    Returns a model whose sources are [drums, bass, other, vocals]; vocals = voice, the rest = game."""
    from demucs.pretrained import get_model
    from demucs.states import load_model
    p = Path(name)
    if p.suffix == ".th" and p.exists():
        m = load_model(p)
    elif name == "huntvoice":
        m = get_model("huntvoice", repo=models_dir(base))
    else:
        m = get_model(name)
    return m.to(device).eval()


def separate(model, mix: np.ndarray, device: str) -> tuple[np.ndarray, np.ndarray]:
    """(voice, game) estimates for a (2, n) mixture, the way the renderer uses Demucs (--two-stems vocals:
    'no_vocals' is the sum of the other stems). Normalised like demucs.separate."""
    import torch
    from demucs.apply import apply_model
    wav = torch.from_numpy(mix)
    ref = wav.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        out = apply_model(model, ((wav - mu) / sd)[None], device=device, shifts=1, split=True,
                          overlap=0.25, progress=False)[0]
    out = out * sd + mu
    vi = model.sources.index("vocals")
    voice = out[vi]
    game = out.sum(0) - voice
    return voice.cpu().numpy(), game.cpu().numpy()
