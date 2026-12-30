"""LiveKit voice agent: Deepgram -> Claude -> ElevenLabs, with every step recorded to the event log.

Run locally (needs the keys in .env):
    python -m livekit.agents download-files   # once: VAD / turn-detector weights
    python -m cafe_agent.agent dev
    python -m cafe_agent.agent dev --name "S01 noise=loud"   # name the calls this worker takes
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, StopResponse, cli, function_tool, inference, room_io
from livekit.plugins import anthropic, elevenlabs, noise_cancellation, silero

from .cart import Cart
from .closing import CallCloser
from .db import persist_call
from .events import EventLog
from .menu import Catalog, default_catalog
from .prompt import FAREWELL, GREETING, build_instructions
from .recorder import CallRecorder
from .stt import make_stt
from .turns import is_noise_only
from .tools import ToolRunner, tool_schemas
from .voice_lock import VoiceLock, default_threshold, load_extractor, own_voice_only, voice_lock_on

load_dotenv()
logger = logging.getLogger("cafe_agent")

CALL_MAX_SECONDS = int(os.getenv("CALL_MAX_SECONDS", "90"))
WRAP_UP_SECONDS = 15  # warn the agent this long before the cap
LOG_DIR = Path(os.getenv("CALL_LOG_DIR", "logs"))
# Save each call's audio as <run>.ogg next to its log. "1" (default) records, "0" doesn't,
# "cloud" leaves it to the LiveKit Cloud project's recording setting. Recording also uploads
# the session to LiveKit Cloud's Agent Observability, where you can play it back.
RECORD_AUDIO = os.getenv("RECORD_AUDIO", "1").strip().lower()
# After each recorded call, transcribe its audio with these speech-to-text settings in the background
# (see stt_compare): "all" (default), a comma list such as "current,assemblyai", or "off".
AUTO_STT = os.getenv("AUTO_STT", "all").strip()
TRACE = os.getenv("TRACE", "1") == "1"  # print a readable live trace to the terminal


def run_label() -> str:
    """The experiment name: --name on the command line (passed on as RUN_LABEL), e.g. "S01 noise=loud"."""
    return os.getenv("RUN_LABEL", "").strip()


def take_name_arg(argv: list[str]) -> tuple[list[str], str | None]:
    """Pull --name X / --name=X out of argv (LiveKit's CLI doesn't know it) and return the rest."""
    rest, name, i = [], None, 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--name":
            if i + 1 >= len(argv):
                raise SystemExit("--name needs a value, e.g. --name \"S01 noise=loud\"")
            name, i = argv[i + 1], i + 2
            continue
        if arg.startswith("--name="):
            name = arg.split("=", 1)[1]
        else:
            rest.append(arg)
        i += 1
    return rest, name


def start_stt_comparison(log: Path) -> None:
    """Transcribe this call's audio with every speech-to-text setting, in a separate process."""
    if AUTO_STT.lower() in ("", "0", "off", "no") or not log.with_suffix(".ogg").exists():
        return
    out = log.with_name(log.stem + ".stt.log")
    try:
        with open(out, "w") as fh:
            subprocess.Popen(
                [sys.executable, "-m", "cafe_agent.stt_compare", "--transcribe-only", "--settings", AUTO_STT,
                 "--dir", str(log.parent), log.name],
                stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        logger.info("comparing speech-to-text settings on this call in the background: %s", out)
    except OSError:
        logger.exception("could not start the speech-to-text comparison")


def make_tools(runner: ToolRunner, catalog: Catalog) -> list:
    """One raw-schema LiveKit tool per catalog tool; raw so *we* validate the LLM's arguments."""
    tools = []
    for schema in tool_schemas(catalog):
        name = schema["name"]

        async def _call(raw_arguments: dict[str, object], _name: str = name) -> str:
            return json.dumps(runner.call(_name, dict(raw_arguments)), separators=(",", ":"))

        tools.append(function_tool(_call, raw_schema=schema))
    return tools


def trace_printer():
    """Readable one-line-per-event trace, so a live test can be followed without the dashboard."""
    last_status: dict[str, str] = {}

    def show(ev) -> None:
        d, t = ev.data, f"{ev.t_ms / 1000:6.1f}s"
        if ev.type == "stt.final":
            print(f"{t}  YOU    {d['text']!r}" if d["text"].strip() else f"{t}  YOU    (empty transcript)", flush=True)
        elif ev.type == "agent.text":
            print(f"{t}  AGENT  {d['text']}" + ("  [interrupted]" if d.get("interrupted") else ""), flush=True)
        elif ev.type == "tool.call":
            print(f"{t}  TOOL   {d['name']} {json.dumps(d['args'])}", flush=True)
        elif ev.type == "tool.error":
            print(f"{t}  ERROR  {d['name']}: {d['error']} ({d['kind']})", flush=True)
        elif ev.type == "cart.snapshot":
            items = ", ".join(l["description"] for l in d["lines"]) or "empty"
            print(f"{t}  CART   {items} | ${d['total_cents'] / 100:.2f} | {d['phase']}", flush=True)
        elif ev.type == "turn.ignored":
            print(f"{t}  {'OTHER' if d.get('reason') == 'other_voice' else 'NOISE'}  ignored {d['text']!r}", flush=True)
        elif ev.type == "voice.check":
            print(f"{t}  VOICE  {d['status']}" + ("" if d["score"] is None else f" {d['score']:.2f}")
                  + f" ({d['seconds']:.1f} s of speech)", flush=True)
        elif ev.type == "call.end":
            print(f"{t}  END    {d['reason']}", flush=True)
        elif ev.type == "agent.speech.stop" and d.get("interrupted"):
            print(f"{t}  BARGE  agent cut off", flush=True)
        elif ev.type == "metric.update":
            for m in d["scorecard"]["metrics"]:
                if m["status"] != "pending" and last_status.get(m["key"]) != m["status"]:
                    last_status[m["key"]] = m["status"]
                    print(f"{t}  SCORE  {m['name']}: {m['status'].upper()} - {m['summary']}", flush=True)

    return show


class CafeAgent(Agent):
    def __init__(self, runner: ToolRunner, catalog: Catalog, voice: VoiceLock | None = None):
        super().__init__(instructions=build_instructions(catalog), tools=make_tools(runner, catalog))
        self._runner = runner
        self._voice = voice

    async def stt_node(self, audio, model_settings):
        lock = self._voice
        events = Agent.default.stt_node(self, lock.hear(audio) if lock else audio, model_settings)
        async for event in (own_voice_only(events, lock, self._runner.log) if lock else events):
            yield event

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        text = new_message.text_content or ""
        if is_noise_only(text):
            self._runner.log.emit("turn.ignored", text=text)
            raise StopResponse()  # a cough or a lone "um": don't answer it

    async def on_enter(self) -> None:
        self.session.say(GREETING)  # fixed wording, spoken without waiting for the LLM


def build_session(proc: JobProcess, catalog: Catalog) -> AgentSession:
    tts_kwargs = {"model": os.getenv("ELEVEN_MODEL", "eleven_flash_v2_5")}
    if os.getenv("ELEVEN_VOICE_ID"):
        tts_kwargs["voice_id"] = os.environ["ELEVEN_VOICE_ID"]
    return AgentSession(
        stt=make_stt(catalog),
        llm=anthropic.LLM(
            model=os.getenv("LLM_MODEL", "claude-haiku-5-5"),
            effort=os.getenv("LLM_EFFORT", "low"),  # voice needs fast replies; no temperature (rejected by current models)
            caching="ephemeral",
        ),
        tts=elevenlabs.TTS(**tts_kwargs),
        vad=proc.userdata["vad"],
        turn_handling={
            "turn_detection": inference.TurnDetector(),
            "endpointing": {"min_delay": 0.4, "max_delay": 3.0},
            # 0.5 s of speech before the agent stops talking: a cough or throat clear is shorter.
            "interruption": {"min_duration": float(os.getenv("INTERRUPT_MIN_SECONDS", "0.5")), "resume_false_interruption": True,
                             "false_interruption_timeout": 1.0},
        },
        max_tool_steps=6,
    )


def run_settings() -> dict:
    """What this run was set up with, saved in the log so unnamed runs can still be told apart."""
    from .stt import default_endpointing_ms, default_model

    commit = ""
    try:
        import subprocess
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                timeout=2, cwd=Path(__file__).resolve().parent).stdout.strip()
    except Exception:
        pass
    return {
        "stt_model": default_model(), "stt_endpointing_ms": default_endpointing_ms(),
        "noise_filter": os.getenv("NOISE_FILTER", "bvc"), "llm": os.getenv("LLM_MODEL", "claude-haiku-5-5"),
        "interrupt_min_seconds": float(os.getenv("INTERRUPT_MIN_SECONDS", "0.5")), "code": commit,
        "voice_lock": default_threshold() if voice_lock_on() else None,
    }


def noise_filter():
    """NOISE_FILTER: bvc (default; removes noise and other people's voices), nc (noise only, gentler
    on the customer's own voice) or off."""
    kind = os.getenv("NOISE_FILTER", "bvc").strip().lower()
    return {"bvc": noise_cancellation.BVC, "nc": noise_cancellation.NC}.get(kind, lambda: None)()


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()
    proc.userdata["voiceprints"] = load_extractor() if voice_lock_on() else None


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session(agent_name=os.getenv("AGENT_NAME", ""))
async def entrypoint(ctx: JobContext) -> None:
    catalog = default_catalog()
    call_id = uuid.uuid4().hex[:12]
    started_at = datetime.now(timezone.utc)

    events = EventLog()
    wall_t0 = time.time()  # the event log's t=0 on the wall clock, to line the audio up with it
    cart = Cart(catalog)
    runner = ToolRunner(cart, events)

    await ctx.connect()
    if TRACE:  # subscribe before the recorder so each event prints before the score it causes
        events.subscribe(trace_printer())
    recorder = CallRecorder(
        events, catalog,
        send=lambda payload: ctx.room.local_participant.publish_data(payload, reliable=True, topic="events"),
    )
    recorder.start_publishing()
    events.emit("call.start", call_id=call_id, room=ctx.room.name, label=run_label(), settings=run_settings())

    session = build_session(ctx.proc, catalog)
    recorder.attach(session)

    ending = False

    async def end_call(reason: str) -> None:
        """Hang up: record why, stop the agent, and close the room so the customer is disconnected too."""
        nonlocal ending
        if ending:
            return
        ending = True
        recorder.end(reason)
        await recorder.flush(1.0, stop=False)  # let the browser see call.end and the final scorecard
        await session.aclose()
        try:
            await ctx.delete_room()
        except Exception:
            logger.warning("could not delete room %s", ctx.room.name, exc_info=True)
        ctx.shutdown(reason)

    async def say_farewell() -> None:
        await session.say(FAREWELL, allow_interruptions=False).wait_for_playout()

    closer = CallCloser(events, end_call, say_farewell)

    async def time_limit() -> None:
        await asyncio.sleep(max(CALL_MAX_SECONDS - WRAP_UP_SECONDS, 0))
        if ending:
            return
        session.generate_reply(instructions=(
            "We are almost out of time. If the order isn't confirmed, call review_order now, "
            "read it back and ask for a yes. Keep it brief."))
        await asyncio.sleep(WRAP_UP_SECONDS)
        if ending:
            return
        recorder.end("time_limit")
        await session.say("Sorry, that's the end of the demo call. Thanks for trying it!",
                          allow_interruptions=False).wait_for_playout()
        await end_call("time_limit")

    timer = asyncio.create_task(time_limit())

    def save_audio(dest: Path) -> None:
        # By now LiveKit has closed the session and finished writing its recording.
        rec = getattr(session, "_recorder_io", None)
        src = getattr(rec, "output_path", None) or ctx.session_directory / "audio.ogg"
        started = getattr(rec, "recording_started_at", None)
        if not src or not Path(src).exists() or Path(src).stat().st_size == 0:
            if RECORD_AUDIO != "0":
                logger.info("no call audio was recorded")
            return
        try:
            shutil.copyfile(src, dest)
        except OSError:
            logger.exception("could not save call audio")
            return
        offset = round((started - wall_t0) * 1000) if started else 0
        events.emit("audio.saved", file=dest.name, offset_ms=offset, channels=["customer", "agent"])
        logger.info("call audio: %s", dest)

    async def on_shutdown() -> None:
        timer.cancel()
        closer.cancel()
        recorder.end("shutdown")
        await recorder.flush()
        all_events = events.events
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        slug = "".join(c if c.isalnum() else "-" for c in run_label()).strip("-")
        name = f"{started_at:%Y%m%dT%H%M%S}_{call_id}" + (f"_{slug}" if slug else "")
        save_audio(LOG_DIR / f"{name}.ogg")
        events.to_jsonl(LOG_DIR / f"{name}.jsonl")
        logger.info("call log: %s", LOG_DIR / f"{name}.jsonl")
        start_stt_comparison(LOG_DIR / f"{name}.jsonl")
        if dsn := os.getenv("DATABASE_URL"):
            try:
                await persist_call(dsn, call_id=call_id, room=ctx.room.name, started_at=started_at,
                                   ended_at=datetime.now(timezone.utc), events=all_events,
                                   scorecard=recorder.scorecard())
            except Exception:
                logger.exception("failed to persist call %s", call_id)

    ctx.add_shutdown_callback(on_shutdown)

    record = {"1": True, "0": False}.get(RECORD_AUDIO)
    voiceprints = ctx.proc.userdata["voiceprints"]
    logger.info("voice lock: %s", f"on, threshold {default_threshold()}" if voiceprints else "off (set VOICE_LOCK=1)")
    await session.start(
        agent=CafeAgent(runner, catalog, VoiceLock(voiceprints) if voiceprints else None),
        **({} if record is None else {"record": record}),
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(noise_cancellation=noise_filter()),
        ),
    )


if __name__ == "__main__":
    sys.argv[1:], name = take_name_arg(sys.argv[1:])
    if name is not None:
        os.environ["RUN_LABEL"] = name  # inherited by the job processes that run each call
        print(f"calls will be named: {name}")
    cli.run_app(server)
