"""Word error rate and missed menu words, to score a transcript against what was really said."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_WORD = re.compile(r"[a-z0-9']+")
ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "tests" / "audio" / "SCRIPTS.md"
LIVE_TEST = ROOT / "LIVE_TEST.md"


def words(text: str) -> list[str]:
    text = re.sub(r"\[[^\]]*\]", " ", text.lower())  # [delivery notes] aren't spoken
    return [w.strip("'") for w in _WORD.findall(text.replace("’", "'")) if w.strip("'")]


@dataclass
class Score:
    errors: int
    ref_words: int
    missed_terms: list[str]
    missed_words: int = 0  # said but not heard, or heard as another word (substitutions + deletions)
    extra_words: int = 0   # heard but never said: background talk, echo of the agent (insertions)

    @property
    def wer(self) -> float:
        return self.errors / self.ref_words if self.ref_words else 0.0

    @property
    def miss_rate(self) -> float:
        """Share of the customer's words that didn't come through; extra words don't count."""
        return self.missed_words / self.ref_words if self.ref_words else 0.0


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def align_counts(ref: list[str], hyp: list[str]) -> tuple[int, int, int]:
    """(substitutions, deletions, insertions) of a minimum edit alignment."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    sub = dele = ins = 0
    i, j = n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            sub += ref[i - 1] != hyp[j - 1]
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            dele, i = dele + 1, i - 1
        else:
            ins, j = ins + 1, j - 1
    return sub, dele, ins


def score(reference: str, hypothesis: str, terms: list[str] = ()) -> Score:
    ref, hyp = words(reference), words(hypothesis)
    hyp_text = " " + " ".join(hyp) + " "
    missed = []
    for t in terms:
        tw = " ".join(words(t))
        if tw and f" {tw} " in " " + " ".join(ref) + " " and f" {tw} " not in hyp_text:
            missed.append(t)
    # a longer term covers its parts: don't also report "muffin" when "blueberry muffin" is missed
    missed = [m for m in missed if not any(m != o and f" {m.lower()} " in f" {o.lower()} " for o in missed)]
    sub, dele, ins = align_counts(ref, hyp)
    return Score(sub + dele + ins, len(ref), sorted(set(missed), key=str.lower), sub + dele, ins)


def _quoted_rows(section: str, first_cell: str) -> list[str]:
    lines = []
    for row in re.findall(rf"^\|\s*{first_cell}\s*\|(.*)\|\s*$", section, re.M):
        quoted = re.findall(r"\"([^\"]+)\"|“([^”]+)”", row)
        lines.append(" ".join(a or b for a, b in quoted))
    return [l for l in lines if l]


def script_lines(script_id: str, md: str | None = None) -> list[str]:
    """The customer's lines for a script in SCRIPTS.md (``S07`` or ``7``), or ``LIVE`` for the
    order in LIVE_TEST.md."""
    if script_id.strip().upper() == "LIVE":
        md = LIVE_TEST.read_text() if md is None else md
        m = re.search(r"^## \d+\. The script.*?(?=^## |\Z)", md, re.S | re.M)
        if not m:
            raise SystemExit("no script table in LIVE_TEST.md")
        return _quoted_rows(m.group(0), r"\d+")
    md = SCRIPTS.read_text() if md is None else md
    digits = re.sub(r"\D", "", script_id)
    if not digits:
        raise SystemExit(f"bad script id {script_id!r}; use e.g. S07 or LIVE")
    sid = f"S{int(digits):02d}"
    m = re.search(rf"^## {sid}\b.*?(?=^## |\Z)", md, re.S | re.M)
    if not m:
        raise SystemExit(f"no script {sid} in SCRIPTS.md")
    return _quoted_rows(m.group(0), r"c\d+")
