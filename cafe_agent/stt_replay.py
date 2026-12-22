"""Re-run speech-to-text on a saved call's audio, and score transcripts against a script.

  python -m cafe_agent.stt_replay                          # newest run that has audio
  python -m cafe_agent.stt_replay logs/<run>.jsonl --script S12
  python -m cafe_agent.stt_replay --endpointing-ms 25      # try another setting on the same audio
  python -m cafe_agent.stt_replay --no-keyterms
  python -m cafe_agent.stt_replay --model assemblyai/universal-3-5-pro   # another speech-to-text model
  python -m cafe_agent.stt_replay --script LIVE            # score against the order in LIVE_TEST.md
  python -m cafe_agent.stt_replay --text "a large americano and a blueberry muffin"
  python -m cafe_agent.stt_replay --live-only --script S01 # just score the live transcript, no Deepgram call

It prints what the live call heard and what the replay hears, each line with its position in
the audio (m:ss.s) so you can jump there in a player. With --script or --text it also prints the word
error rate and the key words (menu items, sizes, "that's it") that were missed. Needs DEEPGRAM_API_KEY (or LiveKit keys for --model) unless --live-only.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .audio import CUSTOMER, audio_offset_ms, audio_path_for, clock, load_channel
from .events import read_jsonl
from .menu import default_catalog
from .wer import score, script_lines

LOG_DIR = Path(os.getenv("CALL_LOG_DIR", "logs"))
RATE = 16000
FRAME = RATE // 50  # 20 ms


@dataclass
class Line:
    at_ms: float  # position in the audio
    text: str


def newest_with_audio(folder: Path) -> Path:
    logs = [p for p in sorted(folder.glob("*.jsonl")) if audio_path_for(p).exists()]
    if not logs:
        raise SystemExit(f"no runs with audio in {folder}/ yet (each call saves <run>.ogg next to its log)")
    return logs[-1]


def live_lines(log: Path) -> list[Line]:
    events = read_jsonl(log)
    offset = audio_offset_ms(events) or 0
    return [Line(e.t_ms - offset, e.data.get("text", "")) for e in events
            if e.type == "stt.final" and e.data.get("text", "").strip()]


TAIL_SILENCE_S = 1.5  # lets the last phrase end-point before the stream closes


async def replay(samples, stt, speed: float = 1.0) -> list[Line]:
    """Stream samples into stt and return its final transcripts.

    speed 1 feeds the audio at real speed, like a live call (needed by turn-based models such as
    Flux); 2 is twice as fast; 0 sends it all at once (only some providers cope with that).
    """
    import numpy as np
    from livekit import rtc
    from livekit.agents import APIConnectOptions
    from livekit.agents.stt import SpeechEventType

    samples = np.concatenate([samples, np.zeros(int(RATE * TAIL_SILENCE_S), dtype=samples.dtype)])
    # the default 10 s wait for the last results is too short when audio arrives faster than real time
    stream = stt.stream(conn_options=APIConnectOptions(final_response_timeout=120))
    out: list[Line] = []
    loop = asyncio.get_running_loop()

    async def feed():
        t0 = loop.time()
        for n, i in enumerate(range(0, len(samples), FRAME)):
            chunk = samples[i:i + FRAME]
            stream.push_frame(rtc.AudioFrame(chunk.tobytes(), RATE, 1, len(chunk)))
            if speed > 0:
                await asyncio.sleep(max(0.0, t0 + (n + 1) * FRAME / RATE / speed - loop.time()))
            elif n % 50 == 0:
                await asyncio.sleep(0)
        stream.end_input()

    feeder = asyncio.create_task(feed())
    try:
        async for ev in stream:
            if ev.type == SpeechEventType.FINAL_TRANSCRIPT and ev.alternatives:
                alt = ev.alternatives[0]
                if alt.text.strip():
                    out.append(Line(alt.start_time * 1000, alt.text))
        await feeder
    finally:
        feeder.cancel()
    return out


def print_lines(title: str, lines: list[Line]) -> None:
    print(f"\n{title}")
    for l in lines or [Line(0, "(nothing)")]:
        print(f"  {clock(l.at_ms):>7}  {l.text}")


def print_score(title: str, reference: str, lines: list[Line], terms: list[str]) -> None:
    s = score(reference, " ".join(l.text for l in lines), terms)
    missed = ", ".join(s.missed_terms) or "none"
    print(f"  {title:<8} missed {s.miss_rate:6.1%} ({s.missed_words}/{s.ref_words} words)  extra words {s.extra_words}"
          f"  WER {s.wer:6.1%}  missed key words: {missed}")


async def run(a) -> int:
    log = a.run or newest_with_audio(LOG_DIR)
    if log.suffix == ".ogg":
        log = log.with_suffix(".jsonl")
    audio = audio_path_for(log)
    if not log.exists():
        raise SystemExit(f"{log} not found")
    catalog = default_catalog()
    print(f"run:   {log}")
    print(f"audio: {audio if audio.exists() else '(none saved for this run)'}")

    live = live_lines(log)
    print_lines("LIVE (what the call heard)", live)

    replayed = None
    if not a.live_only:
        if not audio.exists():
            raise SystemExit("this run has no audio to replay; use --live-only")
        from .stt import DEFAULT_MODEL, default_model
        if (a.model or default_model()) == DEFAULT_MODEL and not os.getenv("DEEPGRAM_API_KEY"):
            raise SystemExit("DEEPGRAM_API_KEY is not set (put it in .env)")
        if (a.model or default_model()) != DEFAULT_MODEL and not os.getenv("LIVEKIT_API_KEY"):
            raise SystemExit("other models go through LiveKit Inference: LIVEKIT_URL/API_KEY/API_SECRET must be set")
        import aiohttp

        from .stt import default_model, make_stt

        samples = load_channel(audio, CUSTOMER, RATE)
        async with aiohttp.ClientSession() as http:
            stt = make_stt(catalog, model=a.model, endpointing_ms=a.endpointing_ms,
                           keyterms=not a.no_keyterms, http_session=http)
            replayed = await replay(samples, stt, speed=a.speed)
        settings = f"{a.model or default_model()}, endpointing {a.endpointing_ms if a.endpointing_ms is not None else 'default'} ms, " \
                   f"keyterms {'off' if a.no_keyterms else 'on'}"
        print_lines(f"REPLAY ({settings})", replayed)

    if a.script or a.text:
        reference = a.text or " ".join(script_lines(a.script))
        terms = catalog.keyterms()
        print(f"\nSCORE vs {'what you said' if a.text else a.script.upper()}: \"{reference}\"")
        print_score("live", reference, live, terms)
        if replayed is not None:
            print_score("replay", reference, replayed, terms)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", nargs="?", type=Path, help="run log (.jsonl) or its audio (.ogg); default: newest with audio")
    p.add_argument("--script", help="score against this script's lines in tests/audio/SCRIPTS.md, e.g. S07")
    p.add_argument("--text", help="score against this text: what you actually said in the call")
    p.add_argument("--endpointing-ms", type=int, help="override STT_ENDPOINTING_MS for the replay")
    p.add_argument("--model", help="speech-to-text model, e.g. deepgram/flux-general-en, "
                                    "assemblyai/universal-3-5-pro (default: STT_MODEL or deepgram/nova-3)")
    p.add_argument("--no-keyterms", action="store_true", help="replay without the menu word list")
    p.add_argument("--speed", type=float, default=1.0,
                   help="feed speed: 1 = real time like a live call (default), 2 = twice as fast, 0 = all at once")
    p.add_argument("--live-only", action="store_true", help="don't call Deepgram; only show/score the live transcript")
    return asyncio.run(run(p.parse_args(argv)))


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    sys.exit(main())
