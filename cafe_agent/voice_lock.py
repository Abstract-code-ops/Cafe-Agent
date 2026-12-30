"""Voice lock: only the person who started the order can change it.

The first few seconds the customer speaks become their voiceprint. After that, every phrase the
speech-to-text finishes is cut out of the microphone audio by its own start and end time and compared
with the voiceprint. A phrase in another voice (someone at the next table ordering their own drink)
is dropped before turn detection or the LLM sees it. Turn it on with VOICE_LOCK=1.

What it can't do:
  - Two people talking at the same moment come back as one phrase, which is kept or dropped whole.
  - A phrase with under 0.8 s of speech ("Yes.", "No thanks.") is too short to judge, so it is let through.
  - Whoever speaks first is the customer. There is no "my friend will order now".
  - It filters words, not sound: another voice can still make the agent stop talking.

The voiceprint is kept in memory for the length of the call and never saved; the event log only
gets the match score of each phrase (voice.check), which is what you tune VOICE_LOCK_THRESHOLD from.
"""
from __future__ import annotations

import asyncio
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from livekit.agents import stt

MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
             "wespeaker_en_voxceleb_resnet34.onnx")  # 27 MB, runs on one CPU thread
MODEL_PATH = Path.home() / ".cache" / "cafe-agent" / "wespeaker_en_voxceleb_resnet34.onnx"

RATE = 16000  # what the model listens at
ENROLL_SECONDS = 3.0  # speech needed before the lock closes
MIN_CHECK_SECONDS = 0.8  # shorter phrases can't be judged: under this the customer's own voice often scores low
MAX_CHECK_SECONDS = 6.0  # enough to decide; keeps a check under ~0.3 s
KEEP_SECONDS = 60.0  # microphone audio kept to cut phrases from
PAD_SECONDS = 0.1  # slack around a phrase's word times
GAP_SECONDS = 0.5  # a hole this long in the audio means the microphone was muted


def voice_lock_on() -> bool:
    return os.getenv("VOICE_LOCK", "0").strip().lower() in ("1", "on", "true", "yes")


def default_threshold() -> float:
    # Tried on seven public sample voices: at 0.35 it dropped 6% of the customer's own one-second phrases
    # and none of the longer ones, and let through 0-4% of other people's. Tune it on your own calls
    # from the VOICE trace lines.
    return float(os.getenv("VOICE_LOCK_THRESHOLD", "0.35"))


def load_extractor():
    """The voiceprint model, downloaded on first use."""
    import sherpa_onnx

    if not MODEL_PATH.exists():
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODEL_PATH.with_suffix(".part")
        urllib.request.urlretrieve(MODEL_URL, tmp)
        tmp.replace(MODEL_PATH)
    return sherpa_onnx.SpeakerEmbeddingExtractor(
        sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(MODEL_PATH), num_threads=1))


def to_model_rate(samples: np.ndarray, rate: int) -> np.ndarray:
    """LiveKit sends 24 kHz; the model wants 16 kHz."""
    if rate != RATE and len(samples):
        n = int(len(samples) * RATE / rate)
        samples = np.interp(np.arange(n) * (rate / RATE), np.arange(len(samples)), samples)
    return samples.astype(np.float32)


def active_speech(samples: np.ndarray, rate: int) -> np.ndarray:
    """Drop the quiet 20 ms frames, so silence and faint background don't blur the voiceprint."""
    n = rate // 50
    frames = samples[: len(samples) // n * n].reshape(-1, n)
    if not len(frames):
        return frames.reshape(-1)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    return frames[rms > max(rms.max() * 0.05, 1e-4)].reshape(-1)


@dataclass(frozen=True)
class Verdict:
    status: str  # enrolling | match | other | too_short | untimed
    score: float | None  # 1 = same voice, 0 = unrelated; None when nothing was compared
    seconds: float  # speech in the phrase


class VoiceLock:
    """One per call: hear() the microphone, then clip() and check() each phrase the speech-to-text finishes."""

    def __init__(self, extractor, threshold: float | None = None, clock=time.monotonic):
        self._extractor = extractor
        self.threshold = default_threshold() if threshold is None else threshold
        self._clock = clock
        self._rate = RATE
        self._chunks: list[np.ndarray] = []  # the last KEEP_SECONDS of microphone audio, int16 mono
        self._kept = 0  # samples in _chunks
        self._end = 0.0  # seconds from the first frame to the end of _chunks
        self._first_frame_at: float | None = None
        self._offset: float | None = None  # session time of the first frame (see clip)
        self._enroll: list[np.ndarray] = []
        self._voiceprint: np.ndarray | None = None

    def push(self, frame) -> None:
        samples = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels).mean(axis=1).astype(np.int16)
        self._rate = frame.sample_rate
        seconds = len(samples) / self._rate
        if self._first_frame_at is None:
            self._first_frame_at = self._clock() - seconds
        behind = self._clock() - seconds - self._first_frame_at - self._end
        if behind > GAP_SECONDS:  # the microphone was muted: keep the audio lined up with the clock
            self._append(np.zeros(int(min(behind, KEEP_SECONDS) * self._rate), dtype=np.int16))
            self._end += behind - min(behind, KEEP_SECONDS)
        self._append(samples)
        while self._kept - len(self._chunks[0]) > KEEP_SECONDS * self._rate:
            self._kept -= len(self._chunks.pop(0))

    def _append(self, samples: np.ndarray) -> None:
        self._chunks.append(samples)
        self._kept += len(samples)
        self._end += len(samples) / self._rate

    async def hear(self, audio):
        """Pass the microphone audio through to the speech-to-text, keeping a copy to cut phrases from."""
        async for frame in audio:
            self.push(frame)
            yield frame

    def clip(self, said: stt.SpeechData) -> np.ndarray | None:
        """The microphone audio of one finished phrase, or None if its times can't be placed.

        A phrase's times count from the session start, and each word says how far into the session the
        speech-to-text's own clock began (start_time_offset). The first one we see is where our audio begins.
        """
        if not said.words or said.end_time <= said.start_time:
            return None
        if self._offset is None:
            self._offset = said.words[0].start_time_offset
        oldest = self._end - self._kept / self._rate
        start, end = said.start_time - self._offset - oldest, said.end_time - self._offset - oldest
        if start < 0 or end > self._kept / self._rate + GAP_SECONDS:
            return None
        audio = np.concatenate(self._chunks)
        return audio[max(0, int((start - PAD_SECONDS) * self._rate)): int((end + PAD_SECONDS) * self._rate)]

    def check(self, audio: np.ndarray | None) -> Verdict:
        """Judge one phrase. Runs in a thread, one phrase at a time."""
        if audio is None:
            return Verdict("untimed", None, 0.0)
        speech = active_speech(to_model_rate(audio / 32768, self._rate), RATE)
        seconds = round(len(speech) / RATE, 2)

        if self._voiceprint is None:
            self._enroll.append(speech)
            if sum(map(len, self._enroll)) >= ENROLL_SECONDS * RATE:
                self._voiceprint = self._embed(np.concatenate(self._enroll))
                self._enroll = []
            return Verdict("enrolling", None, seconds)
        if seconds < MIN_CHECK_SECONDS:
            return Verdict("too_short", None, seconds)
        score = round(float(self._voiceprint @ self._embed(speech[: int(MAX_CHECK_SECONDS * RATE)])), 2)
        return Verdict("match" if score >= self.threshold else "other", score, seconds)

    def _embed(self, speech: np.ndarray) -> np.ndarray:
        stream = self._extractor.create_stream()
        stream.accept_waveform(RATE, speech)
        stream.input_finished()
        v = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        return v / (np.linalg.norm(v) + 1e-9)


async def own_voice_only(events, lock: VoiceLock, log):
    """Pass speech-to-text events through, minus the phrases spoken in another voice."""
    async for event in events:
        if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives and event.alternatives[0].text.strip():
            said = event.alternatives[0]
            verdict = await asyncio.to_thread(lock.check, lock.clip(said))
            log.emit("voice.check", text=said.text, status=verdict.status, score=verdict.score, seconds=verdict.seconds)
            if verdict.status == "other":
                log.emit("turn.ignored", text=said.text, reason="other_voice")
                # An empty interim in its place clears the half-heard words the pipeline is holding.
                event = stt.SpeechEvent(type=stt.SpeechEventType.INTERIM_TRANSCRIPT,
                                        alternatives=[stt.SpeechData(language=said.language, text="")])
        yield event
