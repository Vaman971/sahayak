from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class SearchResult:
    title: str
    url: str
    content: str


class SearchPort(Protocol):
    async def search(self, query: str) -> list[SearchResult]: ...
