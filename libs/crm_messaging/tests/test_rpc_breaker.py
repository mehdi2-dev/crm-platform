"""Devre kesici: art arda hatada açılır, süre dolunca tek deneme (half-open)."""

from __future__ import annotations

from crm_messaging.rpc import CircuitBreaker


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_opens_after_threshold_and_half_opens_after_timeout():
    clock = Clock()
    breaker = CircuitBreaker(failure_threshold=3, open_seconds=30, clock=clock)
    for _ in range(2):
        breaker.failure()
    assert breaker.allow()
    breaker.failure()
    assert not breaker.allow()

    clock.now = 31
    assert breaker.allow()  # half-open deneme
    breaker.failure()  # deneme de başarısız → hemen tekrar açılır
    assert not breaker.allow()

    clock.now = 62
    assert breaker.allow()
    breaker.success()
    breaker.failure()
    assert breaker.allow()  # sayaç sıfırlandı
