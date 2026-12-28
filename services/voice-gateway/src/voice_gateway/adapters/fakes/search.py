from voice_gateway.ports.search import SearchResult


class FakeSearch:
    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, query: str) -> list[SearchResult]:
        self.queries.append(query)
        return [SearchResult("South Goa guide", "https://example.com/goa", "Fort entry is free.")]
