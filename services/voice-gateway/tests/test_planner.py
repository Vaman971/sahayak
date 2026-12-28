import asyncio
import json
from collections.abc import Callable, Sequence

import httpx
import numpy as np
from voice_gateway.adapters.fakes.asr import ScriptedASR
from voice_gateway.adapters.fakes.llm import FakeLLM
from voice_gateway.adapters.fakes.planner import GOA, FakePlanner, itinerary
from voice_gateway.adapters.fakes.search import FakeSearch
from voice_gateway.adapters.fakes.tts import ToneTTS
from voice_gateway.adapters.sarvam.planner import SarvamPlanner
from voice_gateway.adapters.vad.energy import energy_vad
from voice_gateway.audio.pcm import float32_to_pcm16
from voice_gateway.ports.client import Notice, PlanUpdated
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import Itinerary, TripAsk
from voice_gateway.ports.search import SearchResult
from voice_gateway.session.orchestrator import CallSession
from voice_gateway.session.trip import TripKeeper, drop_bad_sources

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
        search=FakeSearch(),
    )
    return session, client, llm


def push(s: CallSession, *parts: tuple[bytes, int]) -> None:
    for frame, n in parts:
        for _ in range(n):
            s.push_audio(frame)


def sse(text: str) -> httpx.Response:
    chunks = [text[i : i + 40] for i in range(0, len(text), 40)]
    lines = [f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n" for c in chunks]
    return httpx.Response(200, text="".join(lines) + "data: [DONE]\n\n")


def as_form(plan: Itinerary) -> str:
    """The plan the way the model writes it: one key per day."""
    data = plan.model_dump()
    return json.dumps({**data, "days": {f"day_{d['day']}": d for d in data["days"]}})


async def ask_model(answers: list[str]) -> tuple[Itinerary, list[dict[str, object]]]:
    bodies: list[dict[str, object]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(req.content))
        return sse(answers[len(bodies) - 1])

    facts = [SearchResult("Fort guide", "https://x.in", "Entry is free")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        plan = await SarvamPlanner(http, "k").write(GOA, [], ["Fill day 2"], facts)
    return plan, bodies


async def test_blank_and_cut_off_answers_are_retried_in_strict_mode() -> None:
    good = as_form(itinerary())
    stuck = '{"days":' + "\n  " * 5000
    plan, bodies = await ask_model([stuck, good[:300], good])
    assert plan == itinerary()
    assert all("response_format" in b for b in bodies)
    assert [b["temperature"] for b in bodies] == [0.2, 0.6, 0.8]
    assert "$ref" not in json.dumps(bodies[0])
    assert "[1] Fort guide" in json.dumps(bodies[0])


async def test_schema_asks_for_exactly_the_days_of_the_trip() -> None:
    _, bodies = await ask_model([as_form(itinerary())])
    schema = bodies[0]["response_format"]["json_schema"]["schema"]  # type: ignore[index]
    days = schema["properties"]["days"]
    assert days["required"] == [f"day_{n}" for n in range(1, GOA.num_days + 1)]
    assert days["additionalProperties"] is False


async def test_plan_is_kept_when_the_fix_keeps_failing() -> None:
    full = itinerary()
    empty = full.days[1].model_copy(update={"activities": []})
    broken = full.model_copy(update={"days": [full.days[0], empty]})
    plan, bodies = await ask_model([as_form(broken), "", "", ""])
    assert plan == broken
    assert len(bodies) == 4


async def test_empty_day_is_sent_back_to_be_fixed() -> None:
    full = itinerary()
    empty = full.days[1].model_copy(update={"activities": []})
    broken = full.model_copy(update={"days": [full.days[0], empty]})
    plan, bodies = await ask_model([as_form(broken), as_form(full)])
    assert plan == full
    assert "Day 2 has 0 activities" in json.dumps(bodies[1])


def keeper(asks: list[TripAsk]) -> tuple[TripKeeper, FakePlanner, list[PlanUpdated]]:
    shown: list[PlanUpdated] = []

    async def publish(p: PlanUpdated) -> None:
        shown.append(p)

    planner = FakePlanner(0, asks)
    return TripKeeper(planner, FakeSearch(), publish), planner, shown


async def say(trip: TripKeeper, text: str = "x") -> None:
    trip.submit([ChatMessage("user", text)])
    await trip.run()


async def test_small_talk_does_not_rewrite_the_card() -> None:
    trip, planner, shown = keeper([TripAsk(trip=GOA, change="")] * 2)
    await say(trip)
    await say(trip, "thank you")
    assert [p.status for p in shown] == ["writing", "ready", "ready"]
    assert len(planner.writes) == 1
    assert trip.card.sources[0].url == "https://example.com/goa"


async def test_a_new_place_starts_from_a_clean_card() -> None:
    whole = GOA.model_copy(update={"destination": "Goa"})
    trip, planner, _ = keeper([TripAsk(trip=whole, change=""), TripAsk(trip=GOA, change="")])
    await say(trip)
    await say(trip, "sirf South Goa")
    assert planner.writes[1][0].destination == "South Goa"
    assert planner.writes[1][1] == []  # no old beaches passed on


async def test_a_failure_is_shown_and_the_next_turn_tries_again() -> None:
    trip, planner, shown = keeper([TripAsk(trip=GOA, change="")] * 2)
    write = planner.write

    async def broken(*args: object) -> Itinerary:
        raise RuntimeError("bad json")

    planner.write = broken  # type: ignore[method-assign, assignment]
    await say(trip)
    assert shown[-1].status == "failed"
    planner.write = write  # type: ignore[method-assign]
    await say(trip, "hello?")
    assert shown[-1].status == "ready"


def test_source_numbers_that_do_not_exist_are_dropped() -> None:
    assert drop_bad_sources(itinerary(source=7).days, 3) == itinerary(source=0).days
