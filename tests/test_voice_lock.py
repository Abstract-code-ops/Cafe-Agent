import asyncio
from types import SimpleNamespace

import numpy as np
from livekit.agents import stt

from cafe_agent.events import EventLog
from cafe_agent.voice_lock import Verdict, VoiceLock, active_speech, own_voice_only, to_model_rate

RATE = 24000
SESSION_OFFSET = 7.25  # the session had been running this long when the first audio arrived
CUSTOMER, STRANGER = 220.0, 1900.0


class FakeExtractor:
    """Stands in for the voiceprint model: a "voice" is a tone, its print is the tone's spectrum."""

    def create_stream(self):
        return SimpleNamespace(accept_waveform=lambda rate, x: setattr(self, "x", x), input_finished=lambda: None)

    def compute(self, stream):
        return np.abs(np.fft.rfft(self.x, 512))


class Call:
    """A microphone feeding a VoiceLock in real time, 10 ms a frame, on a clock the test controls."""

    def __init__(self, threshold: float = 0.5):
        self.now = 100.0
        self.lock = VoiceLock(FakeExtractor(), threshold=threshold, clock=lambda: self.now)
        self.at = 0.0  # seconds of call so far

    def _push(self, pcm: np.ndarray) -> None:
        for i in range(0, len(pcm), RATE // 100):
            self.now += 0.01
            self.lock.push(SimpleNamespace(data=pcm[i:i + RATE // 100].tobytes(), sample_rate=RATE, num_channels=1))
        self.at += len(pcm) / RATE

    def silence(self, seconds: float) -> None:
        self._push(np.zeros(int(seconds * RATE), dtype=np.int16))

    def muted(self, seconds: float) -> None:
        self.now += seconds  # time passes, no audio arrives
        self.at += seconds

    def say(self, hz: float, seconds: float, text: str = "words") -> stt.SpeechEvent:
        """Someone speaks; returns the final transcript the speech-to-text would send for it."""
        start = self.at
        t = np.arange(int(seconds * RATE)) / RATE
        self._push((0.5 * np.sin(2 * np.pi * hz * t) * 32767).astype(np.int16))
        self.silence(0.4)
        return final(text, start, start + seconds)


def final(text: str, start: float, end: float) -> stt.SpeechEvent:
    word = SimpleNamespace(start_time_offset=SESSION_OFFSET)
    said = stt.SpeechData(language="en", text=text, start_time=start + SESSION_OFFSET,
                          end_time=end + SESSION_OFFSET, words=[word])
    return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[said])


def judge(call: Call, event: stt.SpeechEvent) -> Verdict:
    return call.lock.check(call.lock.clip(event.alternatives[0]))


def test_active_speech_drops_silence():
    x = np.concatenate([np.zeros(RATE), 0.5 * np.ones(RATE // 2), np.zeros(RATE)]).astype(np.float32)
    assert len(active_speech(x, RATE)) == RATE // 2
    assert len(active_speech(np.zeros(RATE, dtype=np.float32), RATE)) == 0
    assert len(active_speech(np.zeros(0, dtype=np.float32), RATE)) == 0


def test_resampling_an_empty_clip_is_empty():
    assert len(to_model_rate(np.zeros(0), RATE)) == 0
    assert len(to_model_rate(np.zeros(RATE), RATE)) == 16000


def test_first_three_seconds_enrol_then_other_voices_are_rejected():
    call = Call()
    assert judge(call, call.say(CUSTOMER, 2.0)).status == "enrolling"  # 2 s so far: still listening
    v = judge(call, call.say(CUSTOMER, 1.5))
    assert v.status == "enrolling" and 1.5 <= v.seconds <= 1.7  # 3.5 s said: the lock closes here

    v = judge(call, call.say(CUSTOMER, 1.0))
    assert v.status == "match" and v.score > 0.9

    v = judge(call, call.say(STRANGER, 1.0))
    assert v.status == "other" and v.score < 0.1

    assert judge(call, call.say(CUSTOMER, 1.0)).status == "match"
    assert judge(call, call.say(STRANGER, 0.2)).status == "too_short"


def test_a_late_transcript_is_judged_on_its_own_audio():
    """The stranger's words can arrive after the customer's next phrase has been handled."""
    call = Call()
    judge(call, call.say(CUSTOMER, 3.5))
    strangers = call.say(STRANGER, 2.0)
    customers = call.say(CUSTOMER, 1.5)
    assert judge(call, customers).status == "match"
    assert judge(call, strangers).status == "other"


def test_a_muted_microphone_does_not_shift_the_audio():
    call = Call()
    judge(call, call.say(CUSTOMER, 3.5))
    call.muted(20.0)
    call.say(CUSTOMER, 2.0)
    assert judge(call, call.say(STRANGER, 1.0)).status == "other"
    assert judge(call, call.say(CUSTOMER, 1.0)).status == "match"


def test_phrases_that_cannot_be_placed_are_let_through():
    call = Call()
    judge(call, call.say(CUSTOMER, 3.5))
    call.say(STRANGER, 1.0)
    no_words = stt.SpeechData(language="en", text="hello", start_time=8.0, end_time=9.0)
    assert call.lock.clip(no_words) is None
    assert judge(call, final("from the future", call.at + 5, call.at + 6)).status == "untimed"
    old = call.say(STRANGER, 1.0)
    call.silence(70.0)  # only the last minute of audio is kept
    assert judge(call, old).status == "untimed"


def test_only_the_customers_phrases_reach_the_pipeline():
    call, log = Call(), EventLog()
    events = [
        call.say(CUSTOMER, 3.5, "A small americano, please."),
        stt.SpeechEvent(type=stt.SpeechEventType.INTERIM_TRANSCRIPT,
                        alternatives=[stt.SpeechData(language="en", text="I want a large")]),
        call.say(STRANGER, 2.0, "I want a large mocha with caramel."),
        stt.SpeechEvent(type=stt.SpeechEventType.END_OF_SPEECH),
        call.say(CUSTOMER, 1.0, "And a blueberry muffin."),
    ]

    async def run():
        async def source():
            for event in events:
                yield event
        return [e async for e in own_voice_only(source(), call.lock, log)]

    out = asyncio.run(run())
    finals = [e.alternatives[0].text for e in out if e.type == stt.SpeechEventType.FINAL_TRANSCRIPT]
    assert finals == ["A small americano, please.", "And a blueberry muffin."]
    # the stranger's final became an empty interim, which wipes "I want a large" from the pipeline
    assert [(e.type.value, e.alternatives[0].text if e.alternatives else None) for e in out][1:4] == [
        ("interim_transcript", "I want a large"), ("interim_transcript", ""), ("end_of_speech", None)]
    assert [e.data["status"] for e in log.events if e.type == "voice.check"] == ["enrolling", "other", "match"]
    assert [e.data for e in log.events if e.type == "turn.ignored"] == [
        {"text": "I want a large mocha with caramel.", "reason": "other_voice"}]
