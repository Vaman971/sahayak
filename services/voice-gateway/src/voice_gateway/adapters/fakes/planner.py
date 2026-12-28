import asyncio
from collections.abc import Sequence

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import Activity, DayPlan, TripPlan
from voice_gateway.ports.search import SearchResult


def goa(source: int = 0) -> TripPlan:
    def do(time: str, name: str, tip: str = "", cost: int = 0) -> Activity:
        return Activity.model_validate(
            {"time": time, "name": name, "tip": tip, "cost_inr": cost, "source": source}
        )

    return TripPlan(
        destination="South Goa",
        num_days=2,
        budget_inr=10000,
        budget_scope="per_person_per_day",
        preferences=["Vegetarian"],
        days=[
            DayPlan(
                day=1,
                area="Palolem",
                activities=[
                    do("Morning", "Palolem Beach", "Calm water, good for a first swim"),
                    do("Evening", "Sunset kayaking", "Book at the beach shacks", 500),
                ],
            ),
            DayPlan(
                day=2,
                area="Agonda",
                activities=[do("Morning", "Agonda Beach"), do("Afternoon", "Cabo de Rama Fort")],
            ),
        ],
        packing=["Sunscreen", "Light cotton clothes", "Power bank"],
    )


class FakePlanner:
    def __init__(self, latency_s: float = 0.5) -> None:
        self._latency_s = latency_s

    async def update(
        self, messages: Sequence[ChatMessage], current: TripPlan, facts: Sequence[SearchResult]
    ) -> TripPlan:
        await asyncio.sleep(self._latency_s)
        return goa(source=1 if facts else 0)
