import json
from collections.abc import AsyncIterator, Sequence

import httpx

from voice_gateway.ports.llm import ChatMessage


def merge_turns(messages: Sequence[ChatMessage]) -> list[dict[str, str]]:
    """Barge-in can leave two user messages in a row; join neighbours with the same role."""
    out: list[dict[str, str]] = []
    for m in messages:
        if out and out[-1]["role"] == m.role:
            out[-1]["content"] += "\n" + m.content
        else:
            out.append({"role": m.role, "content": m.content})
    return out


class SarvamLLM:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        *,
        model: str = "sarvam-105b-conversations",
        max_tokens: int = 300,
        base_url: str = "https://api.sarvam.ai",
    ) -> None:
        self._http = http
        self._headers = {"api-subscription-key": api_key}
        self._model = model
        self._max_tokens = max_tokens
        self._url = f"{base_url}/v2/chat/completions"

    async def stream_reply(self, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        body = {
            "model": self._model,
            "messages": merge_turns(messages),
            "max_tokens": self._max_tokens,
            "stream": True,
        }
        async with self._http.stream("POST", self._url, json=body, headers=self._headers) as r:
            if r.status_code != 200:
                detail = (await r.aread()).decode(errors="replace")[:300]
                raise RuntimeError(f"sarvam llm {r.status_code}: {detail}")

            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                choices = json.loads(data).get("choices")
                if choices and (text := choices[0].get("delta", {}).get("content")):
                    yield text
