import asyncio

from cafe_agent import stt, stt_compare
from cafe_agent.events import Event, write_jsonl
from tests.test_audio_eval import write_stereo_ogg


class HearsFixed:
    """A fake speech-to-text that 'hears' a fixed text, different per model."""

    def __init__(self, text):
        self.text = text

    def stream(self, **kw):
        text = self.text

        class S:
            ended = asyncio.Event()

            def push_frame(self, f):
                pass

            def end_input(self):
                self.ended.set()

            def __aiter__(self):
                return self.gen()

            async def gen(self):
                from livekit.agents.stt import SpeechData, SpeechEvent, SpeechEventType

                await self.ended.wait()
                yield SpeechEvent(type=SpeechEventType.FINAL_TRANSCRIPT,
                                  alternatives=[SpeechData(language="en", text=text, start_time=0.1)])
        s = S()
        s.ended = asyncio.Event()
        return s


def make_run(folder, name, label="", heard="a live americano", typed=None):
    log = folder / f"{name}.jsonl"
    write_jsonl([Event(0, 0, "call.start", {"label": label}),
                 Event(1, 500, "stt.final", {"text": heard}),
                 Event(2, 900, "audio.saved", {"offset_ms": 0})], log)
    write_stereo_ogg(log.with_suffix(".ogg"), seconds=0.5)
    if typed:
        log.with_suffix(".txt").write_text(typed)
    return log


def test_compares_settings_against_references(tmp_path, monkeypatch, capsys):
    make_run(tmp_path, "20261220T144239_85cc8612fd9b", typed="a large americano")          # typed reference
    make_run(tmp_path, "20261220T143005_c58125612f7b", label="S01 noise=on",                 # label reference
             heard="hi can I get a medium oat latte and a butter croissant please that's it yes that's right")
    make_run(tmp_path, "20261220T144446_72878a345fea")                                        # via --ref
    make_run(tmp_path, "20261220T150000_aaaaaa111111")                                        # no reference
    heard = {"deepgram/nova-3": "a large americano", "deepgram/flux-general-en": "a lunch americano"}

    def fake_make_stt(catalog, *, model=None, endpointing_ms=None, keyterms=True, http_session=None):
        if model not in heard:
            raise RuntimeError("model not available")
        return HearsFixed(heard[model])

    monkeypatch.setattr(stt, "make_stt", fake_make_stt)
    csv = tmp_path / "out.csv"
    assert stt_compare.main(["--dir", str(tmp_path), "--speed", "0", "--ref", "72878a=a large americano",
                             "--settings", "current,flux,assemblyai", "--csv", str(csv)]) == 0
    out = capsys.readouterr().out
    assert "skip  20261220T150000_aaaaaa111111.jsonl: no reference" in out
    assert "12-20 14:42 85cc86 typed" in out and "12-20 14:30 c58125 S01" in out and "--ref text" in out
    # typed run: live heard "live" (1 error / 3 words), current hears it perfectly, flux gets one wrong
    row = next(l for l in out.splitlines() if l.startswith("12-20 14:42 85cc86 typed"))
    assert row.split()[4:7] == ["33.3%", "0.0%", "33.3%"] and row.split()[7] == "ERR"
    assert "assemblyai: error: RuntimeError: model not available" in out
    assert csv.read_text().count("\n") == 1 + 3 * 4  # header + 3 runs x (live + 3 settings)


def test_nothing_to_compare(tmp_path):
    try:
        stt_compare.main(["--dir", str(tmp_path)])
    except SystemExit as e:
        assert "nothing to compare" in str(e)
    else:
        raise AssertionError


def test_unknown_setting(tmp_path):
    try:
        stt_compare.main(["--dir", str(tmp_path), "--settings", "whisper"])
    except SystemExit as e:
        assert "unknown setting" in str(e)
    else:
        raise AssertionError


def fake_stt(monkeypatch, heard, calls=None):
    def fake_make_stt(catalog, *, model=None, endpointing_ms=None, keyterms=True, http_session=None):
        if calls is not None:
            calls.append(model)
        if model not in heard:
            raise RuntimeError("model not available")
        return HearsFixed(heard[model])

    monkeypatch.setattr(stt, "make_stt", fake_make_stt)


def test_transcripts_are_saved_and_reused(tmp_path, monkeypatch, capsys):
    log = make_run(tmp_path, "20261220T144239_85cc8612fd9b")  # no reference yet
    calls = []
    fake_stt(monkeypatch, {"deepgram/nova-3": "a large americano"}, calls)
    assert stt_compare.main(["--dir", str(tmp_path), "--speed", "0", "--transcribe-only",
                             "--settings", "current,assemblyai", "85cc86"]) == 0
    saved = stt_compare.load_cache(log)
    assert saved["current"]["lines"][0][1] == "a large americano" and "error" in saved["assemblyai"]
    assert sorted(calls) == ["assemblyai/universal-3-5-pro", "deepgram/nova-3"]

    # later: type the reference and score; only the failed setting is tried again
    log.with_suffix(".txt").write_text("a large americano")
    calls.clear()
    assert stt_compare.main(["--dir", str(tmp_path), "--speed", "0", "--settings", "current,assemblyai"]) == 0
    assert calls == ["assemblyai/universal-3-5-pro"]
    out = capsys.readouterr().out
    assert "1 transcript(s) already saved, 1 to make" in out
    row = next(l for l in out.splitlines() if l.startswith("12-20 14:42 85cc86 typed"))
    assert row.split()[5] == "0.0%"

    # a setting whose options changed is transcribed again
    calls.clear()
    monkeypatch.setitem(stt_compare.SETTINGS, "current", ("deepgram/nova-3", 500, True))
    stt_compare.main(["--dir", str(tmp_path), "--speed", "0", "--settings", "current", "--transcribe-only"])
    assert calls == ["deepgram/nova-3"]
