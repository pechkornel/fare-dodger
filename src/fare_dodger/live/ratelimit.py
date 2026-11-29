"""A small in-memory fixed-window attempt limiter, with a bound on tracked keys."""


class AttemptLimiter:
    """Fixed-window attempt counter per key, in memory, with at most ``max_keys`` keys."""

    def __init__(self, limit: int, window_s: float, max_keys: int = 4096) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_s <= 0:
            raise ValueError("window_s must be positive")
        if max_keys < 1:
            raise ValueError("max_keys must be at least 1")
        self._limit = limit
        self._window_s = window_s
        self._max_keys = max_keys
        # key -> (window start, count). A key is (re)inserted only when its window
        # starts, so dict order is window-start order (the clock is monotonic).
        self._state: dict[str, tuple[float, int]] = {}

    def allow(self, key: str, now: float) -> bool:
        """Count an attempt for ``key``; return False when it is over the limit.

        A refused attempt is not counted and does not move the window.
        """
        entry = self._state.get(key)
        if entry is not None:
            start, count = entry
            if now - start < self._window_s:
                if count >= self._limit:
                    return False
                self._state[key] = (start, count + 1)
                return True
            del self._state[key]
        self._prune(now)
        if len(self._state) >= self._max_keys:
            del self._state[next(iter(self._state))]
        self._state[key] = (now, 1)
        return True

    def _prune(self, now: float) -> None:
        """Drop expired entries from the front (oldest windows first)."""
        while self._state:
            oldest = next(iter(self._state))
            if now - self._state[oldest][0] < self._window_s:
                break
            del self._state[oldest]

    def __len__(self) -> int:
        return len(self._state)
