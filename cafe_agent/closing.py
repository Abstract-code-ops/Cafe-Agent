"""Hang up once the order is placed and the agent has said goodbye.

Rule (deterministic, driven by the event log):
  1. confirm_order succeeds  -> armed
  2. the first agent speech that *starts after that* and finishes without being
     interrupted is the goodbye -> end the call
  3. if no such speech arrives within `timeout` seconds, speak FAREWELL ourselves, then end.
An interrupted goodbye (the customer said something) doesn't end the call; the agent
answers and the next completed speech ends it.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from .events import Event, EventLog

log = logging.getLogger("cafe_agent.closing")


class CallCloser:
    def __init__(self, events: EventLog, end_call: Callable[[str], Awaitable[None]],
                 say_farewell: Callable[[], Awaitable[None]], timeout: float = 15.0, grace: float = 0.5):
        self._end_call, self._say_farewell = end_call, say_farewell
        self.timeout, self.grace = timeout, grace
        self.armed = False
        self.closing = False
        self._speech_after_confirm = False
        self._tasks: set[asyncio.Task] = set()
        events.subscribe(self._on_event)

    def _spawn(self, coro: Awaitable[None]) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _on_event(self, ev: Event) -> None:
        if self.closing:
            return
        if ev.type == "tool.result" and ev.data.get("name") == "confirm_order" and not self.armed:
            self.armed = True
            self._spawn(self._watchdog())
        elif not self.armed:
            return
        elif ev.type == "agent.speech.start":
            self._speech_after_confirm = True
        elif ev.type == "agent.speech.stop" and self._speech_after_confirm:
            if ev.data.get("interrupted"):
                self._speech_after_confirm = False  # wait for the agent's answer to finish
            else:
                self._spawn(self._close("order_complete"))
        elif ev.type == "call.end":
            self.closing = True  # ended some other way (time limit, hang-up)

    async def _watchdog(self) -> None:
        await asyncio.sleep(self.timeout)
        if self.closing:
            return
        log.info("no goodbye %.0fs after confirmation; saying the fixed farewell", self.timeout)
        self.closing = True  # stop the speech of our own farewell from triggering a second close
        await self._say_farewell()
        await self._finish("order_complete")

    async def _close(self, reason: str) -> None:
        if self.closing:
            return
        self.closing = True
        await self._finish(reason)

    async def _finish(self, reason: str) -> None:
        await asyncio.sleep(self.grace)  # let the last audio frames reach the customer
        await self._end_call(reason)

    def cancel(self) -> None:
        for t in list(self._tasks):
            t.cancel()
