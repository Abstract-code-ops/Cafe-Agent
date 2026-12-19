from cafe_agent.events import EventLog, read_jsonl, write_jsonl
from tests.conftest import FakeClock


def test_seq_and_time_are_monotonic():
    clock = FakeClock()
    log = EventLog(clock=clock)
    log.emit("a")
    clock.advance(250)
    e = log.emit("b", x=1)
    assert (e.seq, e.t_ms, e.data) == (1, 250, {"x": 1})


def test_subscribers_see_every_event_and_can_unsubscribe():
    log, seen = EventLog(), []
    off = log.subscribe(lambda e: seen.append(e.type))
    log.emit("a")
    off()
    log.emit("b")
    assert seen == ["a"]


def test_events_list_is_a_copy():
    log = EventLog()
    log.emit("a")
    log.events.clear()
    assert len(log) == 1


def test_jsonl_round_trip(tmp_path, sim):
    sim.user("a cortado please")
    sim.tool("add_item", item_id="cortado")
    path = tmp_path / "call.jsonl"
    write_jsonl(sim.events, path)
    assert read_jsonl(path) == sim.events
