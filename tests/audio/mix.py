#!/usr/bin/env python3
"""Mix café noise into clean recordings at fixed SNRs, reproducibly.

Usage:
  python mix.py --raw raw/ --noise noise/cafe_bed.wav \
      --events noise/events/ --snr 20 10 5 0 --out mixed/ --seed 42

  raw/      clean clips named s01_c01_t1.wav ...
  --noise   one or more long café ambience files (looped if shorter than a clip)
  --events  optional folder of short transients (cup clinks, grinder, steam wand)
  --snr     target speech-to-noise ratios in dB (bed + events combined)

Output: mixed/<snr>dB/<clip>.wav plus mixed/mix_log.json recording every
random choice, so any run can be reproduced exactly.

Requires: pip install numpy soundfile
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48_000


def load_mono(path: Path, sr: int = SR) -> np.ndarray:
    audio, file_sr = sf.read(path, dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if file_sr != sr:  # simple linear resample; fine for noise/test purposes
        n_out = int(len(audio) * sr / file_sr)
        audio = np.interp(np.linspace(0, len(audio) - 1, n_out),
                          np.arange(len(audio)), audio).astype("float32")
    return audio


def active_rms(x: np.ndarray, sr: int = SR, frame_ms: int = 20, floor_db: float = -35.0) -> float:
    """RMS over speech-active frames only, so leading/trailing silence doesn't skew SNR."""
    n = int(sr * frame_ms / 1000)
    frames = x[: len(x) // n * n].reshape(-1, n)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    thresh = rms.max() * 10 ** (floor_db / 20)
    active = rms[rms >= thresh]
    return float(np.sqrt((active ** 2).mean())) if len(active) else float(rms.mean())


def rms(x: np.ndarray) -> float:
    return float(np.sqrt((x ** 2).mean() + 1e-12))


def noise_segment(bed: np.ndarray, length: int, rng: random.Random) -> tuple[np.ndarray, int]:
    if len(bed) < length:
        bed = np.tile(bed, length // len(bed) + 1)
    start = rng.randrange(0, len(bed) - length + 1)
    return bed[start:start + length].copy(), start


def add_events(noise: np.ndarray, events: list[tuple[str, np.ndarray]], rng: random.Random,
               per_10s: float, level_db: float) -> list[dict]:
    """Overlay transients at random times, level_db relative to the bed RMS."""
    log = []
    if not events:
        return log
    count = max(0, round(len(noise) / SR / 10 * per_10s + rng.uniform(-0.5, 0.5)))
    bed_rms = rms(noise)
    for _ in range(count):
        name, ev = rng.choice(events)
        ev = ev[: len(noise)]
        pos = rng.randrange(0, len(noise) - len(ev) + 1)
        gain = bed_rms * 10 ** (level_db / 20) / rms(ev)
        noise[pos:pos + len(ev)] += ev * gain
        log.append({"event": name, "pos_s": round(pos / SR, 3), "gain": round(gain, 4)})
    return log


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--noise", type=Path, nargs="+", required=True)
    p.add_argument("--events", type=Path)
    p.add_argument("--snr", type=float, nargs="+", default=[20, 10, 5, 0])
    p.add_argument("--out", type=Path, default=Path("mixed"))
    p.add_argument("--events-per-10s", type=float, default=1.5)
    p.add_argument("--event-level-db", type=float, default=6.0,
                   help="transient loudness relative to the ambience bed")
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    beds = [(f.name, load_mono(f)) for f in args.noise]
    events = [(f.name, load_mono(f)) for f in sorted(args.events.glob("*.wav"))] if args.events else []
    clips = sorted(args.raw.glob("*.wav"))
    if not clips:
        raise SystemExit(f"no .wav files in {args.raw}")

    mix_log = {"seed": args.seed, "sr": SR, "clips": []}
    for clip_path in clips:
        # Seed per clip so adding/removing a clip doesn't change the others' noise.
        rng = random.Random(f"{args.seed}:{clip_path.name}")
        speech = load_mono(clip_path)
        s_rms = active_rms(speech)
        bed_name, bed = rng.choice(beds)
        base_noise, offset = noise_segment(bed, len(speech), rng)
        ev_log = add_events(base_noise, events, rng, args.events_per_10s, args.event_level_db)
        n_rms = rms(base_noise)

        entry = {"clip": clip_path.name, "bed": bed_name, "bed_offset_s": round(offset / SR, 3),
                 "events": ev_log, "speech_active_rms": round(s_rms, 6), "outputs": {}}
        for snr in args.snr:
            noise = base_noise * (s_rms / (n_rms * 10 ** (snr / 20)))
            mix = speech + noise
            peak = float(np.abs(mix).max())
            scale = 0.98 / peak if peak > 0.98 else 1.0  # scale both together: SNR unchanged
            mix *= scale
            out_dir = args.out / f"{snr:g}dB"
            out_dir.mkdir(parents=True, exist_ok=True)
            sf.write(out_dir / clip_path.name, mix, SR, subtype="PCM_16")
            measured = 20 * np.log10(s_rms / rms(noise))
            entry["outputs"][f"{snr:g}dB"] = {"measured_snr_db": round(float(measured), 2),
                                              "limiter_scale": round(scale, 4)}
        mix_log["clips"].append(entry)
        print(f"{clip_path.name}: bed={bed_name}@{offset / SR:.1f}s events={len(ev_log)}")

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "mix_log.json").write_text(json.dumps(mix_log, indent=2))
    print(f"\n{len(clips)} clips x {len(args.snr)} SNRs -> {args.out}/")


if __name__ == "__main__":
    main()
