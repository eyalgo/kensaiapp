"""The fake of the clock port — a clock that only moves when it is told to sleep.

`FakeClock` never reads the machine's clock: the moment it was built at is its only source of
time, and `sleep` moves that moment forward and returns at once. `testing.contracts` holds the
suite that keeps it equal to the real adapter.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from kensai.ports.clock import Clock


class FakeClock(Clock):
    def __init__(self, start: datetime) -> None:
        if start.utcoffset() != timedelta(0):
            raise ValueError(f"start must carry a time zone at UTC offset zero, got {start!r}")
        self._now = start

    def now(self) -> datetime:
        return self._now

    def sleep(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError(f"sleep() takes a non-negative number of seconds, got {seconds!r}")
        self._now += timedelta(seconds=seconds)
