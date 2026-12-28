import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from itertools import zip_longest

from sahayak_core.logging import get_logger

from voice_gateway.ports.client import PlanUpdated, TripStatus
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import EMPTY_CARD, DayPlan, PlannerPort, Source, Trip, TripCard
from voice_gateway.ports.search import SearchPort, SearchResult

log = get_logger()

MAX_FACTS = 10
SEARCH_TIMEOUT_S = 6.0


def queries(plan: Trip) -> list[str]:
    month = date.today().strftime("%B %Y")
    prefs = " ".join(plan.preferences[:3])
    if plan.use_full_budget:  # the usual searches find mostly free and cheap places
        prefs = f"{prefs} fine dining".strip()
        costs = f"{plan.destination} premium experiences cruise spa tour price per person"
    else:
        costs = f"{plan.destination} average cost per person per day food local transport rupees"

    found = [
        f"{plan.destination} {plan.num_days} day itinerary by area {month}",
        f"{plan.destination} places to visit entry fee and timings",
        costs,
        f"best {prefs} restaurants in {plan.destination} price per person",
    ]
    return found[::-1] if plan.use_full_budget else found  # the first ones get the most results


def needs_new_plan(old: Trip, new: Trip) -> bool:
    def key(t: Trip) -> tuple[object, ...]:
        likes = frozenset(p.casefold() for p in t.preferences)
        return (
            t.destination.casefold(),
            t.num_days,
            t.budget_inr,
            t.budget_scope,
            t.day_budgets,
            t.use_full_budget,
            likes,
        )

    return key(old) != key(new)


def drop_bad_sources(days: Sequence[DayPlan], count: int) -> list[DayPlan]:
    """Without a real result behind it, a price is only our estimate."""
    return [
        d.model_copy(
            update={
                "activities": [
                    a
                    if 0 < a.source <= count
                    else a.model_copy(update={"source": 0, "cost_quoted": False})
                    for a in d.activities
                ]
            }
        )
        for d in days
    ]


class TripKeeper:
    """Listens to the call and rewrites the card only when the caller wants something new."""

    def __init__(
        self,
        planner: PlannerPort,
        search: SearchPort,
        publish: Callable[[PlanUpdated], Awaitable[None]],
        card: TripCard | None = None,
    ) -> None:
        self._planner = planner
        self._search = search
        self._publish = publish
        self._pending: Sequence[ChatMessage] | None = None
        self._changes: list[str] = []
        self.card = card or EMPTY_CARD
        self.status: TripStatus = "ready" if self.card.days else "empty"
        self._stale = not self.card.days  # True until the card matches what the caller wants

    def submit(self, messages: Sequence[ChatMessage]) -> None:
        self._pending = messages  # newest conversation wins

    async def run(self) -> None:
        while (messages := self._pending) is not None:
            self._pending = None
            try:
                await self._update(messages)
            except Exception:  # one bad answer must not end the card for the whole call
                log.exception("trip.failed")
                await self._show("failed")

    async def _update(self, messages: Sequence[ChatMessage]) -> None:
        t0 = time.monotonic()
        ask = await self._planner.understand(messages, self.card.trip)
        old, trip = self.card.trip, ask.trip
        log.info("trip.heard", ms=self._ms(t0), change=ask.change, **trip.model_dump())

        if ask.change:
            self._changes.append(ask.change)
        self._stale = self._stale or bool(ask.change) or needs_new_plan(old, trip)
        if trip.destination.casefold() != old.destination.casefold():
            # A new place starts clean, or old beaches leak into the new plan.
            self.card = EMPTY_CARD
        self.card = self.card.model_copy(update={"trip": trip})

        if not trip.destination or not trip.num_days:
            return await self._show("empty")
        if not self._stale:
            return await self._show("ready")

        await self._show("writing")
        facts = await self._find(trip)
        if self._pending is not None:
            return None  # the caller said more: hear that first. Still stale, so it gets written
        plan = await self._planner.write(trip, self.card.days, self._changes, facts)
        self._changes.clear()
        self._stale = False
        self.card = TripCard(
            trip=trip,
            days=drop_bad_sources(plan.days, len(facts)),
            packing=plan.packing,
            sources=[Source(title=f.title, url=f.url) for f in facts],
        )
        await self._show("ready")
        log.info("trip.ready", ms=self._ms(t0), days=len(plan.days), facts=len(facts))

    async def _find(self, trip: Trip) -> list[SearchResult]:
        """Web facts, or an empty list: a plan without sources beats no plan."""

        async def one(query: str) -> list[SearchResult]:
            try:
                async with asyncio.timeout(SEARCH_TIMEOUT_S):
                    return await self._search.search(query)
            except Exception as e:
                log.warning("trip.search_failed", query=query, error=repr(e))
                return []

        found = await asyncio.gather(*(one(q) for q in queries(trip)))
        unique: dict[str, SearchResult] = {}
        for rank in zip_longest(*found):  # the best hit of every query first, then the second
            for hit in rank:
                if hit is not None:
                    unique.setdefault(hit.url, hit)
        return list(unique.values())[:MAX_FACTS]

    async def _show(self, status: TripStatus) -> None:
        self.status = status
        await self._publish(PlanUpdated(self.card, status))

    @staticmethod
    def _ms(start: float) -> int:
        return round((time.monotonic() - start) * 1000)
