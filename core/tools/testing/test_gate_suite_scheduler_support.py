"""Gate fixtures: test_gate_suite_scheduler_support."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from unittest.mock import call


class IssuedOneAtATime(AssertionError):
    """Nothing the scheduler runs or waits for can make progress any more: a wait for something
    only a later issue could bring. An `AssertionError`, which no `except` of the gate tool names,
    so it reaches the test however the run unwinds."""

class _ScheduledCall:
    """The handle of one submitted call."""

    def __init__(self, scheduler: "MatrixScheduler", run: Callable[[], object]) -> None:
        self._scheduler, self._run = scheduler, run
        self._value: object = None
        self._error: BaseException | None = None
        self.done = False

    def execute(self) -> None:
        try:
            self._value = self._run()
        except BaseException as error:  # kept for `result()`, as the real pool's handle keeps it
            self._error = error

    def result(self):
        with self._scheduler.changed:
            self._scheduler.park(lambda: self.done)
        if self._error is not None:
            raise self._error
        return self._value

class _ScheduledPool:
    def __init__(self, scheduler: "MatrixScheduler", workers: int) -> None:
        self._scheduler, self._workers = scheduler, workers
        self._queued: deque[_ScheduledCall] = deque()
        self._threads: list[threading.Thread] = []

    def __enter__(self) -> "_ScheduledPool":
        with self._scheduler.changed:
            self._scheduler.caller = threading.get_ident()
        return self

    def submit(self, call, /, *args, **kwargs) -> _ScheduledCall:
        work = _ScheduledCall(self._scheduler, lambda: call(*args, **kwargs))
        with self._scheduler.changed:
            self._queued.append(work)
            self._start_queued()
        return work

    def _start_queued(self) -> None:
        """Called with the scheduler's condition held: a queued call with a free worker is started
        at once, so none is ever left waiting for one."""
        while self._queued and self._scheduler.running < self._workers:
            self._scheduler.running += 1
            thread = threading.Thread(target=self._work, args=(self._queued.popleft(),))
            self._threads.append(thread)
            thread.start()
        self._scheduler.changed.notify_all()

    def _work(self, work: _ScheduledCall) -> None:
        work.execute()
        with self._scheduler.changed:
            work.done = True
            self._scheduler.running -= 1
            self._start_queued()

    def _all_ended(self) -> bool:
        return not self._queued and not self._scheduler.running

    def __exit__(self, *raised) -> None:
        try:
            with self._scheduler.changed:
                try:
                    self._scheduler.park(self._all_ended)
                finally:
                    # A broken scheduler still lets every call end, since each of its waits raises.
                    while not self._all_ended():
                        self._scheduler.changed.wait()
        finally:
            for thread in self._threads:
                thread.join()
            self._scheduler.caller = None

class _ScheduledGate:
    """`wait()` returns once `parties` callers are waiting; the gate then serves the next ones."""

    def __init__(self, scheduler: "MatrixScheduler", parties: int) -> None:
        self._scheduler, self._parties = scheduler, parties
        self._arrived = self._openings = 0

    def wait(self) -> None:
        with self._scheduler.changed:
            opening = self._openings
            self._arrived += 1
            if self._arrived == self._parties:
                self._arrived = 0
                self._openings += 1
                self._scheduler.changed.notify_all()
            self._scheduler.park(lambda: self._openings != opening)

class _ScheduledSignal:
    def __init__(self, scheduler: "MatrixScheduler") -> None:
        self._scheduler = scheduler
        self._set = False

    def set(self) -> None:
        with self._scheduler.changed:
            self._set = True
            self._scheduler.changed.notify_all()

    def wait(self) -> None:
        with self._scheduler.changed:
            self._scheduler.park(lambda: self._set)

class MatrixScheduler:
    """The fake of `gate_suite.ThreadPools`: real worker threads, at most `workers` at once (one,
    when `one_at_a_time`), and the gates and signals the matrix fakes wait on.

    Its parked waits are a handle's `result()`, leaving a pool, a gate's `wait()` and a signal's
    `wait()`. Only a call it runs, or the caller of an open pool, can end one of them, so it knows
    without a clock when nothing can make progress: no running call is unparked, no pool is open
    with its caller unparked and no parked wait is satisfied. Every parked wait, and every wait
    entered later, then raises `IssuedOneAtATime`. A tool that issues outside the pool it was
    handed is refused the same way. One pool at a time, as the gate tool uses it."""

    def __init__(self, *, one_at_a_time: bool = False) -> None:
        self.one_at_a_time = one_at_a_time
        self.changed = threading.Condition()
        self.caller: int | None = None
        self.running = 0
        self._parked: dict[int, Callable[[], bool]] = {}
        self._broken = False

    def pool(self, workers: int) -> _ScheduledPool:
        return _ScheduledPool(self, 1 if self.one_at_a_time else workers)

    def gate(self, parties: int) -> _ScheduledGate:
        return _ScheduledGate(self, parties)

    def signal(self) -> _ScheduledSignal:
        return _ScheduledSignal(self)

    def park(self, satisfied: Callable[[], bool]) -> None:
        """Wait, with `changed` held, until `satisfied()`. Every waiter looks for a stall before its
        first wait and on each wake: a call that ends can leave everyone else stuck."""
        me = threading.get_ident()
        self._parked[me] = satisfied
        self.changed.notify_all()
        try:
            while True:
                if not self._broken and not satisfied() and not self._progress_possible():
                    self._broken = True
                    self.changed.notify_all()
                if self._broken:
                    raise IssuedOneAtATime(
                        "no call can make progress: a wait is for something no running thread "
                        "can bring")
                if satisfied():
                    return
                self.changed.wait()
        finally:
            del self._parked[me]
            self.changed.notify_all()

    def _progress_possible(self) -> bool:
        # A waiter whose condition already holds has only to wake.
        if any(satisfied() for satisfied in self._parked.values()):
            return True
        caller_parked = self.caller in self._parked
        # An open pool's caller can still submit while it is not parked.
        if self.caller is not None and not caller_parked:
            return True
        parked_calls = len(self._parked) - (1 if caller_parked else 0)
        return self.running > parked_calls
