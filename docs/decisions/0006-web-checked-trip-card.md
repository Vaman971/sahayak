# 0006: Draft the card first, then check it on the web

- Status: accepted
- Date: 2026-12-27

## Context
The planner wrote places from memory. In live tests it put Divar island in a South Goa
trip, and Dudhsagar Falls and Palolem Beach in the same day. It had no tips or costs.

## Decision
- Show a draft at once, then run 3 Tavily searches and rewrite the card with the results.
- The model returns a source number; our code maps it to the URL.
- Search again only when the destination or number of days changes.
- The browser stores the card and sends it when the next call starts.

## Alternatives considered
- Search before replying: better first answer, but the caller waits in silence.
- Sarvam managed agents with built-in search: would replace our own voice pipeline.

## Consequences
- Easier: tips and costs can be traced to a page the caller can open.
- Harder: the card changes twice, and the destination and preferences go to Tavily.
- Not solved: a source can be out of date, so costs are shown as estimates.