"""Layer 1 tests of the fake handle — the fake is the subject and touches nothing real."""

from __future__ import annotations

import signal

import pytest

from kensai.ports.process_runner import Handle
from testing.fakes.process_runner import FakeHandle, FakeHandleMisuse


def test_finish_ends_the_fake_without_a_wait():
    handle = FakeHandle(4242)
    handle.finish(3)
    assert handle.pid == 4242
    assert handle.alive() is False
    assert handle.wait() == 3


def test_fake_is_a_handle():
    assert isinstance(FakeHandle(4242), Handle)


def test_wait_before_finish_raises_at_once_naming_finish():
    with pytest.raises(FakeHandleMisuse, match=r"finish\(code\)"):
        FakeHandle(4242).wait()


def test_second_finish_raises_and_keeps_the_first_code():
    handle = FakeHandle(4242)
    handle.finish(3)
    with pytest.raises(FakeHandleMisuse):
        handle.finish(5)
    assert handle.wait() == 3


def test_finish_after_sigkill_raises_and_keeps_minus_nine():
    handle = FakeHandle(4242)
    handle.signal(signal.SIGKILL)
    with pytest.raises(FakeHandleMisuse):
        handle.finish(0)
    assert handle.wait() == -9


def test_a_catchable_signal_leaves_the_fake_live():
    handle = FakeHandle(4242)
    handle.signal(signal.SIGTERM)
    assert handle.alive() is True
    handle.finish(0)
    assert handle.alive() is False
    assert handle.wait() == 0
