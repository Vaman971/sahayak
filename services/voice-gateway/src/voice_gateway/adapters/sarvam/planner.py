from collections.abc import Sequence
from contextlib import aclosing
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError, create_model
from sahayak_core.logging import get_logger

from voice_gateway.adapters.sarvam.chat import stream_chat
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import DayPlan, Itinerary, Trip, TripAsk
from voice_gateway.ports.search import SearchResult
from voice_gateway.prompts.render import render

log = get_logger()

MAX_TRIES = 3  # plans written for one update
BLANK_RUN = 60  # this many blank characters in a row means the model is stuck
# Strict mode sometimes loops. Each retry is a little more random, to get off the same path.
TEMPERATURES = (0.2, 0.6, 0.8)
_SPEAKER = {"user": "Caller", "assistant": "Sahayak"}


class StuckError(RuntimeError):
    """The model kept writing blank space instead of JSON."""


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Pydantic puts nested models under $defs; inline them so the schema is self-contained."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        return [walk(v) for v in node] if isinstance(node, list) else node

    result: dict[str, Any] = walk(schema)
    return result


def itinerary_form(num_days: int) -> type[BaseModel]:
    """An itinerary with one required key per day, so strict mode cannot skip or add a day."""
    config = ConfigDict(extra="forbid")
    slots: dict[str, Any] = {f"day_{n}": (DayPlan, ...) for n in range(1, num_days + 1)}
    days = create_model("Days", __config__=config, **slots)
    fields: dict[str, Any] = {"days": (days, ...), "packing": (list[str], ...)}
    return create_model("Itinerary", __config__=config, **fields)


def read_form(form: BaseModel) -> Itinerary:
    data = form.model_dump()
    days = [{**d, "day": n} for n, d in enumerate(data["days"].values(), start=1)]
    return Itinerary.model_validate({"days": days, "packing": data["packing"]}).trimmed()


def _gap(plan: Itinerary, trip: Trip) -> int:
    """How far the days are from what the caller wants to spend, added up."""
    return sum(abs(d.total - t) for d, t in zip(plan.days, trip.day_targets, strict=False))


def aims(trip: Trip) -> list[int]:
    """The amounts to ask the model for: a little under the budget, as small extras add up."""
    targets, budget = trip.day_targets, trip.budget_per_person
    percent = 95 if any(trip.day_budgets) else 90  # stay closer to amounts named for single days
    if budget and sum(targets) * 100 > budget * percent:
        return [t * percent // 100 for t in targets]
    return targets


def _same(new: Sequence[DayPlan], old: Sequence[DayPlan]) -> bool:
    def key(days: Sequence[DayPlan]) -> list[tuple[int, set[str]]]:
        return [(d.total, {a.name.casefold() for a in d.activities}) for d in days]

    return key(new) == key(old)


class SarvamPlanner:
    """Turns the conversation into the trip card. Runs beside the call, never inside a reply."""

    def __init__(
        self, http: httpx.AsyncClient, api_key: str, base_url: str = "https://api.sarvam.ai"
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._url = f"{base_url}/v2/chat/completions"

    async def understand(self, messages: Sequence[ChatMessage], trip: Trip) -> TripAsk:
        talk = "\n".join(f"{_SPEAKER[m.role]}: {m.content}" for m in messages if m.role in _SPEAKER)
        latest = next((m.content for m in reversed(messages) if m.role == "user"), "")
        chat = [
            {"role": "system", "content": render("understand.j2", trip=trip.model_dump_json())},
            {"role": "user", "content": f"{talk}\n\nThe caller's latest message: {latest}"},
        ]

        return await self._ask(TripAsk, chat, max_tokens=500)

    async def write(
        self,
        trip: Trip,
        current: Sequence[DayPlan],
        changes: Sequence[str],
        facts: Sequence[SearchResult],
    ) -> Itinerary:
        def chat(shown: Sequence[DayPlan]) -> list[dict[str, str]]:
            system = render(
                "itinerary.j2",
                trip=trip.model_dump_json(),
                destination=trip.destination,
                num_days=trip.num_days,
                budget=trip.budget_per_person,
                targets=aims(trip),
                current="\n".join(
                    d.model_dump_json(exclude={"activities": {"__all__": {"source"}}})
                    for d in shown
                ),
                changes=changes,
                facts=facts,
            )
            return [
                {"role": "system", "content": system},
                {"role": "user", "content": "Write the itinerary."},
            ]

        def judge(plan: Itinerary) -> tuple[list[str], bool]:
            """What is wrong, and whether the model must start again without seeing a plan."""
            copied = bool(changes) and _same(plan.days, current)
            off = len(trip.worth_keeping(plan.days)) < len(plan.days)
            same = ["This is the old plan again. The caller asked for a different one."]
            return [*(same if copied else []), *plan.problems(trip)], copied or off

        form = itinerary_form(trip.num_days)
        max_tokens = min(4000, 500 + 500 * trip.num_days)  # a runaway answer ends sooner
        messages = chat(trip.worth_keeping(current))
        tries: list[tuple[int, int, Itinerary]] = []  # problems, distance from the goal, plan
        while True:
            try:
                answer = await self._ask(form, messages, max_tokens)
            except (StuckError, ValidationError):
                if not tries:
                    raise
                break  # a plan with a small flaw beats no plan
            plan = read_form(answer)
            if budget := trip.budget_per_person:
                plan = plan.within(budget)
            problems, start_again = judge(plan)
            tries.append((len(problems), _gap(plan, trip), plan))
            if not problems or len(tries) >= (MAX_TRIES if start_again else 2):
                break
            log.warning("planner.fixing", attempt=len(tries), problems=problems)
            if start_again:  # shown a plan, the model only copies it
                messages = chat([])
                messages[-1]["content"] += " Your last try was wrong:\n" + "\n".join(problems)
            else:
                fix = "Fix this and return it all:\n" + "\n".join(problems)
                messages = [
                    *messages,
                    {"role": "assistant", "content": answer.model_dump_json()},
                    {"role": "user", "content": fix},
                ]
        return min(tries, key=lambda t: t[:2])[2]

    async def _ask[T: BaseModel](
        self, kind: type[T], chat: Sequence[dict[str, str]], max_tokens: int
    ) -> T:
        """Strict JSON mode. If the model gets stuck or is cut off, ask again."""
        schema = inline_refs(kind.model_json_schema())
        body: dict[str, Any] = {
            "model": "sarvam-105b",
            "reasoning_effort": None,  # on by default; off keeps the card quick
            "max_tokens": max_tokens,
            "messages": list(chat),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": kind.__name__, "strict": True, "schema": schema},
            },
        }
        for attempt, temperature in enumerate(TEMPERATURES, start=1):
            try:
                text = await self._text({**body, "temperature": temperature})
                return kind.model_validate_json(text)
            except (StuckError, ValidationError) as e:
                log.warning(
                    "planner.bad_answer", kind=kind.__name__, attempt=attempt, error=str(e)[:200]
                )
                if attempt == len(TEMPERATURES):
                    raise
        raise AssertionError("unreachable")

    async def _text(self, body: dict[str, Any]) -> str:
        text = ""
        async with aclosing(stream_chat(self._http, self._url, self._api_key, body)) as parts:
            async for part in parts:
                text += part
                if len(text) > BLANK_RUN and text[-BLANK_RUN:].isspace():
                    raise StuckError(f"blank output after {len(text.rstrip())} characters")
        return text
