import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import date

from sahayak_core.logging import get_logger

from voice_gateway.ports.client import PlanUpdated
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import EMPTY_CARD, PlannerPort, Source, TripCard, TripPlan
from voice_gateway.ports.search import SearchPort, SearchResult

log = get_logger()

MAX_FACTS = 10


def trip_key(plan: TripPlan) -> tuple[str, int] | None:
    """what makes a trip worth researching again: a place or a new length"""
    if not plan.destination or plan.num_days == 0:
        return None

    return plan.destination.lower(), plan.num_days


def queries(plan: TripPlan) -> list[str]:
    month = date.today().strftime("%B %Y")
    prefs = " ".join(plan.preferences[:3])

    return [
        f"{plan.destination} {plan.num_days} day itinerary by area {month}",
        f"{plan.destination} places to visit entry fee and timings",
        f"best {prefs} restaurants in {plan.destination} price per person",
    ]


class TripKeeper:
    """Keeeps the trip card up to date: a quick draft first, then a version checked on the web."""

    def __init__(
        self,
        planner: PlannerPort,
        search: SearchPort | None,
        publish: Callable[[PlanUpdated], Awaitable[None]],
        card: TripCard | None = None,
    ) -> None:
        self._planner = planner
        self._search = search
        self._publish = publish
        self._pending: Sequence[ChatMessage] | None = None
        self.card = card or EMPTY_CARD
        self._researched = trip_key(self.card.plan) if self.card.sources else None

    def submit(self, messages: Sequence[ChatMessage]) -> None:
        self._pending = messages  # newest conversation wins

    async def run(self) -> None:
        while (messages := self._pending) is not None:
            self._pending = None
            t0 = time.monotonic()
            plan = await self._planner.update(messages, self.card.plan, [])
            key = trip_key(plan)
            research = self._search is not None and key is not None and key != self._researched
            sources = [] if research else self.card.sources  # a new trip needs new sources
            await self._show(plan, sources, checking=research)
            log.info("trip.draft", ms=round((time.monotonic() - t0) * 1000), days=len(plan.days))
            if research and self._search is not None:
                await self._check(self._search, messages)

    async def _check(self, search: SearchPort, messages: Sequence[ChatMessage]) -> None:
        key = trip_key(self.card.plan)
        t0 = time.monotonic()
        try:
            facts = await self._find(search)
            if self._pending is not None:
                return  # the caller moved on: draft again first, then check that
            plan = await self._planner.update(messages, self.card.plan, facts)
            self._researched = key
            sources = [Source(title=f.title, url=f.url) for f in facts]
            await self._show(plan, sources, checking=False)
            log.info("trip.checked", ms=round((time.monotonic() - t0) * 1000), facts=len(facts))
        except Exception:
            log.exception("trip.check_failed")
            self._researched = key  # do not retry on every turn
            await self._show(self.card.plan, self.card.sources, checking=False)

    async def _find(self, search: SearchPort) -> list[SearchResult]:
        found = await asyncio.gather(
            *(search.search(q) for q in queries(self.card.plan)), return_exceptions=True
        )
        unique: dict[str, SearchResult] = {}
        for result in found:
            if isinstance(result, BaseException):
                log.warning("trip.search_failed", error=str(result))
                continue
            for hit in result:
                unique.setdefault(hit.url, hit)
        if not unique:
            raise RuntimeError("no search results")
        return list(unique.values())[:MAX_FACTS]

    async def _show(self, plan: TripPlan, sources: list[Source], *, checking: bool) -> None:
        self.card = TripCard(plan=plan.keep_sources(len(sources)), sources=sources)
        await self._publish(PlanUpdated(self.card, checking))
