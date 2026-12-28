import asyncio
import base64
import json
from collections.abc import AsyncIterator

import httpx
from voice_gateway.adapters.sarvam.asr import SaarasASR
from voice_gateway.adapters.sarvam.llm import SarvamLLM
from voice_gateway.adapters.sarvam.tts import BulbulTTS
from voice_gateway.ports.llm import ChatMessage
from websockets.asyncio.server import ServerConnection, serve


async def agen[T](items: list[T]) -> AsyncIterator[T]:
    for item in items:
        yield item


async def test_saaras_streams_audio_and_returns_final() -> None:
    got: list[str | bytes] = []

    async def server(ws: ServerConnection) -> None:
        async for m in ws:
            got.append(m)
            if m == '{"event": "speech_end"}':
                await ws.send(
                    json.dumps(
                        {
                            "event": "transcript.final",
                            "text": "Goa जाना है",
                            "language": "hi-IN",
                            "language_confidence": 0.9,
                        }
                    )
                )

    async with serve(server, "127.0.0.1", 0) as s:
        port = s.sockets[0].getsockname()[1]
        asr = SaarasASR("k", keyterms=["Goa"], base_url=f"ws://127.0.0.1:{port}")
        heard = [t async for t in asr.stream(agen([b"\x01\x00" * 320] * 3))]
        await asyncio.sleep(0.05)
    assert [t.text for t in heard] == ["Goa जाना है"]
    assert (heard[0].language, heard[0].language_confidence) == ("hi-IN", 0.9)
    assert got[1:4] == [b"\x01\x00" * 320] * 3


async def test_llm_parses_sse_and_merges_interrupted_turns() -> None:
    seen: dict[str, object] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        chunk = json.dumps({"choices": [{"delta": {"content": "Goa chalo!"}}]})
        return httpx.Response(200, text=f"data: {chunk}\n\ndata: [DONE]\n\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        msgs = [ChatMessage("user", "a"), ChatMessage("user", "b")]
        out = [t async for t in SarvamLLM(http, "k").stream_reply(msgs)]
    assert out == ["Goa chalo!"]
    assert seen["messages"] == [{"role": "user", "content": "a\nb"}]


async def test_bulbul_returns_audio_until_final() -> None:
    configs: list[dict[str, object]] = []

    async def server(ws: ServerConnection) -> None:
        async for raw in ws:
            kind = json.loads(raw)["type"]
            if kind == "config":
                configs.append(json.loads(raw)["data"])
            elif kind == "text":
                audio = base64.b64encode(b"\x01\x02" * 100).decode()
                await ws.send(json.dumps({"type": "audio", "data": {"audio": audio}}))
            elif kind == "flush":
                await ws.send(json.dumps({"type": "event", "data": {"event_type": "final"}}))

    async with serve(server, "127.0.0.1", 0) as s:
        port = s.sockets[0].getsockname()[1]
        tts = BulbulTTS("k", base_url=f"ws://127.0.0.1:{port}")
        out = [a async for a in tts.synthesize(agen(["Sure, சரி", "do"]), "en-IN")]
        await asyncio.sleep(0.05)
    assert out == [b"\x01\x02" * 100] * 2
    assert len(configs) == 1
    assert configs[0]["language_code"] == "ta-IN"  # the script wins
    assert configs[0]["speaker"] == "nila_ta_customer"
    assert configs[0]["pace"] == 1.1
