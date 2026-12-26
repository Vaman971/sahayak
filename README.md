# Sahayak — Festive Voice Travel Concierge

[![CI](https://github.com/Vaman971/sahayak/actions/workflows/ci.yml/badge.svg)](https://github.com/Vaman971/sahayak/actions/workflows/ci.yml)

> A low-latency, code-mixed (Hinglish / Hindi / Kannada / English) voice agent that helps you plan festive trips, build day-by-day itineraries, and track budgets in real time—just by talking.

![Sahayak UI Sketch](docs/assets/sarvam_travel_concierge.png)

## Why We Built This
Planning a trip with friends during the festive season usually turns into messy group chats, endless tabs, and broken budgets. Typing out preferences like *"Goa ka 3-day New Year plan banao, sab veg hain, aur budget 15k per person"* feels clunky when you just want to brainstorm out loud.

**Sahayak** turns trip planning into a natural, interruptible voice conversation in your everyday code-mixed language—while updating a **Live Itinerary Card** on screen as you speak.

---

## Key Features
- **Code-Mixed Indian Voice Pipeline:** Built for natural Hinglish, Hindi, Kannada, and English in the same sentence, powered by Sarvam AI's **Saaras** (streaming ASR) and **Bulbul** (natural Indian-accent TTS).
- **Sub-Second Barge-In & Paced Playout:** Interrupt the agent mid-sentence (*"Nahi yaar, South Goa chahiye"*). The server paces audio at most **200 ms ahead** of real time, so interrupting clears playback almost instantly and cancels stale turns.
- **Live Trip Card:** While you talk, a second Sarvam 105B call turns the conversation into a day-by-day plan, budget and packing list. It runs beside the voice reply, so it adds no delay to speech.
- **Forgiving Turn-Taking:** Pause mid-sentence and both halves are kept. A cough does not end the agent's answer; it carries on.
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
```

## Sarvam Products Used

| Product | Model | Role |
|---|---|---|
| Speech to text | Saaras v4 (realtime, code-mix mode) | Hears Hinglish, with travel keyterms |
| Chat | Sarvam 105B Conversations | Speaks: short, natural replies |
| Chat with structured output | Sarvam 105B | Writes the trip card as strict JSON |
| Text to speech | Bulbul v4 Flash | Hindi-English voice, streamed |

## Measured Results

**Voice activity detection**, on 5 hand-labelled clips (31 speech segments):

| VAD | Mean frame F1 | Segments found |
|---|---|---|
| Energy, -35 dBFS | 0.886 | 5 of 31 |
| **Silero** | **0.952** | **29 of 31** |

**Reply latency**, on 11 live turns from one laptop: median **517 ms** from end-of-speech detection to first audio, slowest 588 ms. Add the 500 ms of silence we wait for before deciding you have finished, so a reply starts about 1 second after you stop talking.

## Run It Locally

Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and a Sarvam API key.

```bash
make install
cp .env.example .env   # add your key and set SAHAYAK_PIPELINE=sarvam
make run               # gateway on :8000
make client            # in a second terminal, then open http://localhost:5173
```

Set `SAHAYAK_PIPELINE=fakes` to run the whole app without a key.

## Status

- [x] Live Hinglish voice call with barge-in
- [x] Live trip card with budget and packing list
- [ ] Web search for places and prices
- [ ] Public demo link
- [ ] Kannada voice

The audio pipeline began in October 2026 as a different project. The travel concierge, the Sarvam integration, Silero VAD, the trip card and this UI were built during the hackathon.