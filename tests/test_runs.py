from cafe_agent import runs
from cafe_agent.events import read_jsonl, write_jsonl
from tests.test_evaluators import happy_s01


def test_tag_newest_run_rewrites_label_and_renames(tmp_path, sim, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    happy_s01(sim).end()
    old = tmp_path / "20261220T101500_abc123.jsonl"
    newer = tmp_path / "20261220T102000_def456_first-try.jsonl"
    write_jsonl(sim.events, old)
    write_jsonl(sim.events, newer)
    monkeypatch.setattr(runs, "LOG_DIR", tmp_path)

    assert runs.main(["tag", "noise=med voice=low"]) == 0
    tagged = tmp_path / "20261220T102000_def456_noise-med-voice-low.jsonl"
    assert tagged.exists() and not newer.exists() and old.exists()
    start = next(e for e in read_jsonl(tagged) if e.type == "call.start")
    assert start.data["label"] == "noise=med voice=low"
    assert [e.type for e in read_jsonl(tagged)] == [e.type for e in sim.events]


def test_tag_specific_file_and_list(tmp_path, sim, monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    happy_s01(sim).end()
    f = tmp_path / "20261220T101500_abc123.jsonl"
    write_jsonl(sim.events, f)
    monkeypatch.setattr(runs, "LOG_DIR", tmp_path)
    runs.main(["tag", "quiet room", str(f)])
    assert runs.main([]) == 0
    assert "quiet room" in capsys.readouterr().out


def test_no_logs_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "LOG_DIR", tmp_path)
    try:
        runs.main(["tag", "x"])
    except SystemExit as e:
        assert "no call logs" in str(e)
    else:
        raise AssertionError("expected SystemExit")
