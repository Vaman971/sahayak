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
        keep = trip.worth_keeping(current)
        targets = trip.day_targets
        if trip.use_full_budget:  # aim a little under, or small extras push it over the budget
            targets = [t * 9 // 10 for t in targets]
        system = render(
            "itinerary.j2",
            trip=trip.model_dump_json(),
            destination=trip.destination,
            num_days=trip.num_days,
            budget=trip.budget_per_person,
            targets=targets,
            current="\n".join(
                d.model_dump_json(exclude={"activities": {"__all__": {"source"}}}) for d in keep
            ),
            changes=changes,
            facts=facts,
        )

        chat = [
            {"role": "system", "content": system},
            {"role": "user", "content": "Write the itinerary."},
        ]
        form = itinerary_form(trip.num_days)
        max_tokens = min(4000, 500 + 500 * trip.num_days)  # a runaway answer ends sooner
        answer = await self._ask(form, chat, max_tokens)
        plan = read_form(answer)
        if problems := plan.problems(trip):
            log.warning("planner.fixing", problems=problems)
            if len(trip.worth_keeping(plan.days)) == len(plan.days):
                chat += [
                    {"role": "assistant", "content": answer.model_dump_json()},
                    {
                        "role": "user",
                        "content": "Fix this and return it all:\n" + "\n".join(problems),
                    },
                ]
            else:  # shown its cheap plan, the model only copies it: start again without it
                chat[-1]["content"] += " Your last try was wrong:\n" + "\n".join(problems)
            try:
                fixed = read_form(await self._ask(form, chat, max_tokens))
            except (StuckError, ValidationError):
                return plan  # a plan with a small flaw beats no plan
            left = len(fixed.problems(trip))
            closer = trip.day_targets and _gap(fixed, trip) < _gap(plan, trip)
            if left < len(problems) or (left == len(problems) and closer):
                plan = fixed

        return plan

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
