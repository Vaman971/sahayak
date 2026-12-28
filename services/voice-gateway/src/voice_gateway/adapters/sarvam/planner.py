import json
from collections.abc import Sequence
from contextlib import aclosing
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from sahayak_core.logging import get_logger

from voice_gateway.adapters.sarvam.chat import stream_chat
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import DayPlan, Itinerary, Trip, TripAsk
from voice_gateway.ports.search import SearchResult
from voice_gateway.prompts.render import render

log = get_logger()

BLANK_RUN = 60  # this many blank characters in a row means the model is stuck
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
        system = render(
            "itinerary.j2",
            trip=trip.model_dump_json(),
            destination=trip.destination,
            num_days=trip.num_days,
            current="\n".join(
                d.model_dump_json(exclude={"activities": {"__all__": {"source"}}}) for d in current
            ),
            changes=changes,
            facts=facts,
        )

        chat = [
            {"role": "system", "content": system},
            {"role": "user", "content": "Write the itinerary."},
        ]
        plan = await self._ask(Itinerary, chat, max_tokens=3500)
        if problems := plan.problems(trip):
            log.warning("planner.fixing", problems=problems)
            chat += [
                {"role": "assistant", "content": plan.model_dump_json()},
                {"role": "user", "content": "Fix this and return it all:\n" + "\n".join(problems)},
            ]
            fixed = await self._ask(Itinerary, chat, max_tokens=3500)
            if len(fixed.problems(trip)) < len(problems):
                plan = fixed

        return plan

    async def _ask[T: BaseModel](
        self, kind: type[T], chat: Sequence[dict[str, str]], max_tokens: int
    ) -> T:
        """Strict JSON mode first. If the model gets stuck in it, ask once more without it."""
        schema = inline_refs(kind.model_json_schema())
        body: dict[str, Any] = {
            "model": "sarvam-105b",
            "reasoning_effort": None,  # on by default; off keeps the card quick
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }

        strict = {
            "type": "json_schema",
            "json_schema": {"name": kind.__name__, "strict": True, "schema": schema},
        }
        try:
            return kind.model_validate_json(
                await self._text({**body, "messages": list(chat), "response_format": strict})
            )
        except (StuckError, ValidationError) as e:
            log.warning("planner.retry_plain", kind=kind.__name__, error=str(e)[:200])

        rule = {"role": "user", "content": f"Answer with json only for:: {json.dumps(schema)}"}
        text = await self._text({**body, "messages": [*chat, rule]})
        return kind.model_validate_json(text[text.find("{") : text.rfind("}") + 1])

    async def _text(self, body: dict[str, Any]) -> str:
        text = ""
        async with aclosing(stream_chat(self._http, self._url, self._api_key, body)) as parts:
            async for part in parts:
                text += part
                if len(text) > BLANK_RUN and text[-BLANK_RUN:].isspace():
                    raise StuckError(f"blank output after {len(text.rstrip())} characters")
        return text
