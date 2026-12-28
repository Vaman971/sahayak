from collections.abc import AsyncIterator
from typing import Protocol


class TTSPort(Protocol):
    """Text chunks in, PCM16 16Khz mono audio out, both streaming.

    `language` is the caller's. The script of the text wins if the two disagree.
    """

    def synthesize(
        self, text: AsyncIterator[str], language: str = "hi-IN"
    ) -> AsyncIterator[bytes]: ...
