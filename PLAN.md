# Café Voice Agent — Tech Stack Plan (v2)

**Changes from v1:** no Next.js (Vite + React SPA served by FastAPI), no Cloudflare (bot check + rate limiting moved in-house onto Neon), Postgres = **Neon**, TTS = **ElevenLabs**. Offline test pipeline added (§6).

> Assumption: "ElevenLabs" means ElevenLabs **TTS** inside our own LiveKit pipeline, not the hosted ElevenLabs Agents platform. The hosted platform would replace LiveKit + our event log and weaken control over the scorecard, so it is not recommended for this demo.

## 1. Stack

| Layer | Choice | Notes |
|---|---|---|
| Realtime transport | **LiveKit Cloud** + **LiveKit Agents (Python)** | WebRTC, VAD, barge-in, turn detection, data channel |
| Noise suppression | Krisp BVC (LiveKit Cloud plugin, agent side) + browser `echoCancellation` | Agent-side, so it also applies to our file-fed test runs |
| STT | **Deepgram Nova-3** streaming with menu **keyterms** | Alternative: ElevenLabs Scribe realtime (one vendor) — A/B it with the offline suite in §6 |
| Turn-taking | Silero VAD + LiveKit turn-detector model | |
| LLM | Claude Haiku 5.5 at `effort=low` (configurable) | Business rules live in code. Current Claude models reject `temperature`, so effort is the speed knob |
| TTS | **ElevenLabs Flash** (streaming, via LiveKit ElevenLabs plugin) | Low first-byte latency; cancellable on barge-in |
| Backend API | **FastAPI** | `/api/token`, `/api/quota`, `/api/calls/:id` (replay); also serves the built SPA |
| Frontend | **Vite + React + TypeScript**, Tailwind, `@livekit/components-react`, Framer Motion | Static build, no SSR needed |
| UI event stream | LiveKit data channel, topic `events` | |
| Database | **Neon Postgres** | Event logs, call records, quota + rate-limit counters |
| Bot protection | hCaptcha (invisible) *or* skip it and rely on rate limits + quota | No Cloudflare |
| Hosting | Fly.io (or Railway): one app for FastAPI+SPA, one for the agent worker — or LiveKit Cloud agent hosting for the worker | |

## 2. Core architecture

```
browser mic ─WebRTC─► LiveKit ─► Agent worker
                                   Krisp → Deepgram → LLM ─tool─► CartStateMachine
                                                     │                  │
                                                     ▼                  ▼
                                            ElevenLabs TTS      EventLog (append-only)
                                                                  │        │
                                               Evaluators (pure fns)   Neon (on call end)
                                                                  │
                                              data channel ──► React dashboard
```

- **Cart is server state; the LLM never owns it.** Tools return the full cart after every mutation.
- **Menu catalog** (`menu.json`) = single source of truth for IDs, enums, prices, aliases. Prices always computed.
- **Tools** = Pydantic models → JSON Schema given to the LLM *and* used by the evaluator: `add_item`, `modify_item`, `remove_item`, `get_cart`, `review_order`, `confirm_order`. `confirm_order` only works right after `review_order` with no changes since, so confirmation discipline is enforced in code.
- **Event types:** `stt.partial`, `stt.final`, `vad.start/stop`, `agent.speech.start/stop`, `interruption`, `tool.call/result/error`, `cart.snapshot`, `metric.update`, `call.end`.

## 3. Demo menu (used by the test scripts)

| ID | Item | Sizes | Price S/M/L | Notes |
|---|---|---|---|---|
| `espresso` | Espresso | single / double | 3.00 / 3.75 | no milk |
| `americano` | Americano | S/M/L | 3.25 / 3.75 / 4.25 | hot or iced |
| `latte` | Latte | S/M/L | 4.25 / 4.75 / 5.25 | hot or iced |
| `cappuccino` | Cappuccino | S/M/L | 4.25 / 4.75 / 5.25 | |
| `flat_white` | Flat White | one size | 4.50 | |
| `cortado` | Cortado | one size | 4.00 | |
| `mocha` | Mocha | S/M/L | 4.75 / 5.25 / 5.75 | hot or iced |
| `cold_brew` | Cold Brew | M/L | 4.50 / 5.00 | iced only |
| `chai_latte` | Chai Latte | S/M/L | 4.50 / 5.00 / 5.50 | |
| `croissant` | Butter Croissant | — | 3.50 | |
| `almond_croissant` | Almond Croissant | — | 4.25 | |
| `blueberry_muffin` | Blueberry Muffin | — | 3.75 | |
| `banana_bread` | Banana Bread | — | 3.95 | |

- **Milk** (milk drinks): whole (default), skim, oat +0.60, almond +0.60, soy +0.60
- **Modifiers:** extra shot +1.00, vanilla +0.75, caramel +0.75, decaf (free), iced (where allowed)
- **Not on menu (bait):** matcha, pumpkin spice, hazelnut syrup, bagel, extra-large size

Prices are placeholders; the point is that every number is deterministic.

## 4. Deterministic metrics

| Metric | Rule |
|---|---|
| Tool correctness | Every `tool.call` validates against schema; IDs/enums exist in catalog |
| Slot accuracy | Offline: final cart == expected cart. Live: change-words in user turn with no mutating tool call that turn → amber (labeled heuristic) |
| Task completion | All lines have item/size/qty/required options; `confirm_order` fired before `call.end` |
| Faithfulness | Item mentions in agent speech ∈ catalog (exact + alias); spoken `$` amounts == computed total |
| Interruption recovery | Barge-in latency = `vad.start` (during agent speech) → `agent.speech.stop`; empty-transcript retries; no cart loss without a `remove_item` |

## 5. Public demo guardrails (no Cloudflare)

- `/api/token` checks in Neon, in one transaction: daily global quota (`UPDATE quota SET used = used + 1 WHERE day = today AND used < cap RETURNING used`), per-IP-hash limit (e.g. 3 calls / hour), concurrent-call cap.
- Token TTL ≈ 100 s; agent hard-ends the session at 90 s.
- Global kill switch via env var; optional invisible hCaptcha before token mint.
- Store IP **hashes** only.

## 6. Offline testing pipeline

1. **Record** clean user turns in your room, one WAV per turn, following `tests/audio/SCRIPTS.md`.
2. **Mix** café noise at several SNRs with `tests/audio/mix.py` → `tests/audio/mixed/<snr>/...`.
3. **Harness** (to build): a Python LiveKit client joins the room as the "customer", publishes each clip as an audio track, and times the next clip from the agent's data-channel events:
   - `after_agent_done` — wait for `agent.speech.stop` + small gap (normal turn)
   - `barge_in_ms: N` — start the clip N ms after `agent.speech.start` (interruption tests)
   - `immediately` — no wait (rapid follow-ups)
4. **Score**: run the same evaluators over the saved event log; assert against the expected cart and per-script pass criteria. Output a matrix: script × SNR → metric results + latencies.
5. Run in CI nightly (costs API credits — keep the matrix small: e.g. 16 scripts × 3 SNRs).

## 7. Build order

1. `menu.json`, cart state machine, tools, unit tests
2. LiveKit agent end-to-end (Deepgram → LLM → ElevenLabs) + event log
3. Evaluators + replay script
4. **Record test audio + mix (can start now, in parallel)**
5. File-fed harness + score matrix
6. React dashboard (3 panels) on the data channel
7. Noise toggle, Neon-backed guardrails, replay/share page
8. Tune turn detection & interruption thresholds using the matrix
