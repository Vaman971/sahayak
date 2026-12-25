# Sahayak — Festive Voice Travel Concierge

> A low-latency, code-mixed (Hinglish / Hindi / Kannada / English) voice agent that helps you plan festive trips, build day-by-day itineraries, and track budgets in real time—just by talking.

![Sahayak UI Sketch](docs/assets/sarvam_travel_concierge.png)

## Why We Built This
Planning a trip with friends during the festive season usually turns into messy group chats, endless tabs, and broken budgets. Typing out preferences like *"Goa ka 3-day New Year plan banao, sab veg hain, aur budget 15k per person"* feels clunky when you just want to brainstorm out loud.

**Sahayak** turns trip planning into a natural, interruptible voice conversation in your everyday code-mixed language—while updating a **Live Itinerary Card** on screen as you speak.

---

## Key Features
- **Code-Mixed Indian Voice Pipeline:** Built for natural Hinglish, Hindi, Kannada, and English in the same sentence, powered by Sarvam AI's **Saaras** (streaming ASR) and **Bulbul** (natural Indian-accent TTS).
- **Sub-Second Barge-In & Paced Playout:** Interrupt the agent mid-sentence (*"Nahi yaar, South Goa chahiye"*). The server paces audio at most **200 ms ahead** of real time, so interrupting clears playback almost instantly and cancels stale turns.
- **Live Itinerary Card:** As you talk, structured JSON notices travel over the same WebSocket to update your day-by-day plan, veg cafe picks, and per-person budget (`₹`) in real time.
- **Hexagonal (Ports-and-Adapters) Architecture:** Core session logic is decoupled behind strict Python protocols (`VADPort`, `ASRPorts`, `LLMPort`, `TTSPort`), allowing zero-cost offline testing with deterministic fakes (`ScriptedASR`, `FakeLLM`, `ToneTTS`) and instant provider swaps.
- **Reproducible VAD Evaluation Harness:** Includes a hand-labelled 5-clip test set (`data/vad/`) and automated evaluation metrics (frame-level Precision/Recall/F1, false starts/min, start/end delay) to benchmark energy-based VAD against Silero VAD.

---

## System Architecture

```text
Caller (Browser Mic: 16 kHz, 16-bit mono PCM, 20 ms / 640 B frames)
   │
   ▼  (WebSocket binary audio + JSON control events)
┌──────────────────── mailbox (single asyncio.Queue) ────────────────────┐
│  AudioIn │ TranscriptFinal │ ReplyAudioStarted │ ClearPlayback │ ...   │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   ▼
                     CONTROL LOOP (single actor task)
                    VAD → state machine → turn actions
         ┌─────────────────────────┼─────────────────────────┐
         ▼                         ▼                         ▼
  ASR task (turn N)         reply task (turn N)        ClearPlayback
  Sarvam Saaras STT         LLM → clauses → TTS              │
                            (Sarvam Bulbul)                  │
                                   │                         │
                                   ▼                         ▼
                       playout queue (bounded) ──▶ PLAYOUT PACER ──▶ WS