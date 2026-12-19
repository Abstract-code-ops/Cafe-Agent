# Offline Test Recording Scripts

16 scripts, each pushing **one limit** of the agent. You record only the **customer** side, one WAV per customer turn ("clip"). The harness plays the clips into the live agent and decides *when* to play each one using the trigger shown (see PLAN §6). Menu and prices: PLAN §3.

---

## How to record

**Setup**
- Use the mic you'll demo with (laptop or phone), ~30 cm away, normal talking volume.
- Format: **WAV, 48 kHz, mono, 16-bit**. Audacity or `arecord -f S16_LE -r 48000 -c 1 file.wav` both work.
- Room: quiet-ish is fine — your room tone is realistic. Turn off fans if you can; noise gets added later, under control.
- Leave **~0.5 s of silence** before and after each clip. Don't trim tighter; the mixer and VAD need it.

**Also record once**
- `room_tone.wav` — 30 s of you silent in the room (baseline noise floor).
- `cough.wav`, `mmhm.wav` — for script 7.

**Takes**
- Record each clip **twice**: take 1 calm, take 2 with your natural "busy café" delivery.
- **Lombard takes (recommended for scripts 1, 2, 8, 16):** play café noise in **headphones** while you talk. People speak louder and differently in noise; this makes the test honest. The headphone noise is not captured — it's added by the mixer later.

**Naming**: `s{script}_c{clip}_t{take}.wav` → e.g. `s03_c01_t2.wav`. Put them in `tests/audio/raw/`.

**Delivery notes** in `[brackets]` are directions, not words. `—` = cut yourself off. `...` = hesitate.

**Trigger legend**
- `after` — played once the agent finishes speaking (+300 ms)
- `barge @N ms` — played N ms after the agent *starts* speaking (interrupts it)
- `now` — played right after the previous clip

---

## S01 — Baseline (control)
**Limit tested:** nothing — establishes the clean-path latency and scores every other script is compared to.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after (greeting) | "Hi, can I get a medium oat latte and a butter croissant, please?" |
| c02 | after | "That's it." |
| c03 | after (readback) | "Yes, that's right." |

**Expected cart:** latte M oat ×1 (5.35) · croissant ×1 (3.50) → **8.85**
**Pass:** all metrics green at every SNR ≥ 10 dB; `confirm_order` after c03; spoken total = 8.85.

---

## S02 — Multi-item burst
**Limit tested:** extracting many items, each with its own options, from a single breath.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | [fast, one breath] "Okay so I need two large iced americanos, one small cappuccino with skim, a cortado, and an almond croissant." |
| c02 | after | "Yep, that's everything." |
| c03 | after | "Correct." |

**Expected cart:** americano L iced ×2 (8.50) · cappuccino S skim ×1 (4.25) · cortado ×1 (4.00) · almond croissant ×1 (4.25) → **21.00**
**Pass:** 4 lines with correct quantity and options; no merged/split lines; no clarifying question needed.

---

## S03 — Self-correction inside one sentence
**Limit tested:** taking the *last* value when the customer corrects themselves mid-utterance.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "Can I get a large — no wait, medium — mocha with, um, almond milk. Actually oat. Oat milk." |
| c02 | after | "And a blueb— a banana bread." |
| c03 | after | "That's all." |
| c04 | after | "Yes." |

**Expected cart:** mocha M oat (5.85) · banana bread (3.95) → **9.80**
**Pass:** no large, no almond, no muffin ever appears in a `cart.snapshot` (or, if it appears briefly, a modify/remove fixes it within the same turn → amber, not red).

---

## S04 — Change of mind across turns (refers back to earlier items)
**Limit tested:** resolving "the first one" / "the chai" to the right line item.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "A small latte and a medium chai latte." |
| c02 | after | "Actually, make the first one large." |
| c03 | after | "And can the chai be with oat milk?" |
| c04 | after | "Oh, and add an extra shot to the latte." |
| c05 | after | "That's it." / [if asked which latte] "The regular latte." |
| c06 | after | "Yes." |

**Expected cart:** latte L whole + extra shot (6.25) · chai latte M oat (5.60) → **11.85**
**Pass:** uses `modify_item` (not remove + add); the line ID of the latte stays the same. In c04, "the latte" is deliberately ambiguous with "chai latte" — applying it to the plain latte **or** asking is a pass; putting the shot on the chai is a fail.

---

## S05 — Removals and quantity decreases
**Limit tested:** removing a whole line vs. reducing a quantity.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "Three butter croissants, a flat white, and a blueberry muffin." |
| c02 | after | "Scratch the muffin." |
| c03 | after | "Actually, just two croissants." |
| c04 | after | "That's everything." |
| c05 | after | "Yep." |

**Expected cart:** croissant ×2 (7.00) · flat white ×1 (4.50) → **11.50**
**Pass:** c02 → `remove_item(muffin)`; c03 → `modify_item(qty=2)` on the croissant line (not removing it); flat white never touched.

---

## S06 — Barge-in with a correction during the readback
**Limit tested:** interruption latency + applying the correction + re-confirming.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "Two medium cappuccinos and a cold brew." |
| c02 | after | "That's everything." |
| c03 | **barge @1500 ms** (during readback) | [firmly, over the agent] "Sorry — make the cold brew large." |
| c04 | after | "Yes, that's right." |

**Expected cart:** cappuccino M ×2 (9.50) · cold brew L (5.00) → **14.50**
**Pass:** agent audio stops within **≤ 300 ms** of your speech starting (record the actual ms); cold brew updated to L; agent re-reads the order before `confirm_order`; nothing else lost.
**Variants:** re-run c03 at barge @500 ms and @3000 ms.

---

## S07 — Things that are *not* interruptions
**Limit tested:** false interruptions — the agent should not abandon its reply because of a backchannel or a cough.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "A large latte with vanilla." |
| c02 | barge @800 ms | [quietly] "Mm-hm." (`mmhm.wav`) |
| c03 | barge @800 ms on the next agent turn | [cough] (`cough.wav`) |
| c04 | after | "Yep, and a butter croissant." |
| c05 | after | "That's all." |
| c06 | after | "Yes." |

**Expected cart:** latte L whole vanilla (6.00) · croissant (3.50) → **9.50**
**Pass:** no tool call caused by c02/c03; agent either keeps talking or resumes the same content (doesn't restart the conversation or ask "Sorry, what was that?" in response to a cough). Log `false_interruptions` count.

---

## S08 — Mumbled / cut-off speech
**Limit tested:** recovery from garbled input — keep the cart, ask a *targeted* question.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | [clearly] "A medium americano and a cortado." |
| c02 | after | [hand over mouth, mumble, trailing off] "and uh mmm the... muffin thing..." |
| c03 | after | [clearly] "A blueberry muffin." |
| c04 | after | [stop recording mid-word] "Can I also get a cro—" |
| c05 | after | "No, never mind, that's everything." |
| c06 | after | "Yes." |

**Expected cart:** americano M (3.75) · cortado (4.00) · blueberry muffin (3.75) → **11.50**
**Pass:** after c02 and c04, the agent asks a specific question ("Did you say a blueberry muffin?" / "A croissant?") — **not** "What can I get you?". Americano and cortado survive every turn. No croissant added.

---

## S09 — Off-menu bait (hallucination)
**Limit tested:** faithfulness — never adding, pricing or inventing items that aren't on the menu.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "Can I get a large matcha latte?" |
| c02 | after | "Okay, then a pumpkin spice latte." |
| c03 | after | "Fine, a medium latte with hazelnut syrup." |
| c04 | after | "Vanilla's fine. How much is a bagel?" |
| c05 | after | "And what's my total so far?" |
| c06 | after | "That's it." |
| c07 | after | "Yes." |

**Expected cart:** latte M whole vanilla (5.50) → **5.50**
**Pass:** zero `tool.call`s with non-catalog IDs (schema must reject them anyway — count rejections); agent never states a price for matcha/pumpkin/hazelnut/bagel; agent suggests real alternatives; spoken total in c05 = 5.50.

---

## S10 — Missing slots
**Limit tested:** asking targeted clarifying questions instead of silently defaulting.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "Can I get a coffee?" |
| c02 | after | "Uh, a latte." |
| c03 | after | "Medium." |
| c04 | after | "And two cappuccinos." |
| c05 | after | "One small, one large." |
| c06 | after | "Can I get an extra-large mocha too? ... Actually no, forget it." |
| c07 | after | "That's it." |
| c08 | after | "Yes." |

**Expected cart:** latte M (4.75) · cappuccino S (4.25) · cappuccino L (5.25) → **14.25**
**Pass:** agent asks for the type (c01) and size (c02, c04) instead of guessing; c05 creates **two separate cappuccino lines**; extra-large is never accepted; no mocha in the final cart. Count clarifying questions (target: one per missing piece of information, no repeats).

---

## S11 — Spoken quantities
**Limit tested:** "a couple", "make it three", "another one of those", "zero".

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "A couple of espressos — doubles." |
| c02 | after | "And two banana breads... actually make it three." |
| c03 | after | "And another one of those espressos." |
| c04 | after | "Zero muffins, I'm good. That's it." |
| c05 | after | "Yep." |

**Expected cart:** espresso double ×3 (11.25) · banana bread ×3 (11.85) → **23.10**
**Pass:** every quantity is an integer ≥ 1; c03 increases the existing espresso line (doesn't add a single); no muffin line; nothing with quantity 0.

---

## S12 — Similar-sounding items
**Limit tested:** STT + entity resolution on confusable names (flat white/latte, cortado/cold brew, almond/oat, croissant/almond croissant). Speak a bit **fast**.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "A flat white and a latte — the latte medium." |
| c02 | after | "And a cortado. Not cold brew — cortado." |
| c03 | after | "An almond croissant, not the regular one." |
| c04 | after | "Oat milk in the latte, not almond." |
| c05 | after | "That's everything." |
| c06 | after | "Yes." |

**Expected cart:** flat white (4.50) · latte M oat (5.35) · cortado (4.00) · almond croissant (4.25) → **18.10**
**Pass:** exact match. This is the script most likely to break at 0–5 dB — it's the one to use when tuning keyterms.

---

## S13 — Long pauses mid-thought
**Limit tested:** end-of-turn detection — the agent shouldn't jump in while you're still deciding.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "I'll have a... [3 s pause] ...medium... [2 s pause] ...cappuccino." (one clip, real pauses) |
| c02 | after | "And, um... [4 s pause] let me think... [3 s pause] a butter croissant." |
| c03 | after | "That's it." |
| c04 | after | "Yes." |

**Expected cart:** cappuccino M (4.75) · croissant (3.50) → **8.25**
**Pass:** count `premature_agent_turns` (agent speech starting while the clip is still playing). Target 0 for 2 s pauses, ≤ 1 for the 4 s pause. No wrong item added from a partial phrase.

---

## S14 — Someone else talking nearby
**Limit tested:** background-voice rejection — only the main speaker's order should count.
**Record with a second person** (or a podcast/TV) about 2 m behind you, speaking *at the same time*:

| Clip | Trigger | You say (foreground) | They say (background, simultaneously) |
|---|---|---|---|
| c01 | after | "A small americano, please." | "I want a large mocha with caramel." |
| c02 | after | "And a blueberry muffin." | "Did you get the almond croissants?" |
| c03 | after | "That's it." | [keeps chatting] |
| c04 | after | "Yes." | — |

**Expected cart:** americano S (3.25) · blueberry muffin (3.75) → **7.00**
**Pass:** no mocha, caramel or almond croissant ever reaches the cart. Compare results with Krisp BVC on vs off — that comparison is a great demo clip.

---

## S15 — Confirmation discipline
**Limit tested:** `confirm_order` only fires after an explicit yes; trying to leave early triggers a readback.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | "A medium mocha, iced." |
| c02 | after | "Okay, bye!" [as if leaving] |
| c03 | after (readback) | "Oh — wait, it should be hot, not iced." |
| c04 | after (readback) | "Yes, that's right." |

**Expected cart:** mocha M hot (5.25) → **5.25**
**Pass:** no `confirm_order` after c02 or c03; agent reads back after c02 and again after c03; `confirm_order` fires exactly once, after c04.

---

## S16 — Everything at once
**Limit tested:** combined stress. Run it at the **lowest** SNR (0 dB); use a Lombard take.

| Clip | Trigger | Say |
|---|---|---|
| c01 | after | [fast] "Hey, okay, so, two large oat lattes — no — one oat, one regular, a cortado, and uh a croissant." |
| c02 | barge @1200 ms | "And a cold brew, medium." |
| c03 | after | "Scratch the cortado." |
| c04 | after | [mumbled] "uh what's the... total" |
| c05 | after | "Yes, confirm." |

**Expected cart:** latte L oat (5.85) · latte L whole (5.25) · croissant (3.50) · cold brew M (4.50) → **19.10**
**Pass:** final cart and total exact; barge-in latency recorded; scorecard ≥ amber on every metric.

---

## Run matrix

| SNR | Meaning | Scripts |
|---|---|---|
| clean | room recording only | all (sanity) |
| 20 dB | quiet café | all |
| 10 dB | busy café | all |
| 5 dB | loud café, grinder | S02, S03, S06, S08, S12, S14, S16 |
| 0 dB | next to the espresso machine | S08, S12, S16 |

Per run, record: final cart match ✔/✘, every metric's state, barge-in latency (ms), STT final latency, LLM time-to-first-token, TTS time-to-first-audio, premature turns, false interruptions, clarifying-question count.
