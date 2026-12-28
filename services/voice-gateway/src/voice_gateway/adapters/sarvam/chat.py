import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx


async def stream_chat(
    http: httpx.AsyncClient, url: str, api_key: str, body: dict[str, Any]
) -> AsyncGenerator[str]:
    """Streams the text of one Sarvam chat completion."""
    headers = {"api-subscription-key": api_key}
    async with http.stream("POST", url, json={**body, "stream": True}, headers=headers) as r:
        if r.status_code != 200:
            detail = (await r.aread()).decode(errors="replace")[:300]
            raise RuntimeError(f"sarvam chat: {r.status_code}: {detail}")
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            choices = json.loads(data).get("choices")
            if choices and (text := choices[0].get("delta", {}).get("content")):
                yield text
