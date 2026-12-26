from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from voice_gateway.ports.llm import ChatMessage


class DayPlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    day: int
    title: str
    activities: list[str]


class TripPlan(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    destination: str
    days: list[DayPlan]
    budget_per_person_inr: int  # 0 = not mentioned yet
    preferences: list[str]
    packing: list[str]


EMPTY_PLAN = TripPlan(destination="", days=[], budget_per_person_inr=0, preferences=[], packing=[])


class PlannerPort(Protocol):
    async def update(self, messages: Sequence[ChatMessage], current: TripPlan) -> TripPlan: ...
