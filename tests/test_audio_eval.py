import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from cafe_agent import runs, stt_replay
from cafe_agent.audio import AGENT, CUSTOMER, audio_offset_ms, clock, load_channel
from cafe_agent.events import Event, read_jsonl, write_jsonl
from cafe_agent.stt import make_stt
from cafe_agent.wer import score, script_lines, words


# ---- word error rate ---------------------------------------------------------------

def test_words_ignore_case_punctuation_and_delivery_notes():
    assert words("[fast] Hi, can I get a LARGE latte?") == ["hi", "can", "i", "get", "a", "large", "latte"]


def test_score_counts_errors_and_missed_menu_words(cat):
    s = score("a large americano and a blueberry muffin",
              "a live americano and a little muffin", cat.keyterms())
    assert s.errors == 2 and s.ref_words == 7
    assert s.wer == pytest.approx(2 / 7)
    assert s.missed_terms == ["Blueberry Muffin", "large"]  # "muffin" alone is covered by the longer term


def test_perfect_transcript():
    s = score("That's it.", "that's it")
    assert s.errors == 0 and s.wer == 0 and s.missed_terms == []


def test_script_lines_reads_scripts_md():
    assert script_lines("S01") == ["Hi, can I get a medium oat latte and a butter croissant, please?",
                                   "That's it.", "Yes, that's right."]
    assert script_lines("7")  # "7", "s07" and "S07" all work
    with pytest.raises(SystemExit):
        script_lines("S99")


# ---- audio file ---------------------------------------------------------------------

def write_stereo_ogg(path, seconds=1.0, rate=48000):
    """Customer channel: a 440 Hz tone. Agent channel: silence. Same layout LiveKit records."""
    import av

    t = np.arange(int(seconds * rate)) / rate
    left = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    right = np.zeros_like(left)
    with av.open(str(path), "w", format="ogg") as out:
        s = out.add_stream("libopus", rate=rate, layout="stereo")
        frame = av.AudioFrame.from_ndarray(np.stack([left, right]), format="fltp", layout="stereo")
        frame.sample_rate = rate
        for p in s.encode(frame):
            out.mux(p)
        for p in s.encode(None):
            out.mux(p)


def test_load_channel_splits_customer_from_agent(tmp_path):
    f = tmp_path / "call.ogg"
    write_stereo_ogg(f)
    cust, agent = load_channel(f, CUSTOMER), load_channel(f, AGENT)
    assert cust.dtype == np.int16 and abs(len(cust) - 16000) < 1600  # ~1 s at 16 kHz
    assert np.abs(cust.astype(float)).mean() > 1000
    assert np.abs(agent.astype(float)).mean() < 50


def test_clock_and_offset():
    assert clock(83_400) == "1:23.4" and clock(-5) == "0:00.0"
    assert audio_offset_ms([Event(0, 0, "call.start", {}), Event(1, 9, "audio.saved", {"offset_ms": 250})]) == 250
    assert audio_offset_ms([]) is None


# ---- replay -------------------------------------------------------------------------

class FakeStream:
    """Stands in for Deepgram: 'hears' one phrase per 0.5 s of audio pushed."""

    def __init__(self):
        self.samples = 0
        self.ended = asyncio.Event()

    def push_frame(self, frame):
        self.samples += frame.samples_per_channel

    def end_input(self):
        self.ended.set()

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        from livekit.agents.stt import SpeechData, SpeechEvent, SpeechEventType

        await self.ended.wait()
        for i in range(self.samples // 8000):
            yield SpeechEvent(type=SpeechEventType.INTERIM_TRANSCRIPT,
                              alternatives=[SpeechData(language="en", text="ignored")])
            yield SpeechEvent(type=SpeechEventType.FINAL_TRANSCRIPT,
                              alternatives=[SpeechData(language="en", text=f"phrase {i}", start_time=i * 0.5)])


def test_replay_feeds_all_audio_and_keeps_only_finals():
    stream = FakeStream()
    lines = asyncio.run(stt_replay.replay(np.zeros(16000, dtype=np.int16), SimpleNamespace(stream=lambda **kw: stream), speed=0))
    assert stream.samples == 16000 + int(16000 * stt_replay.TAIL_SILENCE_S)
    assert [(l.at_ms, l.text) for l in lines][:2] == [(0, "phrase 0"), (500, "phrase 1")]
    assert len(lines) == stream.samples // 8000


def test_live_only_scores_saved_transcript_against_script(tmp_path, monkeypatch, capsys):
    log = tmp_path / "20261220T153000_abc123.jsonl"
    write_jsonl([
        Event(0, 0, "call.start", {"label": ""}),
        Event(1, 2400, "stt.final", {"text": "Hi, can I get a medium oat latte and a butter croissant, please?"}),
        Event(2, 6000, "stt.final", {"text": "That's it."}),
        Event(3, 9000, "stt.final", {"text": "Yes, that's how."}),
        Event(4, 9500, "audio.saved", {"offset_ms": 400}),
    ], log)
    monkeypatch.setattr(stt_replay, "LOG_DIR", tmp_path)
    assert stt_replay.main([str(log), "--live-only", "--script", "S01"]) == 0
    out = capsys.readouterr().out
    assert "0:02.0  Hi, can I get" in out  # 2400 ms in the log = 2.0 s into the audio
    assert "missed   5.6% (1/18 words)  extra words 0" in out
    assert "missed key words: that's right" in out


def test_no_runs_with_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(stt_replay, "LOG_DIR", tmp_path)
    with pytest.raises(SystemExit, match="no runs with audio"):
        stt_replay.main([])


def test_live_and_replay_share_stt_settings(cat, monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dummy")
    monkeypatch.setenv("STT_ENDPOINTING_MS", "300")
    assert make_stt(cat)._opts.endpointing_ms == 300
    assert make_stt(cat, endpointing_ms=25)._opts.endpointing_ms == 25
    assert "large" in make_stt(cat)._opts.keyterm
    assert not make_stt(cat, keyterms=False)._opts.keyterm


# ---- runs tag keeps the audio with its log ------------------------------------------

def test_tag_renames_audio_too(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    log = tmp_path / "20261220T153000_abc123.jsonl"
    write_jsonl([Event(0, 0, "call.start", {"label": ""}),
                 Event(1, 10, "audio.saved", {"file": log.with_suffix(".ogg").name, "offset_ms": 0})], log)
    log.with_suffix(".ogg").write_bytes(b"OggS")
    (tmp_path / "20261220T153000_abc123.stt.json").write_text("{}")
    (tmp_path / "20261220T153000_abc123.txt").write_text("a latte")
    monkeypatch.setattr(runs, "LOG_DIR", tmp_path)
    runs.main(["tag", "noise=loud"])
    assert (tmp_path / "20261220T153000_abc123_noise-loud.stt.json").exists()
    assert (tmp_path / "20261220T153000_abc123_noise-loud.txt").read_text() == "a latte"
    new = tmp_path / "20261220T153000_abc123_noise-loud.jsonl"
    assert new.with_suffix(".ogg").read_bytes() == b"OggS"
    assert not log.with_suffix(".ogg").exists()
    saved = next(e for e in read_jsonl(new) if e.type == "audio.saved")
    assert saved.data["file"] == new.with_suffix(".ogg").name


def test_live_test_script_and_free_text(tmp_path, monkeypatch, capsys):
    lines = script_lines("LIVE")
    assert lines[0].startswith("Hi, can I get two large iced americanos") and lines[-1] == "Yes, that's right."
    assert len(lines) == 5
    log = tmp_path / "20261220T153000_abc123.jsonl"
    write_jsonl([Event(0, 0, "call.start", {}), Event(1, 10, "stt.final", {"text": "a live americano"})], log)
    stt_replay.main([str(log), "--live-only", "--text", "a large americano"])
    out = capsys.readouterr().out
    assert 'SCORE vs what you said: "a large americano"' in out and "missed key words: large" in out


def test_other_models_go_through_livekit_inference(cat, monkeypatch):
    from livekit.agents import inference

    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s")
    monkeypatch.setenv("LIVEKIT_URL", "wss://example.livekit.cloud")
    stt = make_stt(cat, model="assemblyai/universal-3-5-pro")
    assert isinstance(stt, inference.STT)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    assert isinstance(make_stt(cat), inference.STT)  # nova-3 without a Deepgram key: via LiveKit too


def test_extra_words_are_counted_apart_from_missed_ones():
    # background chatter adds words; that shouldn't look like the customer was misheard
    s = score("a large americano", "excuse me a large americano is the table free over there")
    assert (s.missed_words, s.extra_words) == (0, 8) and s.miss_rate == 0
    assert s.wer == 8 / 3
    s = score("a large americano please", "a lodge americano")
    assert (s.missed_words, s.extra_words, s.errors) == (2, 0, 2)
