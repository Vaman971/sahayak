# 0006: Understand the caller first, then write the plan once

- Status: accepted (replaces the draft-then-check flow of 0005)
- Date: 2026-12-27

## Context
In two live calls the card was drafted 18 times and checked on the web 0 times. Three updates
hung for 7 to 10 seconds in strict JSON mode, and one day looked empty to the caller. North Goa
beaches stayed in a South Goa plan, because each rewrite started from the old card.

## Decision
- A small call notes the trip and any requested change. Code decides if a new plan is needed.
- The plan is written once, after the web search. A new place starts from an empty card.
- Code checks every plan for missing days, thin days and repeats, and asks for one fix.
- Output is streamed and cut after 60 blank characters, then retried without strict mode.

## Alternatives considered
- A better prompt for the single call: it still mixes listening, deciding and writing.
- Only plain JSON: avoids the hang, but loses the format guarantee on normal answers.

## Consequences
- Easier: "thank you" no longer rewrites the card, and `make eval-trips` tests plans directly.
- Harder: the caller sees no places until the search and the writing are done.