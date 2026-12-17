from __future__ import annotations

import threading
from typing import Any

from app import ratelimit
from app.ratelimit import SlidingWindowLimiter


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_allows_until_limit_then_blocks() -> None:
    limiter = SlidingWindowLimiter()
    assert limiter.check("k", 3) == (True, 0)
    assert limiter.check("k", 3) == (True, 0)
    assert limiter.check("k", 3) == (True, 0)
    allowed, retry_after = limiter.check("k", 3)
    assert allowed is False
    assert 1 <= retry_after <= 60


def test_zero_or_negative_limit_disables() -> None:
    limiter = SlidingWindowLimiter()
    for _ in range(100):
        assert limiter.check("k", 0) == (True, 0)
        assert limiter.check("k", -5) == (True, 0)


def test_keys_are_independent() -> None:
    limiter = SlidingWindowLimiter()
    assert limiter.check("a", 1) == (True, 0)
    assert limiter.check("a", 1)[0] is False
    assert limiter.check("b", 1) == (True, 0)


def test_window_slides(monkeypatch: Any) -> None:
    clock = FakeClock()
    monkeypatch.setattr(ratelimit.time, "monotonic", clock)
    limiter = SlidingWindowLimiter()
    assert limiter.check("k", 2, window_seconds=60) == (True, 0)
    clock.advance(30)
    assert limiter.check("k", 2, window_seconds=60) == (True, 0)
    clock.advance(10)
    allowed, retry_after = limiter.check("k", 2, window_seconds=60)
    assert allowed is False
    assert retry_after == 20

    clock.advance(20)  # first hit expires at t=60
    assert limiter.check("k", 2, window_seconds=60) == (True, 0)
    allowed, retry_after = limiter.check("k", 2, window_seconds=60)
    assert allowed is False
    assert retry_after == 30  # oldest remaining hit is at t=30

    clock.advance(30)  # hit at t=30 expires at t=90
    assert limiter.check("k", 2, window_seconds=60) == (True, 0)


def test_reset_clears_state() -> None:
    limiter = SlidingWindowLimiter()
    assert limiter.check("k", 1) == (True, 0)
    assert limiter.check("k", 1)[0] is False
    limiter.reset()
    assert limiter.check("k", 1) == (True, 0)


def test_evicts_stale_keys_when_store_grows() -> None:
    clock = FakeClock()
    original = ratelimit.time.monotonic
    ratelimit.time.monotonic = clock  # type: ignore[assignment]
    try:
        limiter = SlidingWindowLimiter()
        for i in range(4097):
            limiter.check(f"key-{i}", 1)
            clock.advance(0.001)
        # Advance past the window and trigger another check to evict stale keys.
        clock.advance(120)
        limiter.check("fresh", 1)
        assert "fresh" in limiter._hits
        # Old keys are evicted, so the store stays bounded rather than growing forever.
        assert len(limiter._hits) < 4097
    finally:
        ratelimit.time.monotonic = original  # type: ignore[assignment]


def test_is_thread_safe() -> None:
    limiter = SlidingWindowLimiter()
    allowed_count = 0
    lock = threading.Lock()

    def worker() -> None:
        nonlocal allowed_count
        for _ in range(20):
            allowed, _ = limiter.check("shared", 50)
            if allowed:
                with lock:
                    allowed_count += 1

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert allowed_count == 50
