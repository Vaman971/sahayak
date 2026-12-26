import asyncio
from collections.abc import Sequence

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import DayPlan, TripPlan

GOA = TripPlan(
    destination="South Goa",
    days=[
        DayPlan(day=1, title="Palolem", activities=["Palolem Beach", "Veg lunch", "Sunset walk"]),
        DayPlan(day=2, title="Agonda", activities=["Agonda Beach", "Cabo de Rama Fort"]),
        DayPlan(day=3, title="Margao", activities=["Margao market", "Colva Beach"]),
    ],
    budget_per_person_inr=15000,
    preferences=["Vegetarian"],
    packing=["Sunscreen", "Light cotton clothes", "Power bank", "Flip-flops", "ID card"],
)


class FakePlanner:
    def __init__(self, plan: TripPlan = GOA, latency_s: float = 0.5) -> None:
        self._plan = plan
        self._latency_s = latency_s

    async def update(self, messages: Sequence[ChatMessage], current: TripPlan) -> TripPlan:
        await asyncio.sleep(self._latency_s)
        return self._plan
