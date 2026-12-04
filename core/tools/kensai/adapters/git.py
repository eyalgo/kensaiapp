"""The real git adapter — `CommandLineGit` turns each `Git` operation into one runner call.

It is handed the `ProcessRunner` it runs through, the path of the git program and the environment
git runs with, and finds nothing on the host itself: no `PATH` lookup, no read of its own process's
environment, and no process except through the runner. Every value a caller passes is one element
of `argv`, never split and never read by a shell.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from kensai.ports.git import Git, GitError, TreeEntry
from kensai.ports.process_runner import Completed, CompletedBytes, ProcessRunner


# The entry kinds a whole-tree listing keeps: a file or link, and a submodule's pinned commit.
_LISTED_KINDS = frozenset({"blob", "commit"})


def _refuse_leading_dash(value: str) -> None:
    """Refuse a value git would read as an option, before any process starts."""
    if value.startswith("-"):
        raise ValueError(f"a value starting with '-' would be read by git as an option: {value!r}")


def _nul_records(output: str) -> list[str]:
    """The records of an output git ended each one of with a NUL byte (`-z`)."""
    return output.removesuffix("\0").split("\0") if output else []


def _listed_paths(output: str) -> list[tuple[list[str], str]]:
    """Each record of a `-z` listing as the fields before its first tab, and the path after it.

    Only the first tab separates: a path may itself hold a tab or a space.
    """
    split_records = (record.split("\t", 1) for record in _nul_records(output))
    return [(fields.split(" "), path) for fields, path in split_records]


def _raise_on_failure(completed: Completed | CompletedBytes) -> None:
    if completed.exit_code != 0:
        raise GitError(completed.exit_code, completed.stderr)


class CommandLineGit(Git):
    def __init__(self, *, runner: ProcessRunner, program: Path, env: Mapping[str, str]) -> None:
        self._runner = runner
        self._program = program
        self._env = dict(env)

    def head(self, repo: Path) -> str:
        completed = self._run(repo, ["rev-parse", "--verify", "HEAD"])
        return completed.stdout.removesuffix("\n")

    def rev_parse(self, repo: Path, revision: str) -> str:
        _refuse_leading_dash(revision)
        completed = self._run(repo, ["rev-parse", "--verify", revision])
        return completed.stdout.removesuffix("\n")

    def log(self, repo: Path, revisions: str, *, format: str) -> list[str]:
        _refuse_leading_dash(revisions)
        # A `log.showSignature` setting would print a signed commit's verification text into the
        # output beside `format`'s, so the display is switched off whatever the machine's settings.
        completed = self._run(
            repo,
            ["log", "-z", "--no-show-signature", f"--format=tformat:{format}", revisions, "--"],
        )
        return _nul_records(completed.stdout)

    def commit(self, repo: Path, message: str) -> None:
        self._run(repo, ["commit", "--file=-", "--cleanup=verbatim"], input=message)

    def worktree_add(self, repo: Path, path: Path, *, branch: str, start: str) -> None:
        _refuse_leading_dash(branch)
        _refuse_leading_dash(start)
        self._run(repo, ["worktree", "add", "-b", branch, str(path), start])

    def staged_entries(self, repo: Path, *, under: Sequence[str]) -> dict[str, TreeEntry]:
        listing = self._list(repo, ["ls-files", "--stage", "-z"], under)
        return {
            path: TreeEntry(mode, object_id)
            for (mode, object_id, stage), path in listing
            if stage == "0"
        }

    def tree_entries(
        self, repo: Path, revision: str, *, under: Sequence[str]
    ) -> dict[str, TreeEntry]:
        _refuse_leading_dash(revision)
        listing = self._list(repo, ["ls-tree", "-r", "-z", revision], under)
        return {
            path: TreeEntry(mode, object_id)
            for (mode, kind, object_id), path in listing
            if kind == "blob"
        }

    def blob_text(self, repo: Path, object_id: str) -> str:
        _refuse_leading_dash(object_id)
        return self._run(repo, ["cat-file", "blob", object_id]).stdout

    def top_level(self, repo: Path) -> Path:
        completed = self._run(repo, ["rev-parse", "--show-toplevel"])
        return Path(completed.stdout.removesuffix("\n"))

    def tree_listing(self, repo: Path, revision: str) -> dict[str, TreeEntry]:
        _refuse_leading_dash(revision)
        completed = self._run_bytes(repo, ["ls-tree", "-r", "-z", "--full-tree", revision])
        listing = _listed_paths(completed.stdout.decode("utf-8", errors="surrogateescape"))
        return {
            path: TreeEntry(mode, object_id)
            for (mode, kind, object_id), path in listing
            if kind in _LISTED_KINDS
        }

    def blob_bytes(self, repo: Path, object_id: str) -> bytes:
        _refuse_leading_dash(object_id)
        return self._run_bytes(repo, ["cat-file", "blob", object_id]).stdout

    def _list(
        self, repo: Path, arguments: list[str], under: Sequence[str]
    ) -> list[tuple[list[str], str]]:
        """Run a listing command over the folders of `under`; run nothing when it names none.

        Handed no path at all, git would list the whole repository.
        """
        for folder in under:
            _refuse_leading_dash(folder)
        if not under:
            return []
        return _listed_paths(self._run(repo, [*arguments, "--", *under]).stdout)

    def _run(self, repo: Path, arguments: list[str], *, input: str = "") -> Completed:
        argv = [str(self._program), *arguments]
        completed = self._runner.run(argv, cwd=repo, env=dict(self._env), input=input)
        _raise_on_failure(completed)
        return completed

    def _run_bytes(self, repo: Path, arguments: list[str]) -> CompletedBytes:
        argv = [str(self._program), *arguments]
        completed = self._runner.run_bytes(argv, cwd=repo, env=dict(self._env), input="")
        _raise_on_failure(completed)
        return completed
