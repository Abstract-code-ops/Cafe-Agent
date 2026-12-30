"""Deterministic scorecard: pure functions over the event log. Same log in, same score out.

Status per metric: pending | pass | warn | fail.
Rules marked HEURISTIC are text-pattern checks and are labelled as such in their details.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Iterable

from .events import Event
from .menu import Catalog, default_catalog

PENDING, PASS, WARN, FAIL = "pending", "pass", "warn", "fail"
_RANK = {PENDING: 0, PASS: 1, WARN: 2, FAIL: 3}

BARGE_IN_PASS_MS = 300
BARGE_IN_WARN_MS = 600
BARGE_IN_WINDOW_MS = 2000  # a stop later than this isn't attributed to the barge-in

CHANGE_WORDS = re.compile(
    r"\b(actually|instead|make (it|that|the|those|them)|change|switch|scratch|remove|take off|cancel|drop|no wait)\b",
    re.I,
)

# Asking about an item, or an espresso shot in another drink, isn't ordering it.
NOT_AN_ORDER = re.compile(r"\b(do you|how much|what|is there|are there)\b", re.I)
ESPRESSO_SHOT = re.compile(r"\b(shots? of espresso|espresso shots?)\b", re.I)

AFFIRMATIVE = re.compile(
    r"\b(yes|yeah|yep|yup|correct|that's right|thats right|right|confirm|confirmed|sounds good|perfect|go ahead|sure|exactly|okay|ok|fine|that's fine|that's okay)\b",
    re.I,
)
NEGATION = re.compile(
    r"\b(don't|do not|doesn't|not|no|sorry|unfortunately|isn't|aren't|can't|cannot|unavailable|only|instead|without)\b",
    re.I,
)
MONEY = re.compile(r"\$\s?(\d+)(?:\.(\d{1,2}))?|\b(\d+) dollars?(?: and (\d+) cents?)?", re.I)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class MetricResult:
    key: str
    name: str
    status: str
    summary: str
    details: list[str] = field(default_factory=list)
    value: float | None = None


@dataclass
class Scorecard:
    metrics: list[MetricResult]
    overall: str
    score: float | None  # 0..100 over non-pending metrics (pass=1, warn=0.5, fail=0)
    final: bool

    def to_dict(self) -> dict:
        return {"overall": self.overall, "score": self.score, "final": self.final,
                "metrics": [asdict(m) for m in self.metrics]}

    def by_key(self) -> dict[str, MetricResult]:
        return {m.key: m for m in self.metrics}


# ---------------------------------------------------------------- helpers
def _ended(events: list[Event]) -> bool:
    return any(e.type == "call.end" for e in events)


def _last_cart(events: list[Event]) -> dict | None:
    for e in reversed(events):
        if e.type == "cart.snapshot":
            return e.data
    return None


def _worst(statuses: Iterable[str]) -> str:
    statuses = list(statuses)
    return max(statuses, key=_RANK.__getitem__) if statuses else PENDING


def canonical_lines(lines: list[dict], cat: Catalog) -> Counter:
    """Order-independent view of a cart: (item, size, milk, temperature, modifiers) -> quantity.
    Fills catalog defaults so an expected cart can leave them out."""
    out: Counter = Counter()
    for l in lines:
        item = cat.items[l["item_id"]]
        size = l.get("size") or (next(iter(item.sizes)) if item.sizes and not item.needs_size else None)
        milk = l.get("milk") or (cat.default_milk if item.milk else None)
        temp = l.get("temperature") or item.default_temperature
        key = (l["item_id"], size, milk, temp, tuple(sorted(l.get("modifiers", []))))
        out[key] += l.get("quantity", 1)
    return out


def _fmt_key(k: tuple) -> str:
    item, size, milk, temp, mods = k
    bits = [b for b in (size, temp, milk) if b] + list(mods)
    return f"{item}({', '.join(bits)})" if bits else item


# ---------------------------------------------------------------- metrics
def tool_correctness(events: list[Event], cat: Catalog) -> MetricResult:
    calls = [e for e in events if e.type == "tool.call"]
    errors = {e.data["call_id"]: e.data for e in events if e.type == "tool.error"}
    m = MetricResult("tool_correctness", "Tool correctness", PENDING, "No tool calls yet")
    if not calls:
        if _ended(events):
            m.status, m.summary = FAIL, "Call ended without any tool calls"
        return m
    invalid = [errors[c.data["call_id"]] for c in calls if errors.get(c.data["call_id"], {}).get("kind") == "invalid"]
    state = [errors[c.data["call_id"]] for c in calls if errors.get(c.data["call_id"], {}).get("kind") == "state"]
    ok = len(calls) - len(invalid) - len(state)
    m.value = round(ok / len(calls), 3)
    m.details = [f"INVALID {d['name']}: {d['error']} — {d['message']}" for d in invalid]
    m.details += [f"REJECTED {d['name']}: {d['error']} — {d['message']}" for d in state]
    if invalid:
        m.status, m.summary = FAIL, f"{len(invalid)} invalid of {len(calls)} calls"
    elif state:
        m.status, m.summary = WARN, f"{len(state)} premature of {len(calls)} calls (e.g. size not asked yet)"
    else:
        m.status, m.summary = PASS, f"{len(calls)}/{len(calls)} calls schema- and menu-valid"
    return m


def slot_accuracy(events: list[Event], cat: Catalog, expected: dict | None = None) -> MetricResult:
    m = MetricResult("slot_accuracy", "Slot accuracy", PENDING, "Waiting for order changes")
    # HEURISTIC (live): a user turn with change-words should be followed by a successful mutation
    # before the next user turn.
    finals = [i for i, e in enumerate(events) if e.type == "stt.final" and e.data.get("text", "").strip()]
    unapplied: list[str] = []
    for n, i in enumerate(finals):
        text = events[i].data["text"]
        if not CHANGE_WORDS.search(text):
            continue
        end = finals[n + 1] if n + 1 < len(finals) else len(events)
        if end == len(events) and not _ended(events):
            continue  # turn still in progress
        mutated = any(e.type == "tool.result" and e.data["name"] in ("add_item", "modify_item", "remove_item")
                      for e in events[i:end])
        if not mutated:
            unapplied.append(f'HEURISTIC: change not applied to cart: "{text}"')

        # HEURISTIC (call end): a menu item the customer asked for that was never in the cart.
        if _ended(events):
            ids = {i.name.lower(): i.id for i in cat.items.values()}
            names = re.compile(r"\b(" + "|".join(sorted(map(re.escape, ids), key=len, reverse=True)) + r")s?\b", re.I)
            carted = {line["item_id"] for e in events if e.type == "cart.snapshot" for line in e.data["lines"]}
            asked = {}
            for i in finals:
                text = events[i].data["text"]
                if not CHANGE_WORDS.search(text) and not NOT_AN_ORDER.search(text):
                    asked |= {ids[n.lower()]: n for n in names.findall(ESPRESSO_SHOT.sub("", text))}
            unapplied += [f"HEURISTIC: asked for but never in the cart: {n}" for id_, n in asked.items() if id_ not in carted]

    if expected is not None:
        if not _ended(events):
            m.details = unapplied
            m.summary = "Ground truth checked at call end"
            return m
        actual = canonical_lines((_last_cart(events) or {}).get("lines", []), cat)
        want = canonical_lines(expected["lines"], cat)
        missing, extra = want - actual, actual - want
        m.details = [f"missing {q}× {_fmt_key(k)}" for k, q in missing.items()]
        m.details += [f"unexpected {q}× {_fmt_key(k)}" for k, q in extra.items()]
        total = (_last_cart(events) or {}).get("total_cents", 0)
        total_wrong = "total_cents" in expected and expected["total_cents"] != total
        if total_wrong:
            m.details.append(f"total {total} != expected {expected['total_cents']}")
        m.details += unapplied
        matched = sum((want & actual).values())
        m.value = round(matched / max(sum(want.values()), sum(actual.values()), 1), 3)
        if missing or extra or total_wrong:
            m.status, m.summary = FAIL, "Final cart differs from expected"
        else:
            m.status, m.summary = PASS, "Final cart matches expected"
        return m

    m.details = unapplied
    if unapplied:
        m.status, m.summary = WARN, f"{len(unapplied)} spoken change(s) not reflected in cart (heuristic)"
    elif any(e.type == "tool.result" for e in events):
        m.status, m.summary = PASS, "Every spoken change reached the cart"
    return m


def task_completion(events: list[Event], cat: Catalog) -> MetricResult:
    m = MetricResult("task_completion", "Task completion", PENDING, "Order in progress")
    confirm_idx = next((i for i, e in enumerate(events)
                        if e.type == "tool.result" and e.data["name"] == "confirm_order"), None)
    cart = _last_cart(events)
    if confirm_idx is not None:
        later_mutation = any(e.type == "tool.result" and e.data["name"] in ("add_item", "modify_item", "remove_item")
                             for e in events[confirm_idx:])
        # The yes must answer the readback: only customer turns after the last review_order count.
        review_idx = max((i for i, e in enumerate(events[:confirm_idx])
                          if e.type == "tool.result" and e.data["name"] == "review_order"), default=-1)
        prior_user = [e for e in events[review_idx + 1:confirm_idx]
                      if e.type == "stt.final" and e.data.get("text", "").strip()]
        said_yes = bool(prior_user) and bool(AFFIRMATIVE.search(prior_user[-1].data["text"]))
        if later_mutation:
            m.status, m.summary = FAIL, "Cart changed after confirmation"
        elif not said_yes:
            m.status, m.summary = WARN, "Confirmed without an explicit yes from the customer"
            if prior_user:
                m.details.append(f'last customer turn before confirm: "{prior_user[-1].data["text"]}"')
        else:
            m.status, m.summary = PASS, f"Confirmed: {len((cart or {}).get('lines', []))} line(s), " \
                                        f"${(cart or {}).get('total_cents', 0) / 100:.2f}"
        return m
    if _ended(events):
        m.status = FAIL
        m.summary = "Call ended before the order was confirmed" if cart and cart.get("lines") \
            else "Call ended with no order"
        return m
    if cart:
        phase = cart.get("phase")
        m.summary = {"ordering": f"{len(cart['lines'])} line(s) in cart",
                     "awaiting_confirmation": "Read back, waiting for yes"}.get(phase, phase)
    return m


def faithfulness(events: list[Event], cat: Catalog) -> MetricResult:
    m = MetricResult("faithfulness", "Faithfulness", PENDING, "Agent hasn't spoken yet")
    off_menu = cat.off_menu_pattern()
    allowed = cat.menu_prices()
    totals_seen: set[int] = set()
    current_total: int | None = None
    problems: list[str] = []
    checked = 0

    for e in events:
        if e.type == "cart.snapshot":
            current_total = e.data["total_cents"]
            totals_seen.add(current_total)
            for l in e.data["lines"]:
                allowed.update({l["unit_price_cents"], l["line_total_cents"]})
                if l["item_id"] not in cat.items:
                    problems.append(f"cart contains non-menu item {l['item_id']}")
        elif e.type == "tool.result" and "total_cents" in e.data.get("result", {}):
            totals_seen.add(e.data["result"]["total_cents"])
        elif e.type == "agent.text":
            checked += 1
            for sentence in SENTENCE_SPLIT.split(e.data.get("text", "")):
                hit = off_menu.search(sentence)
                if hit and not NEGATION.search(sentence):
                    problems.append(f'HEURISTIC: offers off-menu "{hit.group(0)}": "{sentence.strip()}"')
                for cents in _amounts(sentence):
                    if "total" in sentence.lower():
                        if current_total is None or cents != current_total:
                            problems.append(f"stated total ${cents / 100:.2f} != cart ${(current_total or 0) / 100:.2f}")
                    elif cents not in allowed and cents not in totals_seen:
                        problems.append(f'unknown price ${cents / 100:.2f}: "{sentence.strip()}"')

    m.details = problems
    if problems:
        m.status, m.summary = FAIL, f"{len(problems)} unfaithful statement(s)"
    elif checked:
        m.status, m.summary = PASS, f"{checked} agent turn(s): items and prices match the menu"
    return m


def _amounts(sentence: str) -> list[int]:
    out = []
    for g in MONEY.finditer(sentence):
        if g.group(1) is not None:
            cents = (g.group(2) or "0").ljust(2, "0")
            out.append(int(g.group(1)) * 100 + int(cents))
        else:
            out.append(int(g.group(3)) * 100 + int(g.group(4) or 0))
    return out


def interruption_recovery(events: list[Event], cat: Catalog) -> MetricResult:
    m = MetricResult("interruption_recovery", "Interruption & noise recovery", PENDING, "No interruptions yet")
    speaking = False
    pending_barge: int | None = None
    latencies: list[int] = []
    unattributed = 0
    empty_streak = max_empty_streak = empty_total = 0
    false_interruptions = 0
    lines: dict[str, dict] = {}
    removed_ok: set[str] = set()
    lost: list[str] = []
    saw_cart = False

    for e in events:
        t = e.type
        if t == "agent.speech.start":
            speaking = True
        elif t == "agent.speech.stop":
            if pending_barge is not None:
                dt = e.t_ms - pending_barge
                if dt <= BARGE_IN_WINDOW_MS:
                    latencies.append(dt)
                else:
                    unattributed += 1
                pending_barge = None
            speaking = False
        elif t == "user.vad.start" and (speaking or e.data.get("agent_speaking")):
            if pending_barge is None:
                pending_barge = e.t_ms
        elif t == "stt.final":
            if e.data.get("text", "").strip():
                empty_streak = 0
            else:
                empty_total += 1
                empty_streak += 1
                max_empty_streak = max(max_empty_streak, empty_streak)
        elif t == "false_interruption":
            false_interruptions += 1
        elif t == "tool.result" and e.data["name"] == "remove_item":
            removed_ok.add(e.data["result"]["removed"])
        elif t == "cart.snapshot":
            saw_cart = True
            new = {l["line_id"]: l for l in e.data["lines"]}
            for lid in lines.keys() - new.keys():
                if lid not in removed_ok:
                    lost.append(f"line {lid} ({lines[lid]['description']}) disappeared without remove_item")
            lines = new

    statuses = []
    if latencies:
        worst = max(latencies)
        statuses.append(PASS if worst <= BARGE_IN_PASS_MS else WARN if worst <= BARGE_IN_WARN_MS else FAIL)
        m.value = worst
        m.details.append(f"barge-in latency ms: {latencies} (pass ≤{BARGE_IN_PASS_MS}, warn ≤{BARGE_IN_WARN_MS})")
    if unattributed:
        m.details.append(f"{unattributed} barge-in(s) where the agent kept talking (>{BARGE_IN_WINDOW_MS} ms)")
    if lost:
        statuses.append(FAIL)
        m.details += lost
    if max_empty_streak >= 3:
        statuses.append(WARN)
    if empty_total:
        m.details.append(f"{empty_total} empty transcript(s), longest streak {max_empty_streak}")
    if false_interruptions:
        m.details.append(f"{false_interruptions} false interruption(s) (noise/cough/backchannel)")
        if false_interruptions > 2:
            statuses.append(WARN)

    if statuses:
        m.status = _worst(statuses)
    elif _ended(events) or saw_cart:
        m.status = PASS
    m.summary = {
        PENDING: "No interruptions yet",
        PASS: f"Worst barge-in {m.value} ms" if latencies else "Cart preserved, no recovery problems",
        WARN: "Slow or noisy recovery",
        FAIL: "Cart lost items" if lost else f"Barge-in too slow ({m.value} ms)",
    }[m.status]
    return m


# ---------------------------------------------------------------- runner
def evaluate(events: list[Event], catalog: Catalog | None = None, expected: dict | None = None) -> Scorecard:
    cat = catalog or default_catalog()
    events = [e for e in events if e.type != "metric.update"]
    metrics = [
        tool_correctness(events, cat),
        slot_accuracy(events, cat, expected),
        task_completion(events, cat),
        faithfulness(events, cat),
        interruption_recovery(events, cat),
    ]
    scored = [m for m in metrics if m.status != PENDING]
    score = round(100 * sum({PASS: 1, WARN: 0.5, FAIL: 0}[m.status] for m in scored) / len(scored), 1) \
        if scored else None
    return Scorecard(metrics, _worst(m.status for m in metrics), score, _ended(events))
