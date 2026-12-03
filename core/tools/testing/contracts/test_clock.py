"""The `Clock` contract, stated once against the port and run under the real adapter and the fake.

`ClockContract` is a plain class whose name does not start with `Test`, so pytest does not
collect it; it holds the tests and two hooks that raise `NotImplementedError`. It is not
`abc.ABC` on purpose: pytest leaves a subclass that misses an abstract method uncollected without
a word, so a subclass written without its hooks would pass, where the plain base fails it.

The module-level tests of the port's shape come first: their subject is the `Clock` class, not a
clock's behaviour, so they run once and say nothing about either clock. No test here asks the real
adapter to sleep a positive number of seconds, and none sets a time limit of its own.
"""

from __future__ import annotations

import inspect
import sys
import typing
from abc import ABC
from datetime import datetime, timedelta, timezone

import pytest

from kensai.adapters.clock import SystemClock
from kensai.ports.clock import Clock
from testing.fakes.clock import FakeClock


def test_clock_is_a_plain_class():
    assert type(Clock) is type
    assert typing.Protocol not in Clock.__mro__
    assert ABC not in Clock.__mro__


def test_clock_public_methods_are_now_and_sleep():
    functions = inspect.getmembers(Clock, inspect.isfunction)
    public = {name for name, _ in functions if not name.startswith("_")}
    assert public == {"now", "sleep"}


def test_clock_methods_raise_not_implemented():
    clock = Clock()
    with pytest.raises(NotImplementedError):
        clock.now()
    with pytest.raises(NotImplementedError):
        clock.sleep(0)


def test_clock_is_the_modules_only_public_class():
    module = sys.modules[Clock.__module__]
    classes = {name: value for name, value in vars(module).items() if inspect.isclass(value)}
    own_public_classes = {
        name
        for name, value in classes.items()
        if value.__module__ == module.__name__ and not name.startswith("_")
    }
    assert own_public_classes == {"Clock"}


START = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


class ClockContract:
    """The behaviour every `Clock` has. A subclass says which clock to build; its sleep length."""

    def build(self) -> Clock:
        """Return the clock under test."""
        raise NotImplementedError

    def sleep_length(self) -> float:
        """Return the seconds the sleep case sleeps."""
        raise NotImplementedError

    def test_now_is_aware_utc(self):
        moment = self.build().now()
        assert isinstance(moment, datetime)
        assert moment.utcoffset() == timedelta(0)

    def test_now_does_not_go_backwards(self):
        clock = self.build()
        first = clock.now()
        second = clock.now()
        assert second - first >= timedelta(0)

    def test_sleep_returns_none_and_time_moves_at_least_the_length(self):
        clock = self.build()
        length = self.sleep_length()
        before = clock.now()
        returned = clock.sleep(length)
        assert returned is None
        assert clock.now() - before >= timedelta(seconds=length)

    @pytest.mark.parametrize("kind", [int, float], ids=["int", "float"])
    def test_sleep_takes_an_int_or_a_float(self, kind):
        clock = self.build()
        length = kind(self.sleep_length())
        before = clock.now()
        assert clock.sleep(length) is None
        assert clock.now() - before >= timedelta(seconds=length)

    @pytest.mark.parametrize("seconds", [-1, -0.5])
    def test_negative_sleep_raises_value_error(self, seconds):
        with pytest.raises(ValueError):
            self.build().sleep(seconds)


class TestSystemClock(ClockContract):
    def build(self) -> Clock:
        return SystemClock()

    def sleep_length(self) -> float:
        return 0

    def test_system_clock_derives_from_the_port(self):
        assert issubclass(SystemClock, Clock)

    def test_now_falls_between_two_machine_readings(self):
        earlier = datetime.now(timezone.utc)
        reading = self.build().now()
        later = datetime.now(timezone.utc)
        assert earlier <= reading <= later


class TestFakeClock(ClockContract):
    def build(self) -> Clock:
        return FakeClock(START)

    def sleep_length(self) -> float:
        return 1800

    def test_fake_derives_from_the_port(self):
        assert issubclass(FakeClock, Clock)

    @pytest.mark.parametrize(
        "start",
        [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=2)))],
        ids=["no-time-zone", "plus-two-hours"],
    )
    def test_fake_refuses_a_start_with_no_time_zone_or_a_nonzero_offset(self, start):
        with pytest.raises(ValueError):
            FakeClock(start)

    def test_fake_now_is_the_start_whatever_real_time_passes(self):
        first = FakeClock(START)
        second = FakeClock(START)
        assert first.now() == START
        assert second.now() == START

    def test_fake_sleep_advances_exactly(self):
        clock = FakeClock(START)
        assert clock.sleep(1.5) is None
        assert clock.now() == START + timedelta(seconds=1.5)
        assert clock.sleep(2) is None
        assert clock.now() == START + timedelta(seconds=3.5)

    def test_fake_negative_sleep_leaves_now_unchanged(self):
        clock = FakeClock(START)
        with pytest.raises(ValueError):
            clock.sleep(-1)
        assert clock.now() == START

    def test_fake_public_methods_are_exactly_now_and_sleep(self):
        functions = inspect.getmembers(FakeClock, inspect.isfunction)
        public = {name for name, _ in functions if not name.startswith("_")}
        assert public == {"now", "sleep"}
