import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace

from sahayak_core.logging import get_logger

from voice_gateway.languages import has_indic
from voice_gateway.ports.client import AgentText, Notice, UserTranscript
from voice_gateway.ports.romanise import RomaniserPort

log = get_logger()

TIMEOUT_S = 1.5


class Captions:
    """Shows the chat in English letters. Runs beside the speech, so the voice never waits."""

    def __init__(
        self, romaniser: RomaniserPort, publish: Callable[[Notice], Awaitable[None]]
    ) -> None:
        self._romaniser = romaniser
        self._publish = publish
        self._queue: asyncio.Queue[tuple[UserTranscript | AgentText, asyncio.Task[str]]] = (
            asyncio.Queue()
        )
        self._cancelled: set[int] = set()

    def add(self, line: UserTranscript | AgentText) -> None:
        # Convert at once and in parallel; run() shows the lines in the order they were said.
        self._queue.put_nowait((line, asyncio.create_task(self._convert(line.text))))

    def cancel(self, turn_id: int) -> None:
        """The caller interrupted: agent lines not shown yet were never spoken."""
        self._cancelled.add(turn_id)

    async def run(self) -> None:
        while True:
            line, converted = await self._queue.get()
            text = await converted
            if isinstance(line, AgentText) and line.turn_id in self._cancelled:
                continue
            await self._publish(replace(line, text=text))

    async def _convert(self, text: str) -> str:
        if not has_indic(text):
            return text
        try:
            async with asyncio.timeout(TIMEOUT_S):
                return await self._romaniser.romanise(text)
        except Exception as e:  # the original script is better than an empty bubble
            log.warning("captions.kept_original", error=repr(e))
            return text
