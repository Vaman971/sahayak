from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.search import SearchResult


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Activity(_Model):
    time: Literal["Morning", "Afternoon", "Evening", "Night"]
    name: str
    tip: str  # one useful line, or empty
    cost_inr: int  # per person estimate from a source, 0 = unknown
    source: int  # number of the search result behind it, 0 = none


class DayPlan(_Model):
    day: int
    area: str
    activities: list[Activity]


class TripPlan(_Model):
    # Field order matterns: the model commits to the number of days before it writes them.
    destination: str
    num_days: int  # 0 = not mentioned yet
    budget_inr: int  # 0 =  not mentioned
    budget_scope: Literal["unknown", "per_person_per_day", "per_person_total", "group_total"]
    preferences: list[str]
    days: list[DayPlan]
    packing: list[str]

    def keep_sources(self, count: int) -> "TripPlan":
        """Drops source members that do not point at one of `count` results."""

        def fix(a: Activity) -> Activity:
            return a if 0 <= a.source <= count else a.model_copy(update={"source": 0})

        days = [
            d.model_copy(update={"activities": [fix(a) for a in d.activities]}) for d in self.days
        ]

        return self.model_copy(update={"days": days})


class Source(_Model):
    title: str
    url: str


class TripCard(_Model):
    plan: TripPlan
    sources: list[Source]


EMPTY_PLAN = TripPlan(
    destination="",
    num_days=0,
    budget_inr=0,
    budget_scope="unknown",
    preferences=[],
    days=[],
    packing=[],
)

EMPTY_CARD = TripCard(plan=EMPTY_PLAN, sources=[])


class PlannerPort(Protocol):
    async def update(
        self, messages: Sequence[ChatMessage], current: TripPlan, facts: Sequence[SearchResult]
    ) -> TripPlan: ...
