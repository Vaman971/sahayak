# Changelog

## [0.1.0] - 2026-12-27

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

## [0.2.0] - 2026-12-28

### Added
- Trip cards built from live web results, with sources, tips and a packing list.
- `make eval-trips`: checks real plans against the live APIs without a voice call.
- Public deployment: Dockerfile, Render blueprint, and limits on calls and call length.

### Changed
- The planner first notes what the caller wants, then writes the plan once (ADR 0006).
- The gateway now serves the web page itself.

### Fixed
- The card was rewritten for every spoken clause, and on "thank you".
- The planner could hang on blank output; it is now cut off and retried.
- Places from an old destination leaked into the new plan.

### Known issues
- Narrowing a plan to a smaller area can take about 9 seconds and overfill the days.