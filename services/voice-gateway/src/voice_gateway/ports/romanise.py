from typing import Protocol


class RomaniserPort(Protocol):
    """Writes Indian-script text in English letters, by sound. It never translates."""

    async def romanise(self, text: str) -> str: ...
