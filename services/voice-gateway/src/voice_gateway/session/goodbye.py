"""The agent ends its last reply with a mark, which is never spoken or shown."""

from collections.abc import AsyncIterator, Callable

MARK = "[END]"


async def without_mark(tokens: AsyncIterator[str], found: Callable[[], None]) -> AsyncIterator[str]:
    """Passes the text on without the mark, even if the mark arrives in pieces."""
    buf = ""
    async for tok in tokens:
        buf += tok
        if MARK in buf:
            buf = buf.replace(MARK, "")
            found()
        held = next((n for n in range(len(MARK) - 1, 0, -1) if buf.endswith(MARK[:n])), 0)
        ready, buf = buf[: len(buf) - held], buf[len(buf) - held :]
        if ready:
            yield ready
    if buf:
        yield buf
