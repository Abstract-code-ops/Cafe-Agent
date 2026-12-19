import json
from pathlib import Path

import pytest

from cafe_agent.cart import Cart
from cafe_agent.events import EventLog
from cafe_agent.menu import default_catalog
from cafe_agent.tools import ToolRunner

FIXTURES = Path(__file__).parent / "fixtures"


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, ms: int) -> None:
        self.t += ms / 1000


class Sim:
    """Builds a realistic event log by driving the real cart and tools with a fake clock."""

    def __init__(self, label: str = ""):
        self.cat = default_catalog()
        self.clock = FakeClock()
        self.log = EventLog(clock=self.clock)
        self.cart = Cart(self.cat)
        self.tools = ToolRunner(self.cart, self.log)
        self.log.emit("call.start", call_id="test", label=label)

    @property
    def events(self):
        return self.log.events

    def user(self, text: str, ms: int = 800) -> "Sim":
        self.log.emit("user.vad.start", agent_speaking=False)
        self.clock.advance(ms)
        self.log.emit("user.vad.stop")
        self.log.emit("stt.final", text=text)
        self.clock.advance(200)
        return self

    def agent(self, text: str, ms: int = 1200) -> "Sim":
        self.log.emit("agent.speech.start")
        self.clock.advance(ms)
        self.log.emit("agent.speech.stop", interrupted=False)
        self.log.emit("agent.text", text=text, interrupted=False)
        self.clock.advance(100)
        return self

    def barge_in(self, agent_text: str, user_text: str, after_ms: int, stop_latency_ms: int) -> "Sim":
        self.log.emit("agent.speech.start")
        self.clock.advance(after_ms)
        self.log.emit("user.vad.start", agent_speaking=True)
        self.clock.advance(stop_latency_ms)
        self.log.emit("agent.speech.stop", interrupted=True)
        self.log.emit("agent.text", text=agent_text, interrupted=True)
        self.clock.advance(700)
        self.log.emit("user.vad.stop")
        self.log.emit("stt.final", text=user_text)
        return self

    def tool(self, name: str, **args) -> dict:
        self.clock.advance(50)
        return self.tools.call(name, args)

    def end(self, reason: str = "hangup") -> "Sim":
        self.log.emit("call.end", reason=reason)
        return self


@pytest.fixture
def cat():
    return default_catalog()


@pytest.fixture
def cart(cat):
    return Cart(cat)


@pytest.fixture
def sim():
    return Sim()


@pytest.fixture(scope="session")
def expected_carts():
    return json.loads((FIXTURES / "expected_carts.json").read_text())
