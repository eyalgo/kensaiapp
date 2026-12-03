"""The `Handle` contract, stated once against the port and run under a real child and the fake.

`HandleContract` is a plain class whose name does not start with `Test`, so pytest does not
collect it; it holds the tests and two hooks that raise `NotImplementedError`. It is not
`abc.ABC` on purpose: pytest leaves a subclass that misses an abstract method uncollected without
a word, so a subclass written without its hooks would pass, where the plain base fails it.
"""

from __future__ import annotations

import os
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports.process_runner import Handle
from testing.fakes.process_runner import FakeHandle


class HandleContract:
    """The behaviour every `Handle` has. A subclass says how to start one and how to end it."""

    directory: Path
    started: list[Handle]

    def start(self) -> Handle:
        """Return a live handle."""
        raise NotImplementedError

    def end(self, handle: Handle, code: int) -> None:
        """Make `handle` end with `code`."""
        raise NotImplementedError

    @pytest.fixture(autouse=True)
    def _own_the_handles(self, tmp_path: Path) -> Iterator[None]:
        """Every handle a test started has ended, and been waited on, before the test finishes."""
        self.directory = tmp_path
        self.started = []
        yield
        for handle in self.started:
            if handle.alive():
                handle.signal(signal.SIGKILL)
        for handle in self.started:
            handle.wait()

    def begin(self) -> Handle:
        handle = self.start()
        self.started.append(handle)
        return handle

    def test_pid_is_positive_and_stable(self):
        handle = self.begin()
        before = handle.pid
        self.end(handle, 0)
        handle.wait()
        assert before > 0
        assert handle.pid == before

    def test_alive_before_end(self):
        assert self.begin().alive() is True

    @pytest.mark.parametrize("code", [0, 3])
    def test_wait_returns_the_end_code_every_call(self, code):
        handle = self.begin()
        self.end(handle, code)
        assert handle.wait() == code
        assert handle.wait() == code
        assert handle.alive() is False

    def test_signal_after_wait_changes_nothing(self):
        handle = self.begin()
        self.end(handle, 3)
        handle.wait()
        handle.signal(signal.SIGTERM)
        assert handle.wait() == 3

    def test_sigkill_ends_a_live_handle(self):
        handle = self.begin()
        handle.signal(signal.SIGKILL)
        assert handle.wait() == -signal.SIGKILL
        assert handle.alive() is False


FAKE_PID = 4242

# The child opens a named pipe for reading, reads the code the test writes into it and exits with
# it. Both opens block until the other side arrives, so the hand-over is an event and never a wait
# on a clock; standard input is closed by `spawn`, so it cannot carry the code.
CHILD_EXITS_WITH_THE_CODE_FROM_THE_PIPE = "import sys; sys.exit(int(open(sys.argv[1]).read()))"


class TestSubprocessHandle(HandleContract):
    def start(self) -> Handle:
        pipe = self.directory / "end-code.pipe"
        os.mkfifo(pipe)
        return SubprocessRunner().spawn(
            [sys.executable, "-c", CHILD_EXITS_WITH_THE_CODE_FROM_THE_PIPE, str(pipe)],
            cwd=self.directory,
            env={},
            log=self.directory / "child.log",
            new_session=False,
        )

    def end(self, handle: Handle, code: int) -> None:
        with open(self.directory / "end-code.pipe", "w") as pipe:
            pipe.write(str(code))


class TestFakeHandle(HandleContract):
    def start(self) -> Handle:
        return FakeHandle(FAKE_PID)

    def end(self, handle: Handle, code: int) -> None:
        assert isinstance(handle, FakeHandle)
        handle.finish(code)
