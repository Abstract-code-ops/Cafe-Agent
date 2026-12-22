"""Compare speech-to-text settings on calls you already recorded.

  python -m cafe_agent.stt_compare                                  # every run with audio and a reference
  python -m cafe_agent.stt_compare --ref 85cc86=S02 --ref 72878a=S03
  python -m cafe_agent.stt_compare --settings current,flux,assemblyai --csv stt.csv
  python -m cafe_agent.stt_compare --transcribe-only 85cc86        # just transcribe (the agent does this after each call)

Transcripts are saved in logs/<run>.stt.json, so each run is transcribed (and billed) once per
setting: change a reference or rerun the report and nothing is sent again. --refresh redoes them.

Each run's customer audio is transcribed again with every setting (all of them by default), and each transcript is scored
against what was really said. "missed" is the share of your words heard wrong or not at all (lower is
better); "extra words" were heard but never said (background talk, echo); "missed key words" counts
menu items, sizes and "that's it" that were said but not heard. WER mixes missed and extra.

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
import json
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
        return short_name(self.log)


def short_name(log: Path) -> str:
    m = re.search(r"\d{4}(\d\d)(\d\d)T(\d\d)(\d\d)\d\d_([0-9a-f]{6})", log.name)
    return f"{m[1]}-{m[2]} {m[3]}:{m[4]} {m[5]}" if m else log.stem[:18]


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
    return (s.miss_rate, s.errors, s.ref_words, s.missed_terms, s.missed_words, s.extra_words)


def cache_path(log: Path) -> Path:
    return log.with_name(log.stem + ".stt.json")


def load_cache(log: Path) -> dict:
    try:
        return json.loads(cache_path(log).read_text())
    except (OSError, ValueError):
        return {}


def save_cache(log: Path, cache: dict) -> None:
    tmp = cache_path(log).with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, indent=1))
    tmp.replace(cache_path(log))


def _params(name: str) -> dict:
    model, endpointing, keyterms = SETTINGS[name]
    return {"model": model, "endpointing_ms": endpointing, "keyterms": keyterms}


def cached(cache: dict, name: str) -> list[Line] | None:
    """The saved transcript for this setting, if it was made with the same model and options."""
    entry = cache.get(name)
    if not entry or "lines" not in entry or any(entry.get(k) != v for k, v in _params(name).items()):
        return None
    return [Line(at, text) for at, text in entry["lines"]]


async def transcribe(logs: list[Path], names: list[str], speed: float, parallel: int,
                     refresh: bool = False) -> dict[tuple[Path, str], list[Line] | str]:
    """Transcribe each run with each setting, reusing logs/<run>.stt.json. Returns lines or an error."""
    import aiohttp

    from . import stt as stt_mod

    catalog = default_catalog()
    caches = {log: ({} if refresh else load_cache(log)) for log in logs}
    results: dict[tuple[Path, str], list[Line] | str] = {}
    todo = []
    for log in logs:
        for name in names:
            lines = cached(caches[log], name)
            if lines is None:
                todo.append((log, name))
            else:
                results[(log, name)] = lines
    if results:
        print(f"{len(results)} transcript(s) already saved, {len(todo)} to make")
    if not todo:
        return results

    sem = asyncio.Semaphore(max(1, parallel))
    audio = {log: load_channel(audio_path_for(log), CUSTOMER, RATE) for log in {l for l, _ in todo}}
    if speed > 0:
        waves = -(-len(todo) // max(1, parallel))
        longest = max(len(a) for a in audio.values()) / RATE / 60
        print(f"feeding at {speed:g}x real time: about {waves * longest / speed:.0f} min to finish", flush=True)

    async with aiohttp.ClientSession() as http:
        async def one(log: Path, name: str):
            model, endpointing, keyterms = SETTINGS[name]
            async with sem:
                try:
                    stt = stt_mod.make_stt(catalog, model=model, endpointing_ms=endpointing, keyterms=keyterms,
                                           http_session=http)
                    lines = await asyncio.wait_for(replay(audio[log], stt, speed=speed), timeout=900)
                    results[(log, name)] = lines
                    caches[log][name] = {**_params(name), "lines": [[round(l.at_ms), l.text] for l in lines]}
                except Exception as e:  # one failing model shouldn't sink the whole comparison
                    results[(log, name)] = f"error: {type(e).__name__}: {str(e)[:80]}"
                    caches[log][name] = {**_params(name), "error": results[(log, name)]}
                save_cache(log, caches[log])
            heard = results[(log, name)]
            print(f"  {short_name(log)}  {name:<13} "
                  f"{heard if isinstance(heard, str) else ' '.join(l.text for l in heard)[:70] or '(nothing)'}",
                  flush=True)

        await asyncio.gather(*(one(log, n) for log, n in todo))
    return results


async def compare(runs: list[Run], names: list[str], speed: float, parallel: int, refresh: bool = False) -> None:
    terms = default_catalog().keyterms()
    heard = await transcribe([r.log for r in runs], names, speed, parallel, refresh)
    for r in runs:
        r.results["live"] = score_lines(r, r.live, terms)
        for name in names:
            res = heard[(r.log, name)]
            r.results[name] = res if isinstance(res, str) else score_lines(r, res, terms)


def _cell(res) -> str:
    return "ERR" if isinstance(res, str) else f"{res[0]:6.1%}"


def report(runs: list[Run], names: list[str], csv_path: Path | None) -> None:
    cols = ["live", *names]
    print("\nMISSED per run: share of your words that didn't come through (lower is better)")
    print(f"{'run':<18} {'ref':<10} " + " ".join(f"{c:>12}" for c in cols))
    for r in runs:
        print(f"{r.short:<18} {r.ref_source[:10]:<10} " + " ".join(f"{_cell(r.results.get(c, 'n/a')):>12}" for c in cols))

    print("\nOVERALL (all runs pooled)")
    print(f"{'setting':<13} {'missed':>7} {'of words':>9} {'extra words':>12} {'WER':>7} {'missed key words':>17}  runs")
    for c in cols:
        ok = [r.results[c] for r in runs if not isinstance(r.results.get(c, "x"), str)]
        errs = [r.results[c] for r in runs if isinstance(r.results.get(c), str)]
        if not ok:
            print(f"{c:<13} {'-':>7}  {errs[0] if errs else 'not run'}")
            continue
        e, w = sum(x[1] for x in ok), sum(x[2] for x in ok)
        miss, extra = sum(x[4] for x in ok), sum(x[5] for x in ok)
        keys = sum(len(x[3]) for x in ok)
        print(f"{c:<13} {miss / w if w else 0:7.1%} {f'{miss}/{w}':>9} {extra:>12} {e / w if w else 0:7.1%} "
              f"{keys:>17}  {len(ok)}/{len(runs)}")
    print("\nmissed = your words heard wrong or not at all. extra words = words nobody in the script said:\n"
          "background chatter, the agent's voice leaking into your mic, or you going off script.\n"
          "Choose on missed + missed key words; many extra words in every column means a noisy room or echo.")

    for r in runs:
        errs = {c: v for c, v in r.results.items() if isinstance(v, str)}
        for c, v in errs.items():
            print(f"  {r.short} {c}: {v}")

    if csv_path:
        with open(csv_path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["run", "file", "reference_source", "setting", "missed_rate", "missed_words", "extra_words",
                        "ref_words", "wer", "missed_key_words"])
            for r in runs:
                for c in cols:
                    v = r.results.get(c)
                    if isinstance(v, tuple):
                        w.writerow([r.short, r.log.name, r.ref_source, c, round(v[0], 4), v[4], v[5], v[2],
                                    round(v[1] / v[2], 4) if v[2] else 0, "; ".join(v[3])])
                    else:
                        w.writerow([r.short, r.log.name, r.ref_source, c, "", "", "", "", "", v or ""])
        print(f"\nwrote {csv_path}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="*", help="only these runs (call id or time); default: all with audio + reference")
    p.add_argument("--ref", action="append", default=[], metavar="ID=S02",
                   help='reference for a run: a script id or the words said, e.g. 85cc86=S02 or 5c2e38="a large matcha..."')
    p.add_argument("--settings", default="all",
                   help=f"comma list from: {', '.join(SETTINGS)} (or 'all')")
    p.add_argument("--speed", type=float, default=1.0,
                   help="feed speed: 1 = real time like a live call (default), 2 = twice as fast, 0 = all at once")
    p.add_argument("--parallel", type=int, default=8, help="transcriptions at once (default 8)")
    p.add_argument("--transcribe-only", action="store_true",
                   help="transcribe runs with audio (reference or not) and save them; no scores")
    p.add_argument("--refresh", action="store_true", help="transcribe again even if saved")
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

    if a.transcribe_only:
        logs = [l for l in sorted(a.dir.glob("*.jsonl"))
                if audio_path_for(l).exists() and (not a.runs or any(o in l.name for o in a.runs))]
        if not logs:
            raise SystemExit("no runs with audio to transcribe")
        results = asyncio.run(transcribe(logs, names, a.speed, a.parallel, a.refresh))
        failed = sum(isinstance(v, str) for v in results.values())
        print(f"done: {len(results) - failed} transcript(s) saved, {failed} failed")
        return 0

    runs, skipped = collect(a.dir, refs, a.runs)
    for s in skipped:
        print(f"skip  {s}")
    if not runs:
        raise SystemExit("nothing to compare: no run has both audio and a reference")
    if any(SETTINGS[n][0] == "deepgram/nova-3" for n in names) and not os.getenv("DEEPGRAM_API_KEY"):
        print("note: no DEEPGRAM_API_KEY, so nova-3 settings go through LiveKit Inference")
    if any(SETTINGS[n][0] != "deepgram/nova-3" for n in names) and not os.getenv("LIVEKIT_API_KEY"):
        print("note: LIVEKIT_API_KEY/SECRET/URL not set; non-Deepgram settings will error")
    print(f"comparing {len(runs)} run(s) x {len(names)} setting(s)\n")
    asyncio.run(compare(runs, names, a.speed, a.parallel, a.refresh))
    report(runs, names, a.csv)
    return 0


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    sys.exit(main())
