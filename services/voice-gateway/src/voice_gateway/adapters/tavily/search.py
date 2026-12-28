import httpx

from voice_gateway.ports.search import SearchResult

MAX_CHARS = 900  # per result: enough for timings and fees, small enough for the prompt
MAX_CACHED = 256


class TavilySearch:
    """Web search, Without a key it uses tavily's rate-limited keyless mode."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str | None = None,
        base_url: str = "https://api.tavily.com",
    ) -> None:
        self._http = http
        self._url = f"{base_url}/search"
        self._header = (
            {"Authorization": f"Bearer {api_key}"}
            if api_key
            else {"X-Tavily-Access-Mode": "Keyless"}
        )
        self._cache: dict[str, list[SearchResult]] = {}

    async def search(self, query: str) -> list[SearchResult]:
        if query in self._cache:
            return self._cache[query]
        body = {"query": query, "search_depth": "basic", "max_results": 4}
        r = await self._http.post(self._url, json=body, headers=self._header)
        if r.status_code != 200:
            raise RuntimeError(f"ravily {r.status_code}: {r.text[:200]}")

        results = [
            SearchResult(x["title"], x["url"], x["content"][:MAX_CHARS])
            for x in r.json()["results"]
            if x["url"].startswith(("https://", "http://"))
        ]

        if len(self._cache) >= MAX_CACHED:
            self._cache.pop(next(iter(self._cache)))  # drop th oldest
        self._cache[query] = results
        return results
