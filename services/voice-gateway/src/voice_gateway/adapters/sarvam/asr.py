import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any
from urllib.parse import urlencode

from websockets.asyncio.client import ClientConnection

from voice_gateway.adapters.sarvam.ws import close_soon, open_ws, stop
from voice_gateway.ports.asr import Transcript


def _transcript(msg: dict[str, Any], *, is_final: bool) -> Transcript:
    return Transcript(
        msg["text"],
        is_final=is_final,
        language=msg.get("language"),
        language_confidence=msg.get("language_confidence"),
    )


class SaarasASR:
    """Saaras v4 realtime, Our VAD owns the turn, so endpointing is 'manual'."""

    def __init__(
        self,
        api_key: str,
        *,
        language: str = "auto",
        mode: str = "codemix",
        keyterms: Sequence[str] = (),
        base_url: str = "wss://api.sarvam.ai",
        final_timeout_s: float = 5.0,
    ) -> None:

        params = {
            "model": "saaras:v4",
            "language_code": language,
            "mode": mode,
            "stream_type": "fast",
            "endpointing": "manual",
            "encoding": "linear16",
            "sample_rate": "16000",
        }

        if keyterms:
            params["keyterms"] = json.dumps(list(keyterms), ensure_ascii=False)

        self._url = f"{base_url}/speech-to-text-realtime/ws?{urlencode(params)}"
        self._api_key = api_key
        self._final_timeout_s = final_timeout_s

    async def stream(self, audio: AsyncIterator[bytes]) -> AsyncIterator[Transcript]:
        ws = await open_ws(self._url, self._api_key)
        ended = asyncio.Event()
        sender = asyncio.create_task(self._send(ws, audio, ended))
        try:
            async for raw in ws:
                msg = json.loads(raw)
                event = msg.get("event")
                if event == "transcript.partial":
                    yield _transcript(msg, is_final=False)
                elif event == "transcript.final":
                    yield _transcript(msg, is_final=True)
                    if ended.is_set():
                        return
                elif event == "error" and msg.get("is_fatal", True):
                    raise RuntimeError(f"saaras {msg.get('code')}: {msg.get('message')}")
        finally:
            await stop(sender)
            close_soon(ws)

    async def _send(
        self, ws: ClientConnection, audio: AsyncIterator[bytes], ended: asyncio.Event
    ) -> None:
        await ws.send(json.dumps({"event": "speech_start"}))
        async for frame in audio:
            await ws.send(frame)  # binary frame = raw PCM, no base64 overhead
        ended.set()
        await ws.send(json.dumps({"event": "speech_end"}))
        # Watchdog: if no final arrives, closing the socket ends the receive loop.
        await asyncio.sleep(self._final_timeout_s)
        await ws.close()
