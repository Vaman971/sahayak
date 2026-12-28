from collections.abc import Sequence
from typing import Any

import httpx

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import TripPlan
from voice_gateway.ports.search import SearchResult
from voice_gateway.prompts.render import render

_SPEAKER = {"user": "Caller", "assistant": "Sahayak"}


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
        self._headers = {"api-subscription-key": api_key}
        self._url = f"{base_url}/v2/chat/completions"
        self._schema = inline_refs(TripPlan.model_json_schema())

    async def update(
        self, messages: Sequence[ChatMessage], current: TripPlan, facts: Sequence[SearchResult]
    ) -> TripPlan:
        system = render("planner.j2", plan=current.model_dump_json(), facts=facts)
        talk = "\n".join(f"{_SPEAKER[m.role]}: {m.content}" for m in messages if m.role in _SPEAKER)
        latest = next((m.content for m in reversed(messages) if m.role == "user"), "")
        chat = [
            {"role": "system", "content": system},
            {"role": "user", "content": f"{talk}\n\nThe caller's latest message: {latest}"},
        ]
        plan = await self._ask(chat)
        if plan.destination and len(plan.days) != plan.num_days:
            chat += [
                {"role": "assistant", "content": plan.model_dump_json()},
                {
                    "role": "user",
                    "content": f"num_days is {plan.num_days} but days has {len(plan.days)} "
                    f"entries. Return the whole card again with {plan.num_days} days.",
                },
            ]
            plan = await self._ask(chat)  # one correction, then show what we have
        return plan

    async def _ask(self, chat: list[dict[str, str]]) -> TripPlan:
        body = {
            "model": "sarvam-105b",
            "reasoning_effort": None,  # on by default; off keeps the card quick
            "temperature": 0.2,
            "max_tokens": 4000,
            "messages": chat,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "trip_plan", "strict": True, "schema": self._schema},
            },
        }
        r = await self._http.post(self._url, json=body, headers=self._headers, timeout=45)
        if r.status_code != 200:
            raise RuntimeError(f"sarvam planner {r.status_code}: {r.text[:300]}")
        return TripPlan.model_validate_json(r.json()["choices"][0]["message"]["content"])
