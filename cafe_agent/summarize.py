"""Compare live test runs side by side.

  python -m cafe_agent.summarize logs/            # every call log in the folder
  python -m cafe_agent.summarize logs/*loud*.jsonl --csv results.csv
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
import sys
from pathlib import Path

from .evaluators import evaluate
from .events import Event, read_jsonl

LETTER = {"pass": "P", "warn": "w", "fail": "F", "pending": "."}
METRICS = ["tool_correctness", "slot_accuracy", "task_completion", "faithfulness", "interruption_recovery"]


def _median(xs: list[int]) -> int | None:
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs)) if xs else None


def summarize(path: Path) -> dict:
    events: list[Event] = read_jsonl(path)
    start = next((e for e in events if e.type == "call.start"), None)
    card = evaluate(events).by_key()
    finals = [e.data.get("text", "") for e in events if e.type == "stt.final"]
    lat = lambda kind: _median([e.data["ms"] for e in events if e.type == "latency" and e.data["kind"] == kind])
    cart = next((e.data for e in reversed(events) if e.type == "cart.snapshot"), {})
    m = re.search(r"\d{4}(\d\d)(\d\d)T(\d\d)(\d\d)\d\d_([0-9a-f]{6})", path.name)
    first_words = next((t for t in finals if t.strip()), "")
    return {
        "file": path.name,
        "run": f"{m[1]}-{m[2]} {m[3]}:{m[4]} {m[5]}" if m else path.stem[:18],
        # unnamed runs show how they started, which is usually enough to tell which test it was
        "label": (start.data.get("label") if start else "") or (f'"{first_words[:24]}"' if first_words else "-"),
        "secs": round(events[-1].t_ms / 1000) if events else 0,
        "user_turns": sum(1 for t in finals if t.strip()),
        "empty_stt": sum(1 for t in finals if not t.strip()),
        "tool_errors": sum(e.type == "tool.error" for e in events),
        "barge_ms": card["interruption_recovery"].value,
        "false_int": sum(e.type == "false_interruption" for e in events),
        "eot_ms": lat("end_of_turn"),
        "llm_ms": lat("llm_ttft"),
        "tts_ms": lat("tts_ttfb"),
        "total": f"${cart.get('total_cents', 0) / 100:.2f}",
        "phase": cart.get("phase", "-"),
        **{k: card[k].status for k in METRICS},
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="+", type=Path)
    p.add_argument("--csv", type=Path)
    a = p.parse_args(argv)
    files = sorted(f for x in a.paths for f in ([*x.glob("*.jsonl")] if x.is_dir() else [x]))
    if not files:
        print("no call logs found", file=sys.stderr)
        return 1
    rows = [summarize(f) for f in files]

    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {a.csv}")

    print("metrics: T=tool  S=slot  C=completion  F=faithful  I=interruption   (P pass, w warn, F fail, . pending)")
    head = f"{'run':<18} {'label':<28} {'sec':>4} {'turns':>5} {'empty':>5} {'err':>4} {'TSCFI':<6} {'barge':>6} {'falseI':>6} {'eot':>5} {'llm':>5} {'tts':>5} {'total':>7}  phase"
    print(head)
    print("-" * len(head))
    for r in rows:
        codes = "".join(LETTER[r[k]] for k in METRICS)
        fmt = lambda v: "-" if v is None else str(v)
        print(f"{r['run']:<18} {r['label'][:28]:<28} {r['secs']:>4} {r['user_turns']:>5} {r['empty_stt']:>5} {r['tool_errors']:>4} "
              f"{codes:<6} {fmt(r['barge_ms']):>6} {r['false_int']:>6} {fmt(r['eot_ms']):>5} {fmt(r['llm_ms']):>5} "
              f"{fmt(r['tts_ms']):>5} {r['total']:>7}  {r['phase']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
