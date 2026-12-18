"""The process plumbing the git adapter runs every operation through.

`GitProcess` is handed the `ProcessRunner` it runs through, the path of the git program and the
environment git runs with, and finds nothing on the host itself. `CommandLineGit` takes it as a base
class, so its operations and the process they start are in two files that each have one job.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from kensai.ports.git import GitError
from kensai.ports.process_runner import Completed, CompletedBytes, ProcessRunner


def _raise_on_failure(completed: Completed | CompletedBytes) -> None:
    if completed.exit_code != 0:
        raise GitError(completed.exit_code, completed.stderr)


class GitProcess:
    def __init__(self, *, runner: ProcessRunner, program: Path, env: Mapping[str, str]) -> None:
        self._runner = runner
        self._program = program
        self._env = dict(env)

    def _run(
        self, repo: Path, arguments: list[str], *, input: str = "", index_file: Path | None = None
    ) -> Completed:
        completed = self._completed(repo, arguments, input=input, index_file=index_file)
        _raise_on_failure(completed)
        return completed

    def _run_bytes(
        self, repo: Path, arguments: list[str], *, input: str = "", index_file: Path | None = None
    ) -> CompletedBytes:
        completed = self._completed_bytes(repo, arguments, input=input, index_file=index_file)
        _raise_on_failure(completed)
        return completed

    def _completed_bytes(
        self, repo: Path, arguments: list[str], *, input: str = "", index_file: Path | None = None
    ) -> CompletedBytes:
        """The finished run, standard output as bytes, whatever its exit status."""
        argv = [str(self._program), *arguments]
        env = self._environment(index_file)
        return self._runner.run_bytes(argv, cwd=repo, env=env, input=input)

    def _completed(
        self, repo: Path, arguments: list[str], *, input: str = "", index_file: Path | None = None
    ) -> Completed:
        """The finished run, whatever its exit status."""
        argv = [str(self._program), *arguments]
        env = self._environment(index_file)
        return self._runner.run(argv, cwd=repo, env=env, input=input)

    def _completed_from_own_folder(self, repo: Path, arguments: list[str]) -> Completed:
        """The finished `git -C <repo>` run, whatever its exit status, started in this process's
        own folder, so a folder git cannot use is git's own failure and never the runner's
        `OSError`."""
        argv = [str(self._program), "-C", str(repo), *arguments]
        return self._runner.run(argv, cwd=Path(), env=self._environment(None), input="")

    def _environment(self, index_file: Path | None) -> dict[str, str]:
        """A copy of the adapter's environment, naming `index_file` as git's index when given."""
        env = dict(self._env)
        if index_file is not None:
            env["GIT_INDEX_FILE"] = str(index_file.absolute())
        return env
