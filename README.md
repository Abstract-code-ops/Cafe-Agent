# Café voice agent

Voice ordering agent with a live, deterministic scorecard. See `PLAN.md`.

## Layout

| Path | What |
|---|---|
| `cafe_agent/menu.json`, `menu.py` | Menu catalog: IDs, options, prices (cents) |
| `cafe_agent/cart.py` | Order state machine (only tools change it) |
| `cafe_agent/tools.py` | LLM tools, schemas generated from the catalog, every call logged |
| `cafe_agent/events.py` | Append-only event log (+ JSONL) |
| `cafe_agent/evaluators.py` | The 5 metrics, pure functions of the log |
| `cafe_agent/replay.py` | Re-score a saved call |
| `cafe_agent/recorder.py` | LiveKit session events -> log, scorecard, data channel |
| `cafe_agent/agent.py` | LiveKit worker (Deepgram -> Claude -> ElevenLabs) |
| `cafe_agent/voice_lock.py` | Voice lock: drops turns spoken by anyone but the customer (`VOICE_LOCK=1`) |
| `cafe_agent/db.py` | Neon persistence |
| `cafe_agent/web.py` | FastAPI: LiveKit tokens, saved calls for replay, serves the UI |
| `web/` | React dashboard: transcript, order ticket, live scorecard (live calls and replays) |
| `tests/` | Unit tests; `tests/audio/` recording scripts + noise mixer |

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill in keys
pytest
```

## Run the agent

```bash
python -m livekit.agents download-files
python -m cafe_agent.agent console   # talk to it in the terminal
python -m cafe_agent.agent dev       # join LiveKit rooms
```

## Open the dashboard

Two terminals. The agent:

```bash
python -m cafe_agent.agent dev
```

The web page (build the UI once, and again after UI changes):

```bash
cd web && npm install && npm run build && cd ..
python -m cafe_agent.web
```

Open http://localhost:8000 (in Codespaces: the forwarded port 8000 from the Ports tab). **Start a call**
creates a fresh LiveKit room, and the agent joins it. **Recorded calls** replays any saved call with its
audio, the transcript, ticket and scorecard moving in step.

The **Menu** button shows the café menu beside the panels (an overlay on phones); items already on the
ticket are tinted. The band under the header is a spectrogram of both voices, customer on top and agent
below, from 80 Hz to 8 kHz: live from the microphone and the agent's track during a call, and from the
saved stereo recording during a replay.

The bin icon on a recorded call deletes it after a confirm. Its log, audio and STT files move to
`logs/deleted/` (Undo puts them back; delete that folder to erase them for good). Set `ALLOW_DELETE=0`
to turn deleting off, as you should for the public demo.

**Record a demo video** (start page, or **Record** during a call) records the browser tab with your
microphone exactly as the room sounds (no echo cancellation, noise suppression or gain control) mixed with
the agent's voice. The agent still gets the cleaned-up microphone. **Stop and save** downloads an MP4 (WebM
where the browser can't make MP4). Use Chrome or Edge on a computer, and choose "this tab" when asked.
With **Include my camera** ticked (the default), your camera floats over the page as a round bubble while
recording, so the tab capture puts it in the video. Drag it anywhere; hover it to change its size or turn it off.

Working on the UI: keep `python -m cafe_agent.web` running and use `cd web && npm run dev`
(http://localhost:5173, reloads on save). UI tests: `cd web && npm test`.

Each call writes `logs/<time>_<id>.jsonl`. Re-score one:

```bash
python -m cafe_agent.replay logs/<file>.jsonl --expected tests/fixtures/expected_carts.json --script S01
```
