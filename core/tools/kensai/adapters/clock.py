"""The real clock — reads the machine's wall clock and waits on it.

This is the one module under `kensai/` that imports `time` or calls `datetime.now`; everything
else is handed a `Clock`.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from kensai.ports.clock import Clock

__all__ = ["SystemClock"]


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def sleep(self, seconds: float) -> None:
        # Checked here rather than left to `time.sleep`'s own refusal, so the port's contract
        # holds by construction and reads the same as the fake's.
        if seconds < 0:
            raise ValueError(f"sleep() takes a non-negative number of seconds, got {seconds!r}")
        time.sleep(seconds)
