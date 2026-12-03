"""The real process adapter — `SubprocessRunner` and the `SubprocessHandle` it hands back.

`SubprocessHandle` keeps the `Popen` object and signals through it, never through `os.kill` on
the pid: `Popen.send_signal` does nothing once the child has been waited on, and it cannot hit
another process that has reused the pid. A signal goes to the child alone, whatever
`new_session` was, so it never reaches processes the caller did not start.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path

from kensai.ports.process_runner import Completed, CompletedBytes, Handle, ProcessRunner


class SubprocessHandle(Handle):
    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        super().__init__(process.pid)
        self._process = process

    def wait(self) -> int:
        return self._process.wait()

    def signal(self, sig: int) -> None:
        self._process.send_signal(sig)

    def alive(self) -> bool:
        return self._process.poll() is None


class SubprocessRunner(ProcessRunner):
    def run(self, argv: list[str], *, cwd: Path, env: Mapping[str, str], input: str) -> Completed:
        completed = self.run_bytes(argv, cwd=cwd, env=env, input=input)
        return Completed(
            exit_code=completed.exit_code,
            stdout=completed.stdout.decode("utf-8", errors="replace"),
            stderr=completed.stderr,
        )

    def run_bytes(
        self, argv: list[str], *, cwd: Path, env: Mapping[str, str], input: str
    ) -> CompletedBytes:
        result = subprocess.run(
            argv,
            cwd=cwd,
            env=dict(env),
            input=input.encode(),
            capture_output=True,
        )
        return CompletedBytes(
            exit_code=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr.decode("utf-8", errors="replace"),
        )

    def spawn(
        self,
        argv: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        log: Path,
        new_session: bool,
    ) -> Handle:
        # The parent's copy of the log closes once the child holds its own, and when Popen raises.
        with log.open("ab") as log_file:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=new_session,
            )
        return SubprocessHandle(process)
