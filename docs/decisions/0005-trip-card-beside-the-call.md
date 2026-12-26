# 0004: A second model keeps the trip card, beside the call

- Status: accepted
- Date: 2026-12-26

## Context
The screen needs a structured plan; the voice needs its first word in about 0.5 s.
In a live test the agent also read a 4-day plan aloud for about 45 seconds.

## Decision
- sarvam-105b-conversations speaks. sarvam-105b, with reasoning off and a strict JSON
  schema, rewrites the whole card after each reply's text is complete.
- One planner run at a time. If the talk moves on, it reruns on the newest conversation.
- The current card goes into the voice prompt, so speech and screen agree.

## Alternatives considered
- Tool call inside the reply: one model call, but the caller waits while JSON is written.
- Parsing the spoken reply: no extra call, but it breaks on every change of wording.

## Consequences
- Easier: the card adds no voice latency, and a planner failure never breaks the call.
- Harder: two model calls per turn, and the card can trail the voice by a few seconds.
- Not solved: places are not checked against a source until web search is added.