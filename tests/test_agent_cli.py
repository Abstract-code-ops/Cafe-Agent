import pytest

from cafe_agent.agent import take_name_arg


def test_name_is_taken_out_of_the_livekit_args():
    assert take_name_arg(["dev", "--name", "S01 noise=loud"]) == (["dev"], "S01 noise=loud")
    assert take_name_arg(["console", "--name=S02", "--record"]) == (["console", "--record"], "S02")
    assert take_name_arg(["dev"]) == (["dev"], None)
    with pytest.raises(SystemExit):
        take_name_arg(["dev", "--name"])


def test_finished_call_starts_background_transcription(tmp_path, monkeypatch):
    from cafe_agent import agent

    started = []
    monkeypatch.setattr(agent.subprocess, "Popen", lambda args, **kw: started.append(args))
    log = tmp_path / "20261220T150000_abc123_S01.jsonl"
    log.write_text("")
    agent.start_stt_comparison(log)
    assert started == []  # no audio, nothing to transcribe
    log.with_suffix(".ogg").write_bytes(b"x")
    agent.start_stt_comparison(log)
    assert started[0][1:] == ["-m", "cafe_agent.stt_compare", "--transcribe-only", "--settings", "all",
                              "--dir", str(tmp_path), log.name]
    assert (tmp_path / "20261220T150000_abc123_S01.stt.log").exists()
    monkeypatch.setattr(agent, "AUTO_STT", "off")
    agent.start_stt_comparison(log)
    assert len(started) == 1
