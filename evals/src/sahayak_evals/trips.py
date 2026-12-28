"""Checks real trip cards against the live APIs, without a voice call.

Name cases to run only those: make eval-trips ARGS="jaipur 'day budgets'"

Each case is a short conversation. Uses about 25 Sarvam chat calls and 12 searches.
"""

import asyncio
import sys
import time
from dataclasses import dataclass

import httpx
from sahayak_core.config import get_settings
from voice_gateway.pipeline import Pipeline, build_pipeline
from voice_gateway.ports.client import PlanUpdated
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import spend_of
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
    targets: tuple[int, ...] = ()
    min_spend: int = 0
    max_spend: int = 0  # 0 = the budget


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
    Case(
        "add costs",
        (GOA, "मुझे इस plan के अंदर per day expenditure चाहिए, वो भी add कर दीजिए"),
        "goa",
        3,
        "per_person_total",
    ),
    Case(
        "day budgets",
        (GOA, "Day 1 pe 4000 ke around, day 2 pe 5000 aur day 3 pe baaki amount"),
        "goa",
        3,
        "per_person_total",
        targets=(4000, 5000, 6000),
    ),
    Case(
        "full budget",
        (
            GOA,
            "I'm also open to spending more. Currently it feels like it is just around 4000. Maybe "
            "include some fancy and expensive places to actually reach the limit, which is 15000.",
        ),
        "goa",
        3,
        "per_person_total",
        targets=(5000, 5000, 5000),
        min_spend=10000,
    ),
    Case(
        "spend more",
        (
            "मैं Mumbai का एक trip plan करना है for 3 days. लोग 4 रहेंगे. per person budget ₹20,000.",
            "आप ₹2450 के around बता रहे हैं but I am happy to spend more than 10,000 also. "
            "तो plan को restructure कर दीजिए.",
        ),
        "mumbai",
        3,
        "per_person_total",
        min_spend=8000,
    ),
    Case(
        "spend less",
        (
            GOA,
            "Include expensive places, reach the full budget.",
            "Too much, please bring it to around 8,000.",
        ),
        "goa",
        3,
        "per_person_total",
        min_spend=6000,
        max_spend=9600,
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

    if case.last_changes_plan and len(case.says) > 1 and card.days == before.days:
        wrong.append("did not rewrite the plan")
    if any(len(d.activities) > 4 for d in card.days):
        wrong.append("an overfull day")
    spend = spend_of(card)
    if any(d.total <= 0 for d in spend.days):
        wrong.append("a day without costs")
    if spend.budget and spend.total > spend.budget:
        wrong.append(f"over budget: {spend.total} of {spend.budget}")
    if spend.total < case.min_spend:
        wrong.append(f"spends only {spend.total}")
    if case.max_spend and spend.total > case.max_spend:
        wrong.append(f"still costs {spend.total}")
    if case.targets and tuple(card.trip.day_targets) != case.targets:
        wrong.append(f"targets {card.trip.day_targets}")

    sourced = sum(a.source > 0 for a in activities)
    return wrong, (
        f"{seconds:5.1f}s  {len(activities):2} activities, {sourced:2} with a source, "
        f"per day {'/'.join(str(d.total) for d in spend.days)}"
    )


async def main() -> None:
    wanted = set(sys.argv[1:])
    cases = [c for c in CASES if not wanted or c.name in wanted]
    if unknown := wanted - {c.name for c in CASES}:
        raise SystemExit(f"unknown cases: {', '.join(sorted(unknown))}")
    slots = asyncio.Semaphore(3)  # quicker than one by one, and gentle on the rate limits
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=5.0)) as client:
        pipeline = build_pipeline(get_settings(), client)  # shared, so searches are cached

        async def run(case: Case) -> bool:
            async with slots:
                wrong, stats = await run_case(case, pipeline)
            print(f"{'FAIL' if wrong else 'ok':<5}{case.name:<12}{stats}  {'; '.join(wrong)}")
            return bool(wrong)

        failed = sum(await asyncio.gather(*(run(c) for c in cases)))
    if failed:
        raise SystemExit(f"{failed} of {len(cases)} cases failed")


if __name__ == "__main__":
    asyncio.run(main())
