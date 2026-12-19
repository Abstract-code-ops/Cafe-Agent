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
| `cafe_agent/db.py` | Neon persistence |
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
python -m cafe_agent.agent download-files
python -m cafe_agent.agent console   # talk to it in the terminal
python -m cafe_agent.agent dev       # join LiveKit rooms
```

Each call writes `logs/<time>_<id>.jsonl`. Re-score one:

```bash
python -m cafe_agent.replay logs/<file>.jsonl --expected tests/fixtures/expected_carts.json --script S01
```
