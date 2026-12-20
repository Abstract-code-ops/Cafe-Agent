import asyncio

from cafe_agent.cart import Cart
from cafe_agent.closing import CallCloser
from cafe_agent.events import EventLog
from cafe_agent.menu import default_catalog
from cafe_agent.prompt import FAREWELL, GREETING, build_instructions
from cafe_agent.tools import ToolRunner


class Harness:
    def __init__(self, timeout=0.2):
        self.log = EventLog()
        self.ended: list[str] = []
        self.farewells = 0
        self.runner = ToolRunner(Cart(default_catalog()), self.log)
        self.closer = CallCloser(self.log, self._end, self._farewell, timeout=timeout, grace=0)

    async def _end(self, reason):
        self.ended.append(reason)

    async def _farewell(self):
        self.farewells += 1
        self.speak()  # our own farewell shows up as agent speech too

    def confirm(self):
        self.runner.call("add_item", {"item_id": "cortado"})
        self.runner.call("review_order", {})
        assert self.runner.call("confirm_order", {})["ok"]

    def speak(self, interrupted=False):
        self.log.emit("agent.speech.start")
        self.log.emit("agent.speech.stop", interrupted=interrupted)


def run(coro_fn):
    return asyncio.run(coro_fn())


def test_goodbye_after_confirmation_ends_call():
    async def go():
        h = Harness()
        h.confirm()
        h.speak()  # "Your order is in, goodbye!"
        await asyncio.sleep(0.05)
        return h
    h = run(go)
    assert h.ended == ["order_complete"] and h.farewells == 0


def test_speech_before_confirmation_does_not_end_call():
    async def go():
        h = Harness(timeout=5)
        h.speak()
        h.runner.call("add_item", {"item_id": "cortado"})
        h.speak()
        await asyncio.sleep(0.05)
        return h
    assert run(go).ended == []


def test_speech_that_started_before_confirm_is_not_the_goodbye():
    async def go():
        h = Harness(timeout=5)
        h.log.emit("agent.speech.start")  # "placing that now..." while the tool runs
        h.confirm()
        h.log.emit("agent.speech.stop", interrupted=False)
        await asyncio.sleep(0.05)
        first = list(h.ended)
        h.speak()  # the actual goodbye
        await asyncio.sleep(0.05)
        return first, h
    first, h = run(go)
    assert first == [] and h.ended == ["order_complete"]


def test_interrupted_goodbye_waits_for_the_answer():
    async def go():
        h = Harness(timeout=5)
        h.confirm()
        h.speak(interrupted=True)  # customer: "wait, how long will it take?"
        await asyncio.sleep(0.05)
        first = list(h.ended)
        h.speak()  # agent answers and says goodbye
        await asyncio.sleep(0.05)
        return first, h
    first, h = run(go)
    assert first == [] and h.ended == ["order_complete"]


def test_silent_agent_gets_fixed_farewell_then_hangs_up():
    async def go():
        h = Harness(timeout=0.1)
        h.confirm()
        await asyncio.sleep(0.3)
        return h
    h = run(go)
    assert h.farewells == 1 and h.ended == ["order_complete"]


def test_ends_only_once():
    async def go():
        h = Harness(timeout=0.1)
        h.confirm()
        h.speak()
        h.speak()
        await asyncio.sleep(0.3)
        return h
    h = run(go)
    assert h.ended == ["order_complete"] and h.farewells == 0


def test_call_already_ended_some_other_way():
    async def go():
        h = Harness(timeout=0.1)
        h.confirm()
        h.log.emit("call.end", reason="time_limit")
        h.speak()
        await asyncio.sleep(0.3)
        return h
    h = run(go)
    assert h.ended == [] and h.farewells == 0


def test_greeting_and_farewell_wording():
    assert GREETING == "Hi, welcome to Sicheen's Café! How can I help you?"
    assert "Sicheen's Café" in FAREWELL
    text = build_instructions(default_catalog())
    assert GREETING in text and "ends automatically" in text
