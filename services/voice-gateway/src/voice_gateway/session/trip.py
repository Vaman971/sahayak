import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from itertools import zip_longest

from sahayak_core.logging import get_logger

from voice_gateway.ports.client import PlanUpdated, TripStatus
from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import (
    EMPTY_CARD,
    DayPlan,
    PlannerPort,
    Source,
    Trip,
    TripAsk,
    TripCard,
)
from voice_gateway.ports.search import SearchPort, SearchResult

log = get_logger()

MAX_FACTS = 10
PREMIUM_DAY = 2500  # rupees per person: from here on a day needs more than sights and cafes
SEARCH_TIMEOUT_S = 6.0


def queries(plan: Trip) -> list[str]:
    month = date.today().strftime("%B %Y")
    prefs = " ".join(plan.preferences[:3])
    premium = any(t >= PREMIUM_DAY for t in plan.day_targets)
    if premium:  # the usual searches find mostly free and cheap places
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
    return found[::-1] if premium else found  # the first ones get the most results


def needs_new_plan(old: Trip, new: Trip) -> bool:
    def key(t: Trip) -> tuple[object, ...]:
        likes = frozenset(p.casefold() for p in t.preferences)
        return (
            t.destination.casefold(),
            t.num_days,
            t.budget_inr,
            t.budget_scope,
            t.day_budgets,
            t.spend_goal_inr,
            likes,
        )

    return key(old) != key(new)


def settle(ask: TripAsk, card: TripCard) -> TripAsk:
    """Corrects a label that does not fit the rest of the answer. The model often mixes them up."""
    old = card.trip
    new = ask.trip.model_copy(update={"spend_goal_inr": old.spend_goal_inr})
    if not card.days or ask.latest not in ("change", "details"):
        return ask
    if new.travellers != old.travellers or needs_new_plan(old, new):
        return ask  # the notes changed, so the plan follows them anyway

    total, amount = sum(d.total for d in card.days), ask.amount_inr
    quoted = total * 0.9 <= amount <= total * 1.1
    if amount > 0 and not quoted and amount != old.budget_per_person:
        return ask.model_copy(update={"latest": "spend_more" if amount > total else "spend_less"})
    if ask.latest == "details" and ask.change:
        return ask.model_copy(update={"latest": "change"})  # no new detail, but a request
    return ask


def spend_goal(ask: TripAsk, card: TripCard) -> int:
    """What the plan should cost per person after this message, 0 = no wish.

    The model only says what the caller meant. Working out the number is left to code.
    """
    old, budget = card.trip, ask.trip.budget_per_person
    total = sum(d.total for d in card.days)
    more, less = ask.latest == "spend_more", ask.latest == "spend_less"
    goal = old.spend_goal_inr
    if more or less:
        amount = ask.amount_inr
        quoted = total * 0.9 <= amount <= total * 1.1  # "it shows 28,000 now" is not a wish
        if amount > 0 and not quoted and not (more and amount < total):
            goal = amount
        elif more:
            goal = budget if budget > total else total * 3 // 2
        else:
            goal = budget if 0 < budget < total else total * 3 // 5
    elif card.days and old.budget_per_person and budget != old.budget_per_person:
        if ask.latest != "nothing":
            goal = budget  # a new budget for a plan on the screen: make the plan follow it
    return min(goal, budget) if budget else goal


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
        self._last_changes: list[str] = []  # in case the caller does not see them on the card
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
        ask = settle(await self._planner.understand(messages, self.card.trip), self.card)
        if ask.latest == "spend_more" and ask.amount_inr > ask.trip.budget_per_person > 0:
            # "20,000 is fine too" raises the budget, even if the model kept the old one
            more = {"budget_inr": ask.amount_inr, "budget_scope": "per_person_total"}
            ask = ask.model_copy(update={"trip": ask.trip.model_copy(update=more)})
        old = self.card.trip
        trip = ask.trip.model_copy(update={"spend_goal_inr": spend_goal(ask, self.card)})
        if ask.latest in ("spend_more", "spend_less") and trip.day_budgets == old.day_budgets:
            trip = trip.model_copy(update={"day_budgets": []})  # the new wish replaces them
        log.info(
            "trip.heard",
            ms=self._ms(t0),
            latest=ask.latest,
            amount=ask.amount_inr,
            change=ask.change,
            **trip.model_dump(),
        )

        wants_change = ask.latest not in ("nothing", "details")
        if ask.latest == "not_on_screen" and self._last_changes:
            self._changes += self._last_changes  # what they asked for before still counts
        elif wants_change:
            said = next((m.content for m in reversed(messages) if m.role == "user"), "")
            self._changes.append(ask.change or said)
        self._stale = self._stale or wants_change or needs_new_plan(old, trip)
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
        self._last_changes, self._changes = self._changes, []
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
