import asyncio
from collections.abc import Sequence

from voice_gateway.ports.llm import ChatMessage
from voice_gateway.ports.planner import DayPlan, Itinerary, Latest, Trip, TripAsk
from voice_gateway.ports.search import SearchResult

GOA = Trip(
    destination="South Goa",
    num_days=2,
    travellers=4,
    budget_inr=10000,
    budget_scope="per_person_per_day",
    preferences=["Vegetarian"],
    day_budgets=[],
    spend_goal_inr=0,
)
_PLACES = {
    "Palolem": ["Palolem Beach", "Veg thali by the beach", "Sunset kayaking"],
    "Agonda": ["Agonda Beach", "Cabo de Rama Fort", "Agonda beach cafe"],
}


def itinerary(source: int = 0) -> Itinerary:
    days = [
        {
            "day": n,
            "area": area,
            "food_inr": 500,
            "local_travel_inr": 400,
            "activities": [
                {
                    "time": t,
                    "name": p,
                    "tip": "Go early",
                    "cost_inr": 300,
                    "cost_quoted": source > 0,
                    "source": source,
                }
                for t, p in zip(("Morning", "Afternoon", "Evening"), places, strict=True)
            ],
        }
        for n, (area, places) in enumerate(_PLACES.items(), start=1)
    ]
    return Itinerary.model_validate({"days": days, "packing": ["Sunscreen", "Power bank"]})


def hears(trip: Trip, latest: Latest = "nothing", amount: int = 0, change: str = "") -> TripAsk:
    return TripAsk(latest=latest, amount_inr=amount, trip=trip, change=change)


class FakePlanner:
    """Always hears the same trip. Pass `asks` to script what the caller wants turn by turn."""

    def __init__(self, latency_s: float = 0.5, asks: Sequence[TripAsk] = ()) -> None:
        self._latency_s = latency_s
        self._asks = list(asks)
        self.writes: list[tuple[Trip, list[DayPlan], list[str]]] = []

    async def understand(self, messages: Sequence[ChatMessage], trip: Trip) -> TripAsk:
        await asyncio.sleep(self._latency_s)
        return self._asks.pop(0) if self._asks else hears(GOA)

    async def write(
        self,
        trip: Trip,
        current: Sequence[DayPlan],
        changes: Sequence[str],
        facts: Sequence[SearchResult],
    ) -> Itinerary:
        self.writes.append((trip, list(current), list(changes)))
        await asyncio.sleep(self._latency_s)
        return itinerary(source=1 if facts else 0)
