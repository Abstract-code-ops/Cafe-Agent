# Live test: café noise from a speaker, different voice levels

Goal: the same short order, spoken 9 times (3 noise levels × 3 voice levels), each run scored and compared.

## 1. One-time setup (on your computer)

You need Python 3.11+ and accounts/keys for LiveKit Cloud, Deepgram, ElevenLabs and Anthropic.

```bash
cd cafe-agent
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env               # fill in the keys
python -m livekit.agents download-files
pytest                             # should say 91 passed
```

In `.env`, set `CALL_MAX_SECONDS=180` while testing so the cap doesn't cut you off.

## 2. Pick how to talk to it

**A. Browser (recommended — same audio path as the real demo, Krisp noise cancellation on)**
1. Start the worker: `python -m cafe_agent.agent dev`
2. Open the LiveKit Agents Playground (agents-playground.livekit.io) or the sandbox in your LiveKit Cloud dashboard, choose your project, connect, and allow the microphone. The agent joins automatically.

**B. Terminal (fastest to start)**
`python -m cafe_agent.agent console` — uses your mic and speakers directly. Note: this uses WebRTC's built-in noise suppression and automatic gain, not Krisp, so noise results won't match the demo. Good for a first smoke test only.

## 3. Physical setup

- **Agent's voice → headphones.** Otherwise the agent hears itself plus the café track through your speakers and the results mean nothing.
- **Café noise → a separate speaker** (phone or Bluetooth speaker) about 1 m from the laptop, off to the side — not between you and the mic. Use a long café ambience track (chatter, cups, grinder), e.g. a CC0 one from Freesound or a "coffee shop ambience" video.
- **You:** sit where you'd sit for the demo, same mic distance every run (~30–50 cm).
- **Calibrate with a free phone sound-meter app (dBA)**, phone held where the laptop mic is. Approximate targets:

| Level | Café noise at the mic | Your voice at the mic |
|---|---|---|
| off / low | room only (~35–40 dBA) | low voice: ~50–55 dBA (just above a whisper) |
| medium | ~60 dBA (busy café) | normal: ~60–65 dBA |
| loud | ~70 dBA (next to the espresso machine) | loud: ~70–75 dBA (raised, not shouting) |

Write down the actual readings in the label if they differ.

## 4. The script (say the same thing every run)

| Step | You say | When |
|---|---|---|
| 1 | "Hi, can I get two large iced americanos, a small cappuccino with skim, and an almond croissant?" | after the greeting |
| 2 | "Actually, make the cappuccino medium." | after the agent replies |
| 3 | "That's it." | after the agent replies |
| 4 | "Sorry — add a banana bread." | **interrupt** while it's reading the order back (~1–2 s in) |
| 5 | "Yes, that's right." | after it reads the order back again |

Expected final cart: 2 large iced americanos, 1 medium skim cappuccino, 1 almond croissant, 1 banana bread = **$21.45**.

If the agent mishears, answer it naturally (that's part of the test) but don't change the order.

## 5. Running the 9 runs

Each run is saved automatically to `logs/` when its session ends. Label it right after hanging up, no restart needed:

```bash
python -m cafe_agent.runs tag "noise=med voice=low"   # labels the newest run
python -m cafe_agent.runs                             # list all runs so far
```

Alternatively, start the worker with a label so every run it handles gets it:

```bash
RUN_LABEL="noise=off voice=low" python -m cafe_agent.agent dev
```

PowerShell: `$env:RUN_LABEL="noise=off voice=low"; python -m cafe_agent.agent dev`

Order of runs (noise / voice): off/low, off/normal, off/loud, medium/low, medium/normal, medium/loud, loud/low, loud/normal, loud/loud. Hang up (disconnect) after step 5, then Ctrl+C the worker before the next run.

While it runs, the terminal prints a live trace:

```
   4.2s  YOU    'hi can i get two large iced americanos ...'
   5.1s  TOOL   add_item {"item_id": "americano", ...}
   5.1s  CART   2 large iced americanos | $8.50 | ordering
  14.8s  BARGE  agent cut off
  14.8s  SCORE  Interruption & noise recovery: PASS - Worst barge-in 240 ms
```

Watch for: `(empty transcript)` lines (noise swallowed your words), wrong items in `CART`, `ERROR` lines, and slow `BARGE`.

## 6. Compare the runs

```bash
python -m cafe_agent.summarize logs/ --csv live_results.csv
python -m cafe_agent.replay logs/<one file>.jsonl --expected tests/fixtures/expected_carts.json --script LIVE
```

`summarize` prints one row per run: user turns, empty transcripts, tool errors, the five metrics (P/w/F), barge-in latency, false interruptions, and median end-of-turn / LLM / TTS latency. `replay --script LIVE` checks the final cart against the expected $21.45 order.

Send back the `logs/` folder (or `live_results.csv`) and we can tune from there: Deepgram keyterms, interruption thresholds, end-of-turn delay, or the prompt.

## 7. Listen to a run and re-test speech-to-text on it

Every call also saves its audio as `logs/<run>.ogg`, next to `<run>.jsonl` (`runs tag` renames both).
It's stereo: **left = you** (after noise cancellation, i.e. exactly what speech-to-text heard),
**right = the agent**. Any player opens it (VLC, a browser, QuickTime may need VLC instead).
With recording on, the call also appears with audio in LiveKit Cloud under Agents → Sessions.

```bash
python -m cafe_agent.stt_replay --script LIVE
```

That takes the newest run, prints what the live call heard and what a fresh Deepgram pass hears
on the same audio, each line with its position in the audio (`1:23.4`) so you can jump there and
listen. `--script LIVE` (or `S01`…`S16`) adds the word error rate and the key words that were missed.
For a free-form order, give what you actually said: `--text "a large americano and a blueberry muffin"`.

Try a setting on the same audio without saying it again:

```bash
python -m cafe_agent.stt_replay --script LIVE --endpointing-ms 25
python -m cafe_agent.stt_replay --script LIVE --no-keyterms
```

Try other speech-to-text models on the same audio. These go through LiveKit Inference with your
LiveKit keys, so there's no new account to make:

```bash
python -m cafe_agent.stt_replay --script LIVE --model deepgram/flux-general-en
python -m cafe_agent.stt_replay --script LIVE --model assemblyai/universal-3-5-pro
python -m cafe_agent.stt_replay --script LIVE --model speechmatics/enhanced
```

The saved audio is already noise-filtered, so the filter itself can only be compared live: run the
same order with `NOISE_FILTER=bvc`, then `nc`, then `off` and label each run.

If a setting wins, set it in `.env` (`STT_ENDPOINTING_MS=...`) and restart the worker.
In console mode, audio is only saved with `console --record`. Set `RECORD_AUDIO=0` to stop saving.

## 8. Compare speech-to-text settings across all recorded runs

```bash
python -m cafe_agent.stt_compare --ref 12a256=S01 --ref c58125=S01 --ref 85cc86=S02 --ref 72878a=S03 --ref addcfe=S05
```

Every run with audio and a reference is transcribed again with each setting (current, 25ms,
no-keyterms, flux, assemblyai by default; `--settings all` adds speechmatics). It prints WER per run
and pooled, plus missed key words. `--csv stt.csv` saves the numbers.

Audio is fed at real speed by default, like a live call, so a run takes about as long as its longest
recording times the number of waves (8 transcriptions at once, `--parallel`). `--speed 2` halves
that; `--speed 0` sends everything at once, which Deepgram Flux can't handle (it returns nothing).

The most accurate reference is what you actually said: listen to `logs/<run>.ogg` and type it into
`logs/<run>.txt`. Free-form runs need this; scripted runs where you went off-script benefit from it.

Trust check: the `live` and `current` columns use the same settings. If they're within a few points,
the replay matches the real call. Treat differences of under ~3 points pooled as a tie.
