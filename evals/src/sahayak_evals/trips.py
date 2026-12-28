"""Checks real trip cards against the live APIs, without a voice call.

Each case is a short conversation. Uses about 15 Sarvam chat calls and 10 searches.
"""

import asyncio
import time
from dataclasses import dataclass

import httpx
from sahayak_core.config import get_settings
from voice_gateway.pipeline import Pipeline, build_pipeline
from voice_gateway.ports.client import PlanUpdated
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.session.trip import TripKeeper

GOA = "Goa ka 3 din ka New Year plan banao, sab vegetarian hain, 4 log, budget 15 hazaar per person"
NORTH_GOA = ("anjuna", "baga", "calangute", "vagator", "candolim", "divar", "arambol", "morjim")


@dataclass(frozen=True)
class Case:
    name: str
    says: tuple[str, ...]
    place: str
    days: int
    scope: str
    banned: tuple[str, ...] = ()
    last_changes_plan: bool = True


CASES = [
    Case("basic", (GOA,), "goa", 3, "per_person_total"),
    Case("narrow", (GOA, "नहीं, सिर्फ South Goa"), "south goa", 3, "per_person_total", NORTH_GOA),
    Case(
        "more days",
        (GOA, "4 din kar do, aur budget 10 हज़ार per day rakho"),
        "goa",
        4,
        "per_person_per_day",
    ),
    Case(
        "small talk",
        (GOA, "बढ़िया है, thank you"),
        "goa",
        3,
        "per_person_total",
        last_changes_plan=False,
    ),
    Case(
        "jaipur",
        ("Jaipur jaana hai 2 din ke liye, 5 log, total 20 हज़ार",),
        "jaipur",
        2,
        "group_total",
    ),
]


async def run_case(case: Case, pipeline: Pipeline) -> tuple[list[str], str]:
    async def publish(_: PlanUpdated) -> None: ...

    trip = TripKeeper(pipeline.planner(), pipeline.search(), publish)
    talk: list[ChatMessage] = []
    before = trip.card
    seconds = 0.0
    for text in case.says:
        before = trip.card
        talk.append(ChatMessage("user", text))
        t0 = time.monotonic()
        trip.submit(list(talk))
        await trip.run()
        seconds = time.monotonic() - t0
        talk.append(ChatMessage("assistant", "ठीक है, plan screen पर आ रहा है।"))

    card = trip.card
    activities = [a for d in card.days for a in d.activities]
    wrong = []
    if trip.status != "ready":
        wrong.append(f"status {trip.status}")
    if card.trip.destination.casefold() != case.place:
        wrong.append(f"place {card.trip.destination!r}")
    if (len(card.days), card.trip.num_days) != (case.days, case.days):
        wrong.append(f"{len(card.days)} days")
    if card.trip.budget_scope != case.scope:
        wrong.append(f"budget {card.trip.budget_scope}")
    if any(len(d.activities) < 3 for d in card.days):
        wrong.append("a thin day")
    names = [a.name.casefold() for a in activities]
    wrong += [f"{n} is outside" for n in names if any(b in n for b in case.banned)]
    if not case.last_changes_plan and card.days != before.days:
        wrong.append("rewrote the plan for small talk")

    sourced = sum(a.source > 0 for a in activities)
    return wrong, f"{seconds:5.1f}s  {len(activities):2} activities, {sourced:2} with a source"


async def main() -> None:
    failed = 0
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=5.0)) as client:
        pipeline = build_pipeline(get_settings(), client)  # shared, so searches are cached
        for case in CASES:
            wrong, stats = await run_case(case, pipeline)
            failed += bool(wrong)
            print(f"{'FAIL' if wrong else 'ok':<5}{case.name:<12}{stats}  {'; '.join(wrong)}")
    if failed:
        raise SystemExit(f"{failed} of {len(CASES)} cases failed")


if __name__ == "__main__":
    asyncio.run(main())
