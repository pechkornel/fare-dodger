"""Unit tests for the fixed-window attempt limiter."""

import pytest

from fare_dodger.live.ratelimit import AttemptLimiter


def test_limit_attempts_allowed_then_refused() -> None:
    lim = AttemptLimiter(limit=3, window_s=60.0)
    assert [lim.allow("a", float(i)) for i in range(3)] == [True, True, True]
    assert lim.allow("a", 10.0) is False


def test_refused_attempt_does_not_extend_or_count() -> None:
    lim = AttemptLimiter(limit=2, window_s=60.0)
    assert lim.allow("a", 0.0)
    assert lim.allow("a", 1.0)
    assert not lim.allow("a", 30.0)
    assert not lim.allow("a", 59.0)
    # The window started at 0.0 and ends at 60.0, refusals did not move it.
    assert lim.allow("a", 60.5)
    assert lim.allow("a", 61.0)
    assert not lim.allow("a", 62.0)


def test_keys_are_separate() -> None:
    lim = AttemptLimiter(limit=1, window_s=60.0)
    assert lim.allow("a", 0.0)
    assert not lim.allow("a", 1.0)
    assert lim.allow("b", 1.0)


def test_window_ends_exactly_at_start_plus_window() -> None:
    lim = AttemptLimiter(limit=1, window_s=60.0)
    assert lim.allow("a", 100.0)
    assert not lim.allow("a", 159.999)
    assert lim.allow("a", 160.0)


def test_memory_bound_drops_oldest_key() -> None:
    lim = AttemptLimiter(limit=1, window_s=60.0, max_keys=3)
    for i, key in enumerate("abcde"):
        assert lim.allow(key, i * 0.001)
    assert len(lim) == 3
    assert not lim.allow("e", 1.0)  # the newest key is still tracked


def test_expired_entries_are_pruned() -> None:
    lim = AttemptLimiter(limit=1, window_s=60.0)
    for i, key in enumerate("abc"):
        lim.allow(key, float(i))
    assert len(lim) == 3
    assert lim.allow("new", 1000.0)
    assert len(lim) == 1


@pytest.mark.parametrize(
    "limit, window_s, max_keys",
    [(0, 60.0, 4), (1, 0.0, 4), (1, -1.0, 4), (1, 60.0, 0)],
)
def test_constructor_rejects_bad_values(limit: int, window_s: float, max_keys: int) -> None:
    with pytest.raises(ValueError):
        AttemptLimiter(limit, window_s, max_keys)
