"""The real notification adapter — `CommandLineNotifier` sends one message by running one program.

It is handed the `ProcessRunner` it runs through, the path of the program, the directory the program
runs in and the environment it runs with, and finds nothing on the host itself: no `PATH` lookup,
no read of its own process's environment, and no process except through the runner. The message is
one element of `argv`, never split and never read by a shell.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from kensai.ports.notifier import Notifier
from kensai.ports.process_runner import ProcessRunner

__all__ = ["CommandLineNotifier"]


class CommandLineNotifier(Notifier):
    def __init__(
        self, *, runner: ProcessRunner, program: Path, cwd: Path, env: Mapping[str, str]
    ) -> None:
        self._runner = runner
        self._program = program
        self._cwd = cwd
        self._env = dict(env)

    def send(self, message: str) -> bool:
        argv = [str(self._program), message]
        try:
            completed = self._runner.run(argv, cwd=self._cwd, env=dict(self._env), input="")
        except OSError:
            return False
        return completed.exit_code == 0
