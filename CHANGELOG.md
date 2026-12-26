# Changelog

## 0.1.0 - 2026-12-27

First working version: a live Hinglish voice call that plans a trip.

### Added
- Streaming voice pipeline: Silero VAD, Saaras v4, Sarvam 105B, Bulbul v4 Flash.
- Barge-in, with recovery from coughs and mid-sentence pauses.
- Live trip card: day-by-day plan, budget and packing list.
- Offline mode with fakes, and a VAD quality gate in CI.

### Known issues
- A daily budget is shown as the budget for the whole trip.
- The card can ignore a changed number of days or area.
- The packing list is sometimes missing.
- A new call leaves the previous card on screen, but the agent starts fresh.