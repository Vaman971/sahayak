import asyncio
import json
from collections.abc import Callable, Sequence

import httpx
import numpy as np
from voice_gateway.adapters.fakes.asr import ScriptedASR
from voice_gateway.adapters.fakes.llm import FakeLLM
from voice_gateway.adapters.fakes.planner import FakePlanner, goa
from voice_gateway.adapters.fakes.search import FakeSearch
from voice_gateway.adapters.fakes.tts import ToneTTS
from voice_gateway.adapters.sarvam.planner import SarvamPlanner
from voice_gateway.adapters.vad.energy import energy_vad
from voice_gateway.audio.pcm import float32_to_pcm16
from voice_gateway.ports.client import Notice, PlanUpdated, StateChanged
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import EMPTY_PLAN, TripPlan
from voice_gateway.ports.search import SearchResult
from voice_gateway.session.orchestrator import RESUME_NOTE, CallSession
from voice_gateway.session.trip import TripKeeper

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


def answer(plan: TripPlan) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": plan.model_dump_json()}}]})


async def test_card_updates_and_the_next_reply_sees_it() -> None:
    s, client, llm = make(["Goa jaana hai", "haan"])
    run = asyncio.create_task(s.run())
    push(s, (LOUD, 20), (SILENCE, 30))
    await eventually(lambda: any(isinstance(n, PlanUpdated) for n in client.notices))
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
            200, json={"choices": [{"message": {"content": goa().model_dump_json()}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        out = await SarvamPlanner(http, "k").update([ChatMessage("user", "Goa")], EMPTY_PLAN, [])
    assert out == goa()
    assert "$ref" not in json.dumps(seen["response_format"])


async def test_planner_asks_again_when_days_are_missing() -> None:
    answers = [goa().model_copy(update={"num_days": 4}), goa()]
    bodies: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(req.content.decode())
        return answer(answers[len(bodies) - 1])

    facts = [SearchResult("Fort guide", "https://x.in", "Entry is free")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        planner = SarvamPlanner(http, "k")
        out = await planner.update([ChatMessage("user", "4 din")], EMPTY_PLAN, facts)
    assert len(out.days) == out.num_days == 2
    assert "$ref" not in bodies[0]
    assert "[1] Fort guide" in bodies[0]
    assert "num_days is 4 but days has 2" in bodies[1]


async def test_draft_first_then_checked_card_with_sources() -> None:
    shown: list[PlanUpdated] = []

    async def publish(p: PlanUpdated) -> None:
        shown.append(p)

    search = FakeSearch()
    trip = TripKeeper(FakePlanner(0), search, publish)
    for _ in range(2):
        trip.submit([ChatMessage("user", "Goa")])
        await trip.run()
    assert [p.checking for p in shown] == [True, False, False]
    assert shown[0].card.sources == []
    assert shown[1].card.plan.days[0].activities[0].source == 1
    assert len(search.queries) == 3  # the second turn did not search again


async def test_failed_search_keeps_the_draft() -> None:
    class Broken:
        async def search(self, query: str) -> list[SearchResult]:
            raise RuntimeError("quota")

    shown: list[PlanUpdated] = []

    async def publish(p: PlanUpdated) -> None:
        shown.append(p)

    trip = TripKeeper(FakePlanner(0), Broken(), publish)
    trip.submit([ChatMessage("user", "Goa")])
    await trip.run()
    assert [p.checking for p in shown] == [True, False]
    assert shown[-1].card.plan.destination == "South Goa"


def test_source_numbers_that_do_not_exist_are_dropped() -> None:
    assert goa(source=7).keep_sources(3) == goa(source=0)
