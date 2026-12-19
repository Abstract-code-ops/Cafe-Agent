from cafe_agent import summarize
from cafe_agent.events import write_jsonl
from tests.conftest import Sim
from tests.test_evaluators import happy_s01


def test_summarize_reads_label_and_latencies(tmp_path, capsys):
    sim = Sim(label="noise=loud voice=low")
    sim.log.emit("latency", kind="llm_ttft", ms=400)
    happy_s01(sim).end()
    write_jsonl(sim.events, tmp_path / "a.jsonl")
    row = summarize.summarize(tmp_path / "a.jsonl")
    assert row["label"] == "noise=loud voice=low" and row["llm_ms"] == 400
    assert row["task_completion"] == "pass" and row["total"] == "$8.85"
    assert summarize.main([str(tmp_path), "--csv", str(tmp_path / "r.csv")]) == 0
    assert "noise=loud voice=low" in capsys.readouterr().out
