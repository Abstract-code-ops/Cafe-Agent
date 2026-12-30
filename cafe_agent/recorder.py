"""Turns LiveKit AgentSession events into our event log, keeps the scorecard current,
and streams everything to the browser over the data channel.

Handlers only read plain attributes, so tests can drive them with SimpleNamespace objects.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable

from .evaluators import evaluate
from .events import Event, EventLog
from .menu import Catalog

log = logging.getLogger("cafe_agent.recorder")

Sender = Callable[[bytes], Awaitable[None]]

# Re-score only after events that can change a metric.
SCORING_EVENTS = {
    "tool.result", "tool.error", "cart.snapshot", "agent.text", "stt.final", "agent.speech.stop",
    "false_interruption", "call.end",
}


class CallRecorder:
    def __init__(self, events: EventLog, catalog: Catalog, send: Sender | None = None,
                 expected: dict | None = None):
        self.events, self.catalog, self.expected = events, catalog, expected
        self.agent_speaking = False
        self.user_speaking = False
        self.ended = False
        self._last_card: dict | None = None
        self._queue: asyncio.Queue[bytes] | None = None
        self._sender_task: asyncio.Task | None = None
        self._send = send
        events.subscribe(self._on_event)

    # ---- data channel ----------------------------------------------------
    def start_publishing(self) -> None:
        if self._send is None:
            return
        self._queue = asyncio.Queue()
        self._sender_task = asyncio.create_task(self._sender())

    async def _sender(self) -> None:
        assert self._queue is not None and self._send is not None
        while True:
            payload = await self._queue.get()
            try:
                await self._send(payload)
            except Exception:  # a dropped UI message must never break the call
                log.warning("publish failed", exc_info=True)

    async def flush(self, timeout: float = 2.0, stop: bool = True) -> None:
        """Wait for queued messages to reach the browser; stop=True also ends publishing."""
        if self._queue is None:
            return
        try:
            async with asyncio.timeout(timeout):
                while not self._queue.empty():
                    await asyncio.sleep(0.02)
        except TimeoutError:
            pass
        if stop and self._sender_task:
            self._sender_task.cancel()

    def _on_event(self, ev: Event) -> None:
        if self._queue is not None:
            self._queue.put_nowait(json.dumps(ev.to_dict(), separators=(",", ":")).encode())
        if ev.type in SCORING_EVENTS:
            card = self.scorecard()
            if card != self._last_card:
                self._last_card = card
                self.events.emit("metric.update", scorecard=card)

    def scorecard(self) -> dict:
        return evaluate(self.events.events, self.catalog, self.expected).to_dict()

    # ---- AgentSession event handlers ------------------------------------
    def attach(self, session: Any) -> None:
        session.on("user_state_changed", self.on_user_state)
        session.on("agent_state_changed", self.on_agent_state)
        session.on("user_input_transcribed", self.on_transcript)
        session.on("conversation_item_added", self.on_item)
        session.on("agent_false_interruption", self.on_false_interruption)
        session.on("metrics_collected", self.on_metrics)
        session.on("close", self.on_close)
        session.on("error", self.on_error)

    def on_user_state(self, ev: Any) -> None:
        if ev.new_state == "speaking":
            self.user_speaking = True
            self.events.emit("user.vad.start", agent_speaking=self.agent_speaking)
        elif ev.old_state == "speaking":
            self.user_speaking = False
            self.events.emit("user.vad.stop")

    def on_agent_state(self, ev: Any) -> None:
        if ev.new_state == "speaking" and not self.agent_speaking:
            self.agent_speaking = True
            self.events.emit("agent.speech.start")
        elif ev.old_state == "speaking" and ev.new_state != "speaking":
            self.agent_speaking = False
            self.events.emit("agent.speech.stop", interrupted=self.user_speaking)
        self.events.emit("agent.state", state=ev.new_state)

    def on_transcript(self, ev: Any) -> None:
        self.events.emit("stt.final" if ev.is_final else "stt.partial", text=ev.transcript)

    def on_item(self, ev: Any) -> None:
        item = ev.item
        if getattr(item, "role", None) == "assistant":
            text = item.text_content or ""
            if text:
                self.events.emit("agent.text", text=text, interrupted=bool(item.interrupted))

    def on_false_interruption(self, ev: Any) -> None:
        self.events.emit("false_interruption", resumed=bool(ev.resumed))

    def on_metrics(self, ev: Any) -> None:
        m = ev.metrics
        kind = getattr(m, "type", "")
        def ms(x: float | None) -> int | None:
            return None if x is None or x < 0 else round(x * 1000)
        if kind == "llm_metrics":
            self.events.emit("latency", kind="llm_ttft", ms=ms(m.ttft))
        elif kind == "tts_metrics":
            self.events.emit("latency", kind="tts_ttfb", ms=ms(m.ttfb))
        elif kind == "eou_metrics":
            self.events.emit("latency", kind="end_of_turn", ms=ms(m.end_of_utterance_delay))
            self.events.emit("latency", kind="stt_final", ms=ms(m.transcription_delay))

    def on_error(self, ev: Any) -> None:
        err = ev.error
        if getattr(err, "recoverable", False):
            return  # LiveKit is about to retry
        self.events.emit("service.error", service=getattr(err, "type", "unknown"),
                         message=str(getattr(err, "error", err))[:200])

    def on_close(self, ev: Any) -> None:
        reason = getattr(ev, "reason", None)
        self.end(str(getattr(reason, "value", reason) or "closed"))

    def end(self, reason: str) -> None:
        if not self.ended:
            self.ended = True
            self.events.emit("call.end", reason=reason)
