import asyncio
import json
from types import SimpleNamespace as NS

from cafe_agent.cart import Cart
from cafe_agent.events import EventLog
from cafe_agent.recorder import CallRecorder
from cafe_agent.tools import ToolRunner
from tests.conftest import FakeClock


def make(cat, send=None):
    clock = FakeClock()
    log = EventLog(clock=clock)
    return CallRecorder(log, cat, send=send), log, clock


def types(log):
    return [e.type for e in log.events if e.type not in ("metric.update", "agent.state")]


def test_barge_in_is_recorded_as_interrupted_stop(cat):
    rec, log, clock = make(cat)
    rec.on_agent_state(NS(old_state="thinking", new_state="speaking"))
    clock.advance(1000)
    rec.on_user_state(NS(old_state="listening", new_state="speaking"))
    clock.advance(200)
    rec.on_agent_state(NS(old_state="speaking", new_state="listening"))
    assert types(log) == ["agent.speech.start", "user.vad.start", "agent.speech.stop"]
    start, vad, stop = [e for e in log.events if e.type in ("agent.speech.start", "user.vad.start", "agent.speech.stop")]
    assert vad.data == {"agent_speaking": True}
    assert stop.data == {"interrupted": True} and stop.t_ms - vad.t_ms == 200


def test_normal_turn_end_is_not_interrupted(cat):
    rec, log, _ = make(cat)
    rec.on_agent_state(NS(old_state="thinking", new_state="speaking"))
    rec.on_agent_state(NS(old_state="speaking", new_state="listening"))
    assert [e.data for e in log.events if e.type == "agent.speech.stop"] == [{"interrupted": False}]


def test_transcripts_and_assistant_text(cat):
    rec, log, _ = make(cat)
    rec.on_transcript(NS(transcript="a lat", is_final=False))
    rec.on_transcript(NS(transcript="a latte", is_final=True))
    rec.on_item(NS(item=NS(role="user", text_content="a latte", interrupted=False)))
    rec.on_item(NS(item=NS(role="assistant", text_content="What size?", interrupted=False)))
    assert types(log) == ["stt.partial", "stt.final", "agent.text"]


def test_metrics_become_latency_events(cat):
    rec, log, _ = make(cat)
    rec.on_metrics(NS(metrics=NS(type="llm_metrics", ttft=0.31)))
    rec.on_metrics(NS(metrics=NS(type="tts_metrics", ttfb=0.12)))
    rec.on_metrics(NS(metrics=NS(type="eou_metrics", end_of_utterance_delay=0.5, transcription_delay=0.2)))
    got = [(e.data["kind"], e.data["ms"]) for e in log.events if e.type == "latency"]
    assert got == [("llm_ttft", 310), ("tts_ttfb", 120), ("end_of_turn", 500), ("stt_final", 200)]


def test_scorecard_updates_only_when_it_changes(cat):
    rec, log, _ = make(cat)
    runner = ToolRunner(Cart(cat), log)
    runner.call("add_item", {"item_id": "cortado"})
    n = sum(e.type == "metric.update" for e in log.events)
    assert n >= 1
    rec.on_transcript(NS(transcript="hmm", is_final=True))  # doesn't change any metric
    assert sum(e.type == "metric.update" for e in log.events) == n


def test_end_is_idempotent(cat):
    rec, log, _ = make(cat)
    rec.on_close(NS(reason=NS(value="participant_disconnected")))
    rec.end("shutdown")
    ends = [e.data for e in log.events if e.type == "call.end"]
    assert ends == [{"reason": "participant_disconnected"}]
    final = [e for e in log.events if e.type == "metric.update"][-1].data["scorecard"]
    assert final["final"] is True


def test_publishes_every_event_in_order(cat):
    sent = []

    async def send(payload: bytes):
        sent.append(json.loads(payload))

    async def run():
        rec, log, _ = make(cat, send)
        rec.start_publishing()
        ToolRunner(Cart(cat), log).call("add_item", {"item_id": "cortado"})
        await rec.flush()
        return log

    log = asyncio.run(run())
    assert [p["seq"] for p in sent] == [e.seq for e in log.events]


def test_publish_failure_does_not_break_the_call(cat):
    async def send(payload: bytes):
        raise ConnectionError("room gone")

    async def run():
        rec, log, _ = make(cat, send)
        rec.start_publishing()
        log.emit("stt.final", text="hi")
        await rec.flush()
        return log

    assert len(asyncio.run(run())) >= 1
