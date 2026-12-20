"""Call audio saved next to each run log.

LiveKit records a call as one stereo Ogg/Opus file: channel 0 is the customer (after noise
cancellation, i.e. what speech-to-text heard), channel 1 is the agent. We keep it as
``<run>.ogg`` beside ``<run>.jsonl``. The log's ``audio.saved`` event holds ``offset_ms``:
the event-log time at which the audio starts, so ``audio time = t_ms - offset_ms``.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

CUSTOMER, AGENT = 0, 1


def audio_path_for(log_path: Path) -> Path:
    return log_path.with_suffix(".ogg")


def load_channel(path: Path, channel: int = CUSTOMER, rate: int = 16000) -> np.ndarray:
    """One channel of an audio file as 16-bit mono samples at ``rate``."""
    import av

    out: list[np.ndarray] = []
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16p", rate=rate)  # planar: one row per channel
        for frame in container.decode(stream):
            for f in resampler.resample(frame):
                out.append(f.to_ndarray())
        for f in resampler.resample(None):
            out.append(f.to_ndarray())
    if not out:
        return np.zeros(0, dtype=np.int16)
    data = np.concatenate(out, axis=1)
    if channel >= data.shape[0]:
        raise ValueError(f"{path} has {data.shape[0]} channel(s), no channel {channel}")
    return np.ascontiguousarray(data[channel], dtype=np.int16)


def audio_offset_ms(events) -> int | None:
    for e in events:
        if e.type == "audio.saved":
            return int(e.data.get("offset_ms", 0))
    return None


def clock(ms: float) -> str:
    """Audio position as m:ss.s, for jumping to a moment in a player."""
    ms = max(ms, 0)
    return f"{int(ms // 60000)}:{(ms % 60000) / 1000:04.1f}"
