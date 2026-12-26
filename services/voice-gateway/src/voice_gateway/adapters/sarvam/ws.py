import asyncio

from websockets.asyncio.client import ClientConnection, connect

_closing: set[asyncio.Task[None]] = set()


async def open_ws(url: str, api_key: str) -> ClientConnection:
    return await connect(
        url,
        additional_headers={"Api-Subscription-Key": api_key},
        open_timeout=5,
        close_timeout=1,
        max_size=None,
    )


def close_soon(ws: ClientConnection) -> None:
    """Close in the background: a turn must never wait for a goodbye handshake."""
    task = asyncio.create_task(ws.close())
    _closing.add(task)  # string reference, or the task may be garbage collected
    task.add_done_callback(_closing.discard)


async def stop(*tasks: asyncio.Task[None]) -> None:
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
