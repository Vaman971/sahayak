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
- The planner first notes what the caller wants, then writes the plan once (ADR 0007).
- The gateway now serves the web page itself.

### Fixed
- The card was rewritten for every spoken clause, and on "thank you".
- The planner could hang on blank output; it is now cut off and retried.
- Places from an old destination leaked into the new plan.

### Known issues
- Narrowing a plan to a smaller area can take about 9 seconds and overfill the days.

## [0.3.0] - 2026-12-28

### Added
- The agent replies in the caller's language: Hindi, English, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil or Telugu, also mixed with English (ADR 0008).
- Rough spend per person for each day and the whole trip, compared with the budget. It covers activities, food and local travel, not the hotel or the journey there.
- Budgets for single days, such as "4000 on day 1, 5000 on day 2".
- Prices from a web page and our own estimates (marked `~`) look different on the card.

### Changed
- The voice is calmer, more professional and slightly faster.
- The chat is always in English letters, for example `badhiya`. The words are not translated.
- The page keeps its sketchbook look, with day tabs, a spend bar and a layout for phones. Long trips scroll inside the card.
- The client is split into small files under `client/js` and `client/css`.

### Fixed
- Asking for costs did not update the card.
- The agent promised a new plan when none was being written.
- Days could hold too many activities; the limit is now 4.
- Browsers could keep running an old copy of the page after an update.

### Known issues
- Punjabi has a male voice; every other language has a female one.
- A trip card saved in the browser by 0.2.0 is not shown.
- Estimated prices are rough. Check them before booking.

## [0.3.1] - 2026-12-28

### Fixed
- The agent promised an updated plan when the caller only said thank you.
- The agent now says goodbye and ends the call when the caller is done.

## [0.3.2] - 2026-12-28

### Changed
- An amount for the whole plan, such as "around 10,000 per person", is now its spending target. Code works out the target, not the model.
- A new budget for a plan on the screen now changes the plan too.
- The planner tries up to 3 times when a plan is too cheap, too expensive or the same as before.

### Fixed
- Asking to spend more could leave the plan at about the same cost.
- Asking to spend less could return the same expensive plan.
- Saying that a change is not on the screen did nothing. The last request is now made again.
- "Okay, thank you" did not end the call.
- The agent could address any caller as a woman in Hindi.
- The page could show "The connection was lost" after a normal call.

### Known issues
- A trip card saved in the browser by 0.3.1 or earlier is not shown.

## [0.3.3] - 2026-12-28

### Added
- MIT licence.

### Changed
- The live demo allows 20 calls an hour per visitor instead of 6.
- The README shows the real page and explains the Tavily key.

### Fixed
- Offering more than the budget, such as "20,000 bhi chalega", could leave the old budget in place.

## [0.3.4] - 2026-12-29

### Fixed
- Asking to spend more could be ignored when the model labelled the request wrongly.
- A request to change the plan could be treated as small talk.
- Amounts for single days could end slightly over the budget.

### Known issues
- "Spend more" can still miss the wanted amount now and then. Asking again fixes it.