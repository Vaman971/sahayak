import asyncio
import json
from collections.abc import Callable, Sequence

import httpx
import numpy as np
from voice_gateway.adapters.fakes.asr import ScriptedASR
from voice_gateway.adapters.fakes.llm import FakeLLM
from voice_gateway.adapters.fakes.planner import GOA, FakePlanner, hears, itinerary
from voice_gateway.adapters.fakes.romanise import FakeRomaniser
from voice_gateway.adapters.fakes.search import FakeSearch
from voice_gateway.adapters.fakes.tts import ToneTTS
from voice_gateway.adapters.sarvam.planner import SarvamPlanner, aims
from voice_gateway.adapters.vad.energy import energy_vad
from voice_gateway.audio.pcm import float32_to_pcm16
from voice_gateway.ports.client import Notice, PlanUpdated
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import EMPTY_CARD, Itinerary, TripAsk, spend_of
from voice_gateway.ports.search import SearchResult
from voice_gateway.prompts.render import render
from voice_gateway.session.orchestrator import CallSession
from voice_gateway.session.trip import (
    MAX_FACTS,
    TripKeeper,
    drop_bad_sources,
    queries,
    settle,
    spend_goal,
)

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
        romaniser=FakeRomaniser(),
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
    trip, planner, shown = keeper([hears(GOA)] * 2)
    await say(trip)
    await say(trip, "thank you")
    assert [p.status for p in shown] == ["writing", "ready", "ready"]
    assert len(planner.writes) == 1
    assert trip.card.sources[0].url == "https://example.com/goa"


async def test_spending_up_to_the_budget_rewrites_the_card() -> None:
    full = GOA.model_copy(update={"spend_goal_inr": 20000})
    trip, planner, shown = keeper([hears(GOA), hears(GOA, "spend_more")])
    await say(trip)
    await say(trip, "reach the limit")
    assert [p.status for p in shown] == ["writing", "ready"] * 2
    assert planner.writes[1][0].day_targets == [10000, 10000]
    found = " ".join(itinerary().problems(full))
    assert "Day 1 costs 1800 rupees, but the caller wants to spend about 10000" in found
    assert "fine dining" in " ".join(queries(full))


async def test_a_cheap_plan_is_never_shown_to_the_model_again() -> None:
    full = GOA.model_copy(update={"spend_goal_inr": 20000})
    cheap = itinerary()
    days = []
    for d in cheap.days:
        first = d.activities[0].model_copy(update={"name": f"Yacht {d.day}", "cost_inr": 8000})
        days.append(d.model_copy(update={"activities": [first, *d.activities[1:]]}))
    dear = cheap.model_copy(update={"days": days})
    answers, bodies = [as_form(cheap), as_form(dear)], []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(req.content.decode())
        return sse(answers[len(bodies) - 1])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        plan = await SarvamPlanner(http, "k").write(full, cheap.days, ["Spend more"], [])
    assert plan == dear
    assert len(bodies) == 2
    assert not any("Palolem Beach" in b for b in bodies)
    assert "paid experience of about 4500" in bodies[0]
    assert "Day 1 costs 1800 rupees" in bodies[1]
    assert full.worth_keeping(dear.days) == dear.days
    assert GOA.worth_keeping(cheap.days) == cheap.days


async def test_a_new_place_starts_from_a_clean_card() -> None:
    whole = GOA.model_copy(update={"destination": "Goa"})
    trip, planner, _ = keeper([hears(whole), hears(GOA)])
    await say(trip)
    await say(trip, "sirf South Goa")
    assert planner.writes[1][0].destination == "South Goa"
    assert planner.writes[1][1] == []  # no old beaches passed on


async def test_a_failure_is_shown_and_the_next_turn_tries_again() -> None:
    trip, planner, shown = keeper([hears(GOA)] * 2)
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


def test_the_rest_of_the_budget_goes_to_the_open_day() -> None:
    trip = GOA.model_copy(
        update={
            "num_days": 3,
            "budget_inr": 15000,
            "budget_scope": "per_person_total",
            "day_budgets": [4000, 5000, 0],
        }
    )
    assert trip.day_targets == [4000, 5000, 6000]
    group = trip.model_copy(update={"budget_inr": 60000, "budget_scope": "group_total"})
    assert group.budget_per_person == 15000
    assert group.day_targets == [1000, 1250, 12750]
    assert GOA.day_targets == []


def test_spend_is_added_up_per_day_and_compared_with_the_budget() -> None:
    card = EMPTY_CARD.model_copy(update={"trip": GOA, "days": itinerary().days})
    spend = spend_of(card)
    assert [d.total for d in spend.days] == [1800, 1800]  # 3 x 300 + food 500 + travel 400
    assert (spend.total, spend.budget) == (3600, 20000)
    said = render(
        "voice.j2",
        trip=GOA,
        missing=[],
        status="ready",
        days="x",
        spend=spend,
        language="Tamil",
        end_mark="[END]",
        finished=False,
    )
    assert "Day 2: about 1800 rupees\nWhole trip: about 3600 rupees of a budget of 20000" in said
    assert "Reply in Tamil" in said


def test_free_and_over_budget_days_are_problems() -> None:
    plan = itinerary()
    day = plan.days[0]
    dear = day.model_copy(update={"food_inr": 5000})
    free = [a.model_copy(update={"cost_inr": 0}) for a in plan.days[1].activities]
    nothing = plan.days[1].model_copy(
        update={"activities": free, "food_inr": 0, "local_travel_inr": 0}
    )
    poor = GOA.model_copy(update={"budget_inr": 1000, "budget_scope": "per_person_total"})
    found = " ".join(plan.model_copy(update={"days": [dear, nothing]}).problems(poor))
    assert "Day 2 has no costs" in found
    assert "over the budget of 1000" in found
    assert plan.problems(GOA) == []


def test_an_overfull_day_loses_extras_from_its_busiest_part() -> None:
    plan = itinerary()
    day = plan.days[0]
    extra = [day.activities[0].model_copy(update={"name": f"Beach {n}"}) for n in range(2)]
    full = day.model_copy(update={"activities": [*extra, *day.activities]})
    kept = plan.model_copy(update={"days": [full]}).trimmed().days[0].activities
    assert [a.time for a in kept] == ["Morning", "Morning", "Afternoon", "Evening"]
    assert plan.trimmed() == plan


def test_a_day_far_from_the_wanted_amount_is_a_problem() -> None:
    trip = GOA.model_copy(update={"day_budgets": [4000, 1000]})
    found = itinerary().problems(trip)
    assert len(found) == 2
    assert "Day 1 costs 1800 rupees, but the caller wants to spend about 4000" in found[0]
    assert "cheaper" in found[1]


async def test_every_search_gets_a_share_of_the_facts() -> None:
    class Search:
        async def search(self, query: str) -> list[SearchResult]:
            return [SearchResult(query, f"https://x.in/{query}/{n}", "") for n in range(4)]

    trip = TripKeeper(FakePlanner(0), Search(), RecordingClient().notify)
    await say(trip)
    titles = [s.title for s in trip.card.sources]
    assert len(titles) == MAX_FACTS
    assert min(titles.count(t) for t in set(titles)) >= 2
    assert len(set(titles)) == 4


def test_code_works_out_what_the_plan_should_cost() -> None:
    trip = GOA.model_copy(update={"budget_inr": 20000, "budget_scope": "per_person_total"})
    card = EMPTY_CARD.model_copy(update={"trip": trip, "days": itinerary().days})  # costs 3600
    assert spend_goal(hears(trip, "spend_more", 10000), card) == 10000
    assert spend_goal(hears(trip, "spend_more"), card) == 20000
    assert spend_goal(hears(trip, "spend_more", 3000), card) == 20000  # "3000 is too little"
    assert spend_goal(hears(trip, "spend_more", 90000), card) == 20000  # never over the budget
    assert spend_goal(hears(trip, "spend_less", 2000), card) == 2000
    assert spend_goal(hears(trip, "spend_less", 3600), card) == 2160  # only quotes the card
    assert spend_goal(hears(trip, "nothing"), card) == 0
    small = trip.model_copy(update={"budget_inr": 3000})
    assert spend_goal(hears(small, "spend_less"), card) == 3000  # over the budget: back to it
    assert spend_goal(hears(small, "details"), card) == 3000  # a new budget moves the plan


async def test_a_change_the_caller_does_not_see_is_made_again() -> None:
    asks = [
        hears(GOA),
        hears(GOA, "spend_more", 10000, "Add premium places"),
        hears(GOA, "not_on_screen", 0, "Nothing changed"),
        hears(GOA),
    ]
    trip, planner, _ = keeper(asks)
    for _ in asks:
        await say(trip)
    assert [w[2] for w in planner.writes] == [[], ["Add premium places"], ["Add premium places"]]
    assert planner.writes[2][0].spend_goal_inr == 10000


async def test_a_copied_plan_is_refused() -> None:
    old = itinerary()
    days = [d.model_copy(update={"food_inr": 700}) for d in old.days]
    new = old.model_copy(update={"days": days})
    answers, bodies = [as_form(old), as_form(new)], []

    def handler(req: httpx.Request) -> httpx.Response:
        bodies.append(req.content.decode())
        return sse(answers[len(bodies) - 1])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        plan = await SarvamPlanner(http, "k").write(GOA, old.days, ["Other places"], [])
    assert plan == new
    assert "Palolem Beach" in bodies[0]
    assert "Palolem Beach" not in bodies[1]
    assert "This is the old plan again" in bodies[1]


def test_a_plan_over_the_budget_loses_its_dearest_extras() -> None:
    plan = itinerary()
    day = plan.days[0]
    yacht = day.activities[0].model_copy(update={"name": "Yacht", "cost_inr": 9000})
    dear = day.model_copy(update={"activities": [yacht, *day.activities]})
    over = plan.model_copy(update={"days": [dear, plan.days[1]]})
    assert over.within(5000) == plan
    assert over.within(50000) == over
    assert plan.within(100) == plan  # 3 activities a day stay


async def test_offering_more_than_the_budget_raises_the_budget() -> None:
    small = GOA.model_copy(update={"budget_inr": 15000, "budget_scope": "per_person_total"})
    trip, planner, _ = keeper([hears(small), hears(small, "spend_more", 20000)])
    await say(trip)
    await say(trip, "20,000 bhi chalega")
    written = planner.writes[-1][0]
    assert (written.budget_per_person, written.spend_goal_inr) == (20000, 20000)


async def test_a_wrong_label_does_not_lose_the_request() -> None:
    """Answers the live model gave: the label was wrong, the rest was right."""
    trip = GOA.model_copy(update={"budget_inr": 20000, "budget_scope": "per_person_total"})
    more, _, _ = keeper([hears(trip), hears(trip, "change", 10000, "Willing to spend more")])
    await say(more)
    await say(more)
    assert more.card.trip.spend_goal_inr == 10000

    costs, planner, _ = keeper([hears(trip), hears(trip, "details", 0, "Add daily costs")])
    await say(costs)
    await say(costs)
    assert planner.writes[1][2] == ["Add daily costs"]


def test_a_label_that_fits_is_left_alone() -> None:
    trip = GOA.model_copy(update={"budget_inr": 20000, "budget_scope": "per_person_total"})
    card = EMPTY_CARD.model_copy(update={"trip": trip, "days": itinerary().days})  # costs 3600
    longer = trip.model_copy(update={"num_days": 4})
    for ask in (
        hears(trip, "nothing"),
        hears(trip, "details"),
        hears(trip, "change", 3600, "It shows 3600, add a beach"),  # only quotes the card
        hears(trip, "change", 20000, "Add a beach"),  # only repeats the budget
        hears(longer, "details", 10000, "Make it 4 days"),
    ):
        assert settle(ask, card) == ask


def test_amounts_for_single_days_leave_room_under_the_budget() -> None:
    days = {"num_days": 3, "budget_inr": 15000, "budget_scope": "per_person_total"}
    trip = GOA.model_copy(update={**days, "day_budgets": [4000, 5000, 0]})
    assert aims(trip) == [3800, 4750, 5700]
    assert aims(trip.model_copy(update={"day_budgets": [4000, 5000, 3000]})) == [4000, 5000, 3000]
    whole = trip.model_copy(update={"day_budgets": [], "spend_goal_inr": 15000})
    assert aims(whole) == [4500, 4500, 4500]
