import asyncio
import base64
import json
from collections.abc import AsyncIterator

from websockets.asyncio.client import ClientConnection
from websockets.exceptions import ConnectionClosedOK

from voice_gateway.adapters.sarvam.ws import close_soon, open_ws, stop


class BulbulTTS:
    """Bulbul v4 Flash. One socket per reply: closing it is the only awy to cancel"""

    def __init__(
        self,
        api_key: str,
        *,
        speaker: str = "shubh_enhi_companion",
        language: str = "hi-IN",
        base_url: str = "wss://api.sarvam.ai",
        idle_timeout_s: float = 10.0,
    ) -> None:
        self._url = f"{base_url}/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true"
        self._api_key = api_key
        self._idle_timeout_s = idle_timeout_s
        self._config = {
            "type": "config",
            "data": {
                "language_code": language,
                "speaker": speaker,
                "output_audio_codec": "linear16",
                "speech_sample_rate": 16_000,
                "enable_preprocessing": True,
                "min_buffer_size": 30,
            },
        }

    async def synthesize(self, text: AsyncIterator[str]) -> AsyncIterator[bytes]:
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        # Start pulling text first, so the LLM runs while the TTS socket is still opening
        pump = asyncio.create_task(self._pump(text, queue))
        tasks = [pump]
        ws: ClientConnection | None = None
        try:
            ws = await open_ws(self._url, self._api_key)
            await ws.send(json.dumps(self._config))
            flushed = asyncio.Event()
            tasks.append(asyncio.create_task(self._send(ws, queue, flushed)))

            while True:
                try:
                    async with asyncio.timeout(self._idle_timeout_s):
                        msg = json.loads(await ws.recv())
                except ConnectionClosedOK:
                    break
                if msg["type"] == "audio":
                    yield base64.b64decode(msg["data"]["audio"])
                elif msg["type"] == "error":
                    raise RuntimeError(f"Bulbul: {msg['data'].get('message')}")
                elif msg["type"] == "event" and flushed.is_set():
                    break  # 'final'
            await pump  # re-raise an LLM failure instead of hiding it
        finally:
            await stop(*tasks)
            if ws is not None:
                close_soon(ws)

    @staticmethod
    async def _pump(text: AsyncIterator[str], queue: asyncio.Queue[str | None]) -> None:
        try:
            async for clause in text:
                queue.put_nowait(clause)
        finally:
            queue.put_nowait(None)

    @staticmethod
    async def _send(
        ws: ClientConnection, queue: asyncio.Queue[str | None], flushed: asyncio.Event
    ) -> None:
        sent = False
        while (clause := await queue.get()) is not None:
            await ws.send(json.dumps({"type": "text", "data": {"text": clause + " "}}))
            sent = True
        if not sent:  # nothing to say: the server would never say 'final'
            await ws.close()
            return
        await ws.send(json.dumps({"type": "flush"}))
        flushed.set()
