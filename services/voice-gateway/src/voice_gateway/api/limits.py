import time
from collections import defaultdict, deque

HOUR = 3600.0
DAY = 24 * HOUR


class CallGate:
    """Protects the API credits of a public demo. In memory, so it needs a single process."""

    def __init__(self, max_live: int, per_ip_hour: int, per_day: int) -> None:
        self._max_live = max_live  # 0 = no limit, for all three
        self._per_ip_hour = per_ip_hour
        self._per_day = per_day
        self._live = 0
        self._day: deque[float] = deque()
        self._ips: defaultdict[str, deque[float]] = defaultdict(deque)

    def enter(self, ip: str, now: float | None = None) -> str | None:
        """Returns None if the call may start, else a message for the caller."""
        now = time.monotonic() if now is None else now
        self._forget(self._day, now - DAY)
        for key in list(self._ips):
            self._forget(self._ips[key], now - HOUR)
            if not self._ips[key]:
                del self._ips[key]

        if self._max_live and self._live >= self._max_live:
            return "All lines are busy. Please try again in a minute."

        if self._per_ip_hour and len(self._ips.get(ip, ())) >= self._per_ip_hour:
            return "You have reached the hourly limit for this demo. Please come back later."
        if self._per_day and len(self._day) >= self._per_day:
            return "The demo has used its calls for today. Please come back tomorrow."

        self._live += 1
        self._day.append(now)
        self._ips[ip].append(now)
        return None

    def leave(self) -> None:
        self._live -= 1

    @staticmethod
    def _forget(times: deque[float], before: float) -> None:
        while times and times[0] < before:
            times.popleft()
