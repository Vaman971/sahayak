import asyncio
import json
from collections.abc import Callable, Sequence

import httpx
import numpy as np
from voice_gateway.adapters.fakes.asr import ScriptedASR
from voice_gateway.adapters.fakes.llm import FakeLLM
from voice_gateway.adapters.fakes.planner import GOA, FakePlanner
from voice_gateway.adapters.fakes.tts import ToneTTS
from voice_gateway.adapters.sarvam.planner import SarvamPlanner
from voice_gateway.adapters.vad.energy import energy_vad
from voice_gateway.audio.pcm import float32_to_pcm16
from voice_gateway.ports.client import Notice, PlanUpdated, StateChanged
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import EMPTY_PLAN
from voice_gateway.session.orchestrator import RESUME_NOTE, CallSession

SILENCE = b"\x00\x00" * 320
_t = np.arange(320, dtype=np.float32) / 16000
LOUD = float32_to_pcm16((0.3 * np.sin(2 * np.pi * 300 * _t)).astype(np.float32))


class RecordingClient:
    def __init__(self) -> None:
        self.notices: list[Notice] = []

    async def send_audio(self, pcm: bytes) -> None: ...

    async def clear_playback(self) -> None: ...

    async def notify(self, notice: Notice) -> None:
        self.notices.append(notice)


class SpyLLM(FakeLLM):
    def __init__(self) -> None:
        super().__init__(0.01, 0.0)
        self.requests: list[Sequence[ChatMessage]] = []

    def stream_reply(self, messages):  # type: ignore[no-untyped-def]
        self.requests.append(messages)
        return super().stream_reply(messages)


async def eventually(pred: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not pred():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


def make(
    scripts: list[str], asr_latency: float = 0.01
) -> tuple[CallSession, RecordingClient, SpyLLM]:
    client, llm = RecordingClient(), SpyLLM()
    session = CallSession(
        call_id="t",
        client=client,
        vad=energy_vad(),
        asr=ScriptedASR(scripts, asr_latency),
        llm=llm,
        tts=ToneTTS(first_audio_delay_s=0),
        planner=FakePlanner(latency_s=0.01),
    )
    return session, client, llm


def push(s: CallSession, *parts: tuple[bytes, int]) -> None:
    for frame, n in parts:
        for _ in range(n):
            s.push_audio(frame)


async def test_card_updates_and_the_next_reply_sees_it() -> None:
    s, client, llm = make(["Goa jaana hai", "haan"])
    run = asyncio.create_task(s.run())
    push(s, (LOUD, 20), (SILENCE, 30))
    await eventually(lambda: PlanUpdated(GOA) in client.notices)
    await eventually(lambda: StateChanged("speaking", 1) in client.notices)
    push(s, (LOUD, 20), (SILENCE, 30))
    await eventually(lambda: len(llm.requests) == 2)
    s.close()
    await run
    assert "South Goa" not in llm.requests[0][0].content
    assert "South Goa" in llm.requests[1][0].content


async def test_pause_mid_sentence_keeps_the_first_half() -> None:
    s, _client, llm = make(["Goa ka plan", "sab veg hain"], asr_latency=0.1)
    run = asyncio.create_task(s.run())
    push(s, (LOUD, 20), (SILENCE, 26), (LOUD, 20), (SILENCE, 30))
    await eventually(lambda: len(llm.requests) == 1)
    s.close()
    await run
    assert [m.content for m in llm.requests[0][1:]] == ["Goa ka plan", "sab veg hain"]


async def test_noise_that_cuts_the_agent_off_makes_it_resume() -> None:
    s, client, llm = make(["Goa", ""])
    run = asyncio.create_task(s.run())
    push(s, (LOUD, 20), (SILENCE, 30))
    await eventually(lambda: StateChanged("speaking", 1) in client.notices)
    push(s, (LOUD, 12), (SILENCE, 30))
    await eventually(lambda: len(llm.requests) == 2)
    s.close()
    await run
    assert llm.requests[1][-1].content == RESUME_NOTE


async def test_sarvam_planner_sends_a_self_contained_schema() -> None:
    seen: dict[str, object] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(json.loads(req.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": GOA.model_dump_json()}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        out = await SarvamPlanner(http, "k").update([ChatMessage("user", "Goa")], EMPTY_PLAN)
    assert out == GOA
    assert "$ref" not in json.dumps(seen["response_format"])
