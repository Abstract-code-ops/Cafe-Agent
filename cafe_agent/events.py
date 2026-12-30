"""Append-only, timestamped event log. Every evaluator is a pure function of this list.

Event types (data fields):
  call.start          {call_id}
  call.end            {reason}
  user.vad.start      {agent_speaking: bool}
  user.vad.stop       {}
  stt.partial         {text}
  stt.final           {text}
  agent.speech.start  {}
  agent.speech.stop   {interrupted: bool}
  agent.text          {text, interrupted}
  false_interruption  {resumed}
  turn.ignored        {text, reason?}   reason "other_voice" = a phrase dropped by the voice lock; none = cough or noise
  voice.check         {text, status, score, seconds}   one per finished phrase while the voice lock is on
  tool.call           {call_id, name, args}
  tool.result         {call_id, name, result}
  tool.error          {call_id, name, kind, error, message}
  cart.snapshot       {version, phase, lines, total_cents}
  latency             {kind, ms}
  metric.update       {scorecard}
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class Event:
    seq: int
    t_ms: int  # milliseconds since the log was created
    type: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


Listener = Callable[[Event], None]


class EventLog:
    def __init__(self, clock: Callable[[], float] | None = None):
        self._clock = clock or time.monotonic
        self._t0 = self._clock()
        self._events: list[Event] = []
        self._listeners: list[Listener] = []

    def emit(self, type: str, **data: Any) -> Event:
        ev = Event(seq=len(self._events), t_ms=round((self._clock() - self._t0) * 1000), type=type, data=data)
        self._events.append(ev)
        for fn in list(self._listeners):
            fn(ev)
        return ev

    def subscribe(self, fn: Listener) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn)

    @property
    def events(self) -> list[Event]:
        return list(self._events)

    def __len__(self) -> int:
        return len(self._events)

    # ---- persistence --------------------------------------------------
    def to_jsonl(self, path: Path | str) -> None:
        write_jsonl(self._events, path)

    @classmethod
    def from_events(cls, events: Iterable[Event]) -> "EventLog":
        log = cls()
        log._events = list(events)
        return log


def write_jsonl(events: Iterable[Event], path: Path | str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for ev in events:
            f.write(json.dumps(ev.to_dict(), separators=(",", ":")) + "\n")


def read_jsonl(path: Path | str) -> list[Event]:
    out = []
    with open(path) as f:
        for line in f:
            if line.strip():
                d = json.loads(line)
                out.append(Event(seq=d["seq"], t_ms=d["t_ms"], type=d["type"], data=d.get("data", {})))
    return out
