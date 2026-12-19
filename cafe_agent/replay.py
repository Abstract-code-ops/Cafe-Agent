"""Re-score a saved call.

  python -m cafe_agent.replay logs/call.jsonl [--expected tests/fixtures/expected_carts.json --script S01] [--json]

Exit code 1 if any metric fails, so it can gate CI.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evaluators import FAIL, evaluate
from .events import read_jsonl

ICON = {"pass": "PASS", "warn": "WARN", "fail": "FAIL", "pending": "....."}


def load_expected(path: Path, script: str | None) -> dict:
    data = json.loads(path.read_text())
    if "lines" in data:
        return data
    if not script:
        raise SystemExit("--script is required when the expected file holds several scripts")
    if script not in data:
        raise SystemExit(f"{script} not in {path}")
    return data[script]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("log", type=Path)
    p.add_argument("--expected", type=Path)
    p.add_argument("--script")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    expected = load_expected(a.expected, a.script) if a.expected else None
    card = evaluate(read_jsonl(a.log), expected=expected)

    if a.json:
        print(json.dumps(card.to_dict(), indent=2))
    else:
        print(f"{a.log.name}: overall {card.overall.upper()}  score {card.score}  {'(final)' if card.final else '(call not ended)'}")
        for m in card.metrics:
            print(f"  [{ICON[m.status]:>5}] {m.name:<32} {m.summary}")
            for d in m.details:
                print(f"           - {d}")
    return 1 if any(m.status == FAIL for m in card.metrics) else 0


if __name__ == "__main__":
    sys.exit(main())
