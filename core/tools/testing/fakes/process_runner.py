"""The fake of the process port's `Handle` — ended by the test with `finish(code)`.

The handle's is the only fake here, and `testing.contracts` holds the suite that keeps it equal
to the real one.
"""

from __future__ import annotations

import signal

from kensai.ports.process_runner import Handle


class FakeHandleMisuse(RuntimeError):
    """A test used the fake as no real handle allows: a wait before an end, or a second end."""


class FakeHandle(Handle):
    def __init__(self, pid: int) -> None:
        super().__init__(pid)
        self._code: int | None = None

    def finish(self, code: int) -> None:
        if self._code is not None:
            raise FakeHandleMisuse(f"finish({code}) on a fake that already ended with {self._code}")
        self._code = code

    def wait(self) -> int:
        if self._code is None:
            raise FakeHandleMisuse(
                "wait() on a fake that has not ended: finish(code) has not been called"
            )
        return self._code

    def signal(self, sig: int) -> None:
        if self._code is None and sig == signal.SIGKILL:
            self._code = -signal.SIGKILL

    def alive(self) -> bool:
        return self._code is None
