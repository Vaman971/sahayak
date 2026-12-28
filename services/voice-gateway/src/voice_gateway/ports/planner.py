from collections import Counter
from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.search import SearchResult

MIN_ACTIVITIES = 3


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
    cost_inr: int  # per person estimate from a source, 0 = unknown
    source: int  # number of the search result behind it, 0 = none


class DayPlan(_Model):
    day: int
    area: str
    activities: list[Activity]


class Itinerary(_Model):
    days: list[DayPlan]
    packing: list[str]

    def problems(self, trip: Trip) -> list[str]:
        """What is wrong with this plan, in words the model can act on."""
        found = []
        if len(self.days) != trip.num_days:
            found.append(f"There must be exactly {trip.num_days} days, not {len(self.days)}.")
        for d in self.days:
            if len(d.activities) < MIN_ACTIVITIES:
                found.append(f"Day {d.day} has {len(d.activities)} activities, it needs 3 or 4.")
        names = Counter(a.name.casefold() for d in self.days for a in d.activities)
        found += [f'"{name}" appears {n} times.' for name, n in names.items() if n > 1]
        return found


class Source(_Model):
    title: str
    url: str


class TripCard(_Model):
    trip: Trip
    days: list[DayPlan]
    packing: list[str]
    sources: list[Source]


EMPTY_TRIP = Trip(
    destination="",
    num_days=0,
    travellers=0,
    budget_inr=0,
    budget_scope="unknown",
    preferences=[],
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
