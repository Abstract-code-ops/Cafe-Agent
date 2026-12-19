import json

from cafe_agent import replay
from cafe_agent.events import write_jsonl
from tests.conftest import FIXTURES
from tests.test_evaluators import happy_s01


def test_replay_passes_clean_call(tmp_path, sim, capsys):
    happy_s01(sim).end()
    log = tmp_path / "s01.jsonl"
    write_jsonl(sim.events, log)
    code = replay.main([str(log), "--expected", str(FIXTURES / "expected_carts.json"), "--script", "S01"])
    out = capsys.readouterr().out
    assert code == 0 and "overall PASS" in out


def test_replay_exit_code_fails_on_wrong_cart(tmp_path, sim):
    sim.tool("add_item", item_id="cortado")
    sim.end()
    log = tmp_path / "bad.jsonl"
    write_jsonl(sim.events, log)
    assert replay.main([str(log), "--expected", str(FIXTURES / "expected_carts.json"), "--script", "S01"]) == 1


def test_replay_json_output(tmp_path, sim, capsys):
    happy_s01(sim)
    log = tmp_path / "live.jsonl"
    write_jsonl(sim.events, log)
    replay.main([str(log), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["final"] is False and len(data["metrics"]) == 5
