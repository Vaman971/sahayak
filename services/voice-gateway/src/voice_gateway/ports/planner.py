from collections import Counter
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.search import SearchResult

MIN_ACTIVITIES = 3
MAX_ACTIVITIES = 4
TOO_CHEAP = 0.75  # a day below this share of the wanted amount has to be planned again


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Trip(_Model):
    """What the caller asked for. Only the caller's words change this."""

    destination: str  # empty = not chosen yet
    num_days: int  # 0 = not mentioned yet
    travellers: int  # 0 = not mentioned yet
    budget_inr: int  # 0 = not mentioned yet
    budget_scope: Literal["unknown", "per_person_per_day", "per_person_total", "group_total"]
    preferences: list[str]
    day_budgets: list[int]  # what the caller wants to spend on day 1, 2, ...; 0 = the rest
    use_full_budget: bool  # the caller wants the plan to spend up to the budget

    @property
    def budget_per_person(self) -> int:
        """The budget for one person for the whole trip. 0 = cannot tell."""
        match self.budget_scope:
            case "per_person_per_day":
                return self.budget_inr * self.num_days
            case "group_total":
                return self.budget_inr // self.travellers if self.travellers else 0
            case _:
                return self.budget_inr

    @property
    def day_targets(self) -> list[int]:
        """The caller's wish per person for each day, or [] if they gave none."""
        fill = self.use_full_budget and self.budget_per_person > 0
        if not any(self.day_budgets) and not fill:
            return []
        wanted = [*self.day_budgets, *[0] * self.num_days][: self.num_days]
        if self.budget_scope == "group_total" and self.travellers:
            wanted = [w // self.travellers for w in wanted]
        if open_days := wanted.count(0):  # "the rest" is shared by the days without an amount
            rest = max(0, self.budget_per_person - sum(wanted)) // open_days
            wanted = [w or rest for w in wanted]
        return wanted

    def worth_keeping(self, days: Sequence["DayPlan"]) -> list["DayPlan"]:
        """The days that are not too cheap. The model copies any day it is shown."""
        targets = self.day_targets or [0] * len(days)
        return [d for d, t in zip(days, targets, strict=False) if not t or d.total >= t * TOO_CHEAP]

    @property
    def missing(self) -> list[str]:
        wanted = {
            "destination": self.destination,
            "number of days": self.num_days,
            "budget": self.budget_inr,
        }
        return [name for name, value in wanted.items() if not value]


class TripAsk(_Model):
    trip: Trip
    change: str  # a requested change to the plan itself, or empty


class Activity(_Model):
    time: Literal["Morning", "Afternoon", "Evening", "Night"]
    name: str
    tip: str
    cost_inr: int  # rough price per person, 0 = free
    cost_quoted: bool  # True = the source states this price, False = our estimate
    source: int  # number of the search result behind it, 0 = none


class DayPlan(_Model):
    day: int
    area: str
    activities: list[Activity]
    food_inr: int  # other meals and snacks, per person
    local_travel_inr: int  # cabs, scooters and buses, per person

    @property
    def total(self) -> int:
        return sum(a.cost_inr for a in self.activities) + self.food_inr + self.local_travel_inr


class Itinerary(_Model):
    days: list[DayPlan]
    packing: list[str]

    def trimmed(self) -> "Itinerary":
        """At most 4 activities a day. The extra ones go from the busiest part of the day."""
        days = []
        for d in self.days:
            kept = list(d.activities)
            while len(kept) > MAX_ACTIVITIES:
                busiest = Counter(a.time for a in kept).most_common(1)[0][0]
                kept.remove([a for a in kept if a.time == busiest][-1])
            days.append(d.model_copy(update={"activities": kept}))
        return self.model_copy(update={"days": days})

    def problems(self, trip: Trip) -> list[str]:
        """What is wrong with this plan, in words the model can act on."""
        found = []
        if len(self.days) != trip.num_days:
            found.append(f"There must be exactly {trip.num_days} days, not {len(self.days)}.")
        for d in self.days:
            if len(d.activities) < MIN_ACTIVITIES:
                found.append(f"Day {d.day} has {len(d.activities)} activities, it needs 3 or 4.")
            if d.total <= 0:
                found.append(f"Day {d.day} has no costs. Estimate them.")
        for d, target in zip(self.days, trip.day_targets, strict=False):
            if d.total < target * TOO_CHEAP:
                found.append(
                    f"Day {d.day} costs {d.total} rupees, but the caller wants to spend about "
                    f"{target}. Swap a free sight for a paid experience of about {target // 2} "
                    f"and add a restaurant of about {target // 4}."
                )
            elif d.total > target * 1.2:
                found.append(
                    f"Day {d.day} costs {d.total} rupees, but the caller wants about {target}. "
                    "Swap in cheaper things."
                )
        names = Counter(a.name.casefold() for d in self.days for a in d.activities)
        found += [f'"{name}" appears {n} times.' for name, n in names.items() if n > 1]
        total, budget = sum(d.total for d in self.days), trip.budget_per_person
        if budget and total > budget:
            found.append(f"It costs {total} rupees per person, over the budget of {budget}.")
        return found


class Source(_Model):
    title: str
    url: str


class TripCard(_Model):
    trip: Trip
    days: list[DayPlan]
    packing: list[str]
    sources: list[Source]


class DaySpend(_Model):
    day: int
    total: int
    target: int  # 0 = the caller gave no amount for this day


class Spend(_Model):
    """Rough spend per person, without the hotel or the journey there. Code adds it up."""

    days: list[DaySpend]
    total: int
    budget: int  # 0 = unknown


def spend_of(card: TripCard) -> Spend:
    targets = card.trip.day_targets or [0] * len(card.days)
    return Spend(
        days=[
            DaySpend(day=d.day, total=d.total, target=t)
            for d, t in zip(card.days, targets, strict=False)
        ],
        total=sum(d.total for d in card.days),
        budget=card.trip.budget_per_person,
    )


EMPTY_TRIP = Trip(
    destination="",
    num_days=0,
    travellers=0,
    budget_inr=0,
    budget_scope="unknown",
    preferences=[],
    day_budgets=[],
    use_full_budget=False,
)
EMPTY_CARD = TripCard(trip=EMPTY_TRIP, days=[], packing=[], sources=[])


class PlannerPort(Protocol):
    async def understand(self, messages: Sequence[ChatMessage], trip: Trip) -> TripAsk: ...

    async def write(
        self,
        trip: Trip,
        current: Sequence[DayPlan],
        changes: Sequence[str],
        facts: Sequence[SearchResult],
    ) -> Itinerary: ...
