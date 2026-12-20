"""Compare speech-to-text settings on calls you already recorded.

  python -m cafe_agent.stt_compare                                  # every run with audio and a reference
  python -m cafe_agent.stt_compare --ref 85cc86=S02 --ref 72878a=S03
  python -m cafe_agent.stt_compare --settings current,flux,assemblyai --csv stt.csv

Each run's customer audio is transcribed again with every setting, and each transcript is scored
against what was really said. Lower WER (word error rate) is better; "missed" counts key words
(menu items, sizes, "that's it") that were said but not heard.

What was really said (the reference), first match wins:
  1. logs/<run>.txt   what you actually said, typed by you after listening to logs/<run>.ogg (most accurate)
  2. --ref ID=S02     a script from tests/audio/SCRIPTS.md (or LIVE), or --ref ID="the words you said"
  3. the run's label, if it starts with a script id ("S02 noise=on")
Runs with no reference are skipped.

The "live" row is what the call heard at the time. Compare it with "current": both use the same
settings, so if their scores are close, the replay is faithful and the other rows can be trusted.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .audio import CUSTOMER, audio_path_for, load_channel
from .events import read_jsonl
from .menu import default_catalog
from .stt_replay import RATE, Line, live_lines, replay
from .wer import score, script_lines

LOG_DIR = Path(os.getenv("CALL_LOG_DIR", "logs"))
SCRIPT_ID = re.compile(r"^\s*(S\d{1,2}|LIVE)\b", re.I)

# name -> (model, endpointing_ms, keyterms)
SETTINGS: dict[str, tuple[str, int | None, bool]] = {
    "current": ("deepgram/nova-3", 300, True),
    "25ms": ("deepgram/nova-3", 25, True),
    "no-keyterms": ("deepgram/nova-3", 300, False),
    "flux": ("deepgram/flux-general-en", None, True),
    "assemblyai": ("assemblyai/universal-3-5-pro", None, True),
    "speechmatics": ("speechmatics/enhanced", None, True),
}


@dataclass
class Run:
    log: Path
    reference: str
    ref_source: str
    live: list[Line]
    results: dict[str, tuple[float, int, int, list[str]] | str] = field(default_factory=dict)  # name -> score or error

    @property
    def short(self) -> str:
        m = re.search(r"\d{4}(\d\d)(\d\d)T(\d\d)(\d\d)\d\d_([0-9a-f]{6})", self.log.name)
        return f"{m[1]}-{m[2]} {m[3]}:{m[4]} {m[5]}" if m else self.log.stem[:18]


def resolve_reference(log: Path, refs: dict[str, str]) -> tuple[str, str] | None:
    typed = log.with_suffix(".txt")
    if typed.exists() and typed.read_text().strip():
        return typed.read_text().strip(), "typed"
    for key, value in refs.items():
        if key in log.name:
            return _expand(value), value if SCRIPT_ID.match(value) else "--ref text"
    start = next((e for e in read_jsonl(log) if e.type == "call.start"), None)
    label = (start.data.get("label") if start else "") or ""
    if m := SCRIPT_ID.match(label):
        return _expand(m[1]), m[1].upper()
    return None


def _expand(ref: str) -> str:
    m = SCRIPT_ID.match(ref)
    return " ".join(script_lines(m[1])) if m and m.end() == len(ref.strip()) else ref


def collect(folder: Path, refs: dict[str, str], only: list[str]) -> tuple[list[Run], list[str]]:
    runs, skipped = [], []
    for log in sorted(folder.glob("*.jsonl")):
        if only and not any(o in log.name for o in only):
            continue
        if not audio_path_for(log).exists():
            skipped.append(f"{log.name}: no audio")
            continue
        ref = resolve_reference(log, refs)
        if ref is None:
            skipped.append(f"{log.name}: no reference (add logs/{log.stem}.txt or --ref)")
            continue
        runs.append(Run(log, ref[0], ref[1], live_lines(log)))
    return runs, skipped


def score_lines(run: Run, lines: list[Line], terms: list[str]):
    s = score(run.reference, " ".join(l.text for l in lines), terms)
    return (s.wer, s.errors, s.ref_words, s.missed_terms)


async def compare(runs: list[Run], names: list[str], speed: float, parallel: int) -> None:
    import aiohttp

    from .stt import make_stt

    catalog = default_catalog()
    terms = catalog.keyterms()
    for r in runs:
        r.results["live"] = score_lines(r, r.live, terms)
    sem = asyncio.Semaphore(parallel)
    audio = {r.log: load_channel(audio_path_for(r.log), CUSTOMER, RATE) for r in runs}

    async with aiohttp.ClientSession() as http:
        async def one(r: Run, name: str):
            model, endpointing, keyterms = SETTINGS[name]
            async with sem:
                try:
                    stt = make_stt(catalog, model=model, endpointing_ms=endpointing, keyterms=keyterms,
                                   http_session=http)
                    lines = await asyncio.wait_for(replay(audio[r.log], stt, speed=speed), timeout=900)
                    r.results[name] = score_lines(r, lines, terms)
                except Exception as e:  # one failing model shouldn't sink the whole comparison
                    r.results[name] = f"error: {type(e).__name__}: {str(e)[:80]}"
                print(f"  {r.short}  {name:<13} {_cell(r.results[name])}", flush=True)

        await asyncio.gather(*(one(r, n) for r in runs for n in names))


def _cell(res) -> str:
    return "ERR" if isinstance(res, str) else f"{res[0]:6.1%}"


def report(runs: list[Run], names: list[str], csv_path: Path | None) -> None:
    cols = ["live", *names]
    print("\nWER per run (lower is better)")
    print(f"{'run':<18} {'ref':<10} " + " ".join(f"{c:>12}" for c in cols))
    for r in runs:
        print(f"{r.short:<18} {r.ref_source[:10]:<10} " + " ".join(f"{_cell(r.results.get(c, 'n/a')):>12}" for c in cols))

    print("\nOVERALL (all runs pooled)")
    print(f"{'setting':<13} {'WER':>7} {'errors':>7} {'words':>6} {'missed key words':>17}  runs")
    for c in cols:
        ok = [r.results[c] for r in runs if not isinstance(r.results.get(c, "x"), str)]
        errs = [r.results[c] for r in runs if isinstance(r.results.get(c), str)]
        if not ok:
            print(f"{c:<13} {'-':>7}  {errs[0] if errs else 'not run'}")
            continue
        e, w = sum(x[1] for x in ok), sum(x[2] for x in ok)
        missed = sum(len(x[3]) for x in ok)
        print(f"{c:<13} {e / w if w else 0:7.1%} {e:>7} {w:>6} {missed:>17}  {len(ok)}/{len(runs)}")

    for r in runs:
        errs = {c: v for c, v in r.results.items() if isinstance(v, str)}
        for c, v in errs.items():
            print(f"  {r.short} {c}: {v}")

    if csv_path:
        with open(csv_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["run", "file", "reference_source", "setting", "wer", "errors", "ref_words", "missed_key_words"])
            for r in runs:
                for c in cols:
                    v = r.results.get(c)
                    if isinstance(v, tuple):
                        w.writerow([r.short, r.log.name, r.ref_source, c, round(v[0], 4), v[1], v[2], "; ".join(v[3])])
                    else:
                        w.writerow([r.short, r.log.name, r.ref_source, c, "", "", "", v or ""])
        print(f"\nwrote {csv_path}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="*", help="only these runs (call id or time); default: all with audio + reference")
    p.add_argument("--ref", action="append", default=[], metavar="ID=S02",
                   help='reference for a run: a script id or the words said, e.g. 85cc86=S02 or 5c2e38="a large matcha..."')
    p.add_argument("--settings", default="current,25ms,no-keyterms,flux,assemblyai",
                   help=f"comma list from: {', '.join(SETTINGS)} (or 'all')")
    p.add_argument("--speed", type=float, default=1.0,
                   help="feed speed: 1 = real time like a live call (default), 2 = twice as fast, 0 = all at once")
    p.add_argument("--parallel", type=int, default=8, help="transcriptions at once (default 8)")
    p.add_argument("--csv", type=Path)
    p.add_argument("--dir", type=Path, default=LOG_DIR)
    a = p.parse_args(argv)

    names = list(SETTINGS) if a.settings == "all" else [s.strip() for s in a.settings.split(",") if s.strip()]
    if bad := [n for n in names if n not in SETTINGS]:
        raise SystemExit(f"unknown setting(s) {bad}; choose from {', '.join(SETTINGS)}")
    refs = {}
    for r in a.ref:
        if "=" not in r:
            raise SystemExit(f"--ref needs ID=REFERENCE, got {r!r}")
        k, v = r.split("=", 1)
        refs[k.strip()] = v.strip()

    runs, skipped = collect(a.dir, refs, a.runs)
    for s in skipped:
        print(f"skip  {s}")
    if not runs:
        raise SystemExit("nothing to compare: no run has both audio and a reference")
    if any(SETTINGS[n][0] == "deepgram/nova-3" for n in names) and not os.getenv("DEEPGRAM_API_KEY"):
        print("note: no DEEPGRAM_API_KEY, so nova-3 settings go through LiveKit Inference")
    if any(SETTINGS[n][0] != "deepgram/nova-3" for n in names) and not os.getenv("LIVEKIT_API_KEY"):
        print("note: LIVEKIT_API_KEY/SECRET/URL not set; non-Deepgram settings will error")
    minutes = sum(len(load_channel(audio_path_for(r.log), CUSTOMER, RATE)) for r in runs) / RATE / 60
    print(f"comparing {len(runs)} run(s), {minutes:.1f} min of audio, x {len(names)} setting(s) "
          f"= {minutes * len(names):.0f} min transcribed (billed by the provider)\n")
    jobs = len(runs) * len(names)
    waves = -(-jobs // max(1, a.parallel))
    longest = max(len(load_channel(audio_path_for(r.log), CUSTOMER, RATE)) for r in runs) / RATE / 60
    if a.speed > 0:
        print(f"feeding at {a.speed:g}x real time: about {waves * longest / a.speed:.0f} min to finish\n")
    asyncio.run(compare(runs, names, a.speed, a.parallel))
    report(runs, names, a.csv)
    return 0


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    sys.exit(main())
