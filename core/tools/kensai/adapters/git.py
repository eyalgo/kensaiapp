"""The real git adapter — `CommandLineGit` turns each `Git` operation into one runner call.

The process it starts, and the `ProcessRunner`, program and environment behind it, are
`GitProcess`'s (`git_process.py`). It finds nothing on the host itself: no `PATH` lookup, no read of
its own process's environment, and no process except through the runner. Every value a caller
passes is one element of `argv`, never split and never read by a shell. A path to write into an
index goes on standard input instead.
"""

from __future__ import annotations

import hashlib
import io
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from kensai.adapters.git_changes import changes_by_commit
from kensai.adapters.git_process import GitProcess, _raise_on_failure
from kensai.adapters.git_text import decoded, listed_paths, nul_records, quoted_path
from kensai.domain.name_status import parse_name_status
from kensai.ports.git import FileChange, Git, GitError, IndexEntry, TreeEntry
from kensai.ports.process_runner import Completed


# The entry kinds a whole-tree listing keeps: a file or link, and a submodule's pinned commit.
_LISTED_KINDS = frozenset({"blob", "commit"})
# `git merge-base` exits with this, and writes nothing, when the revisions share no ancestor.
_NO_MERGE_BASE = 1
# `git symbolic-ref --quiet` and `git config --get-all` exit with this for a detached `HEAD` and
# an unset key, and nothing else in git's answer is "no value".
_NO_VALUE = 1
# Keeps a commit message exactly as given through git's cleanup, trailing whitespace included.
_VERBATIM_CLEANUP = "--cleanup=verbatim"
# `git merge-base --is-ancestor` exits with this when the first revision is not an ancestor.
_NOT_AN_ANCESTOR = 1
# The name every private index's folder starts with; `discard_index` removes no other folder.
_PRIVATE_INDEX_PREFIX = "private-index-"


def _refuse_leading_dash(value: str) -> None:
    """Refuse a value git would read as an option, before any process starts."""
    if value.startswith("-"):
        raise ValueError(f"a value starting with '-' would be read by git as an option: {value!r}")


class CommandLineGit(GitProcess, Git):
    def head(self, repo: Path) -> str:
        completed = self._run(repo, ["rev-parse", "--verify", "HEAD"])
        return completed.stdout.removesuffix("\n")

    def rev_parse(self, repo: Path, revision: str) -> str:
        _refuse_leading_dash(revision)
        completed = self._run(repo, ["rev-parse", "--verify", revision])
        return completed.stdout.removesuffix("\n")

    def merge_base(self, repo: Path, *revisions: str) -> str | None:
        for revision in revisions:
            _refuse_leading_dash(revision)
        try:
            completed = self._run(repo, ["merge-base", *revisions])
        except GitError as error:
            if error.exit_code == _NO_MERGE_BASE:
                return None
            raise
        return completed.stdout.removesuffix("\n")

    def log(self, repo: Path, revisions: str, *, format: str) -> list[str]:
        _refuse_leading_dash(revisions)
        # A `log.showSignature` setting would print a signed commit's verification text into the
        # output beside `format`'s, so the display is switched off whatever the machine's settings.
        completed = self._run(
            repo,
            ["log", "-z", "--no-show-signature", f"--format=tformat:{format}", revisions, "--"],
        )
        return nul_records(completed.stdout)

    def last_commit_touching(self, repo: Path, path: str, *, revision: str) -> str | None:
        _refuse_leading_dash(revision)
        # `path` follows `--` as one element, so it never reads as an option, and it stays text so a
        # `/` at its end reaches git. No output on a clean exit means no commit touched it.
        arguments = ["log", "-1", "--no-show-signature", "--format=tformat:%H", revision]
        completed = self._run(repo, [*arguments, "--", path])
        return completed.stdout.removesuffix("\n") or None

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
        listing = listed_paths(completed.stdout.decode("utf-8", errors="surrogateescape"))
        return {
            path: TreeEntry(mode, object_id)
            for (mode, kind, object_id), path in listing
            if kind in _LISTED_KINDS
        }

    def blob_bytes(self, repo: Path, object_id: str) -> bytes:
        _refuse_leading_dash(object_id)
        return self._run_bytes(repo, ["cat-file", "blob", object_id]).stdout

    def git_path(self, repo: Path, name: str) -> Path:
        _refuse_leading_dash(name)
        completed = self._run(repo, ["rev-parse", "--git-path", name])
        # git answers relative to the folder it ran in unless the git directory is elsewhere;
        # joining leaves an absolute answer as it is.
        return repo / completed.stdout.removesuffix("\n")

    def index_entries(self, repo: Path, *, index_file: Path | None) -> list[IndexEntry]:
        # `:/` is the top level: with no pathspec git lists only the folder it runs in.
        arguments = ["ls-files", "--stage", "-z", "--full-name", "--", ":/"]
        completed = self._run_bytes(repo, arguments, index_file=index_file)
        return [
            IndexEntry(path, mode, object_id, int(stage))
            for (mode, object_id, stage), path in listed_paths(decoded(completed.stdout))
        ]

    def set_index_entries(
        self,
        repo: Path,
        entries: Sequence[IndexEntry],
        *,
        removed: Sequence[str],
        index_file: Path | None,
    ) -> None:
        records = []
        if removed:
            # Mode 0 with the all-zero id drops every stage of a path.
            zero = "0" * self._object_id_length(repo)
            records = [f"0 {zero}\t{quoted_path(path)}\n" for path in removed]
        records += [
            f"{entry.mode} {entry.object_id} {entry.stage}\t{quoted_path(entry.path)}\n"
            for entry in entries
        ]
        if records:
            arguments = ["update-index", "--index-info"]
            self._run(repo, arguments, input="".join(records), index_file=index_file)

    def fill_index(self, repo: Path, revision: str | None, *, index_file: Path) -> None:
        if revision is not None:
            _refuse_leading_dash(revision)
        tree = "--empty" if revision is None else revision
        self._run(repo, ["read-tree", tree], index_file=index_file)

    def staged_paths(self, repo: Path) -> list[str]:
        arguments = ["diff", "--cached", "--name-only", "--no-renames", "-z"]
        return nul_records(decoded(self._run_bytes(repo, arguments).stdout))

    def changed_paths(self, repo: Path, revision: str) -> list[str]:
        _refuse_leading_dash(revision)
        arguments = ["diff", revision, "--name-only", "--no-renames", "-z"]
        return nul_records(decoded(self._run_bytes(repo, arguments).stdout))

    def changes_against(
        self, repo: Path, parents: Mapping[str, str]
    ) -> dict[str, list[FileChange]]:
        if not parents:
            return {}
        # On standard input a commit's line names the parents to compare it with.
        arguments = ["diff-tree", "--stdin", "--always", "-r", "-z", "-M", "--raw", "--numstat"]
        asked = "".join(f"{commit} {parent}\n" for commit, parent in parents.items())
        completed = self._run_bytes(repo, arguments, input=asked)
        return changes_by_commit(nul_records(decoded(completed.stdout)))

    def current_branch(self, repo: Path) -> str | None:
        completed = self._completed(repo, ["symbolic-ref", "--quiet", "--short", "HEAD"])
        if completed.exit_code == _NO_VALUE:
            return None
        _raise_on_failure(completed)
        return completed.stdout.removesuffix("\n")

    def changed_files(
        self, repo: Path, revision: str
    ) -> list[tuple[str, str, str | None]] | None:
        _refuse_leading_dash(revision)
        arguments = ["diff", revision, "--name-status", "--find-renames", "-z"]
        raw = self._run_bytes(repo, arguments).stdout
        # Text mode reads `\r\n` and `\r` as `\n` and refuses a byte that is not UTF-8.
        return parse_name_status(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8").read())

    def committed_changes(
        self, repo: Path, base: str, revision: str
    ) -> list[tuple[str, str, str | None]] | None:
        options = ["--name-status", "--find-renames", "-z"]
        return parse_name_status(decoded(self._committed_read(repo, base, revision, options, [])))

    def committed_diff(
        self, repo: Path, base: str, revision: str, *, paths: Sequence[str]
    ) -> str:
        options = ["--find-renames", "-U0", "--no-color", "--no-ext-diff"]
        diff = self._committed_read(repo, base, revision, options, paths)
        return diff.decode("utf-8", errors="replace")

    def config_values(self, repo: Path, key: str) -> list[str]:
        _refuse_leading_dash(key)
        completed = self._completed_bytes(repo, ["config", "--get-all", key])
        if completed.exit_code == _NO_VALUE:
            return []
        _raise_on_failure(completed)
        return completed.stdout.decode("utf-8").splitlines()

    def add_config_value(self, repo: Path, key: str, value: str) -> None:
        _refuse_leading_dash(key)
        self._run(repo, ["config", "--add", key, value])

    def blob_id(self, repo: Path, content: bytes) -> str:
        # The runner's input is text, so `git hash-object` cannot be handed the bytes: hash the
        # blob git would store, in the object format the repository uses.
        algorithm = hashlib.sha256 if self._object_id_length(repo) == 64 else hashlib.sha1
        return algorithm(b"blob %d\0" % len(content) + content).hexdigest()

    def repo_prefix(self, repo: Path) -> str:
        completed = self._run_bytes(repo, ["rev-parse", "--show-prefix"])
        return decoded(completed.stdout).removesuffix("\n")

    def matching_paths(self, repo: Path, values: Sequence[str]) -> set[str]:
        if not values:
            return set()
        completed = self._run_bytes(repo, ["ls-files", "-z", "--full-name", "--", *values])
        return set(nul_records(decoded(completed.stdout)))

    def stage_removals(self, repo: Path, paths: Sequence[str]) -> Completed:
        return self._stage(repo, "rm", paths)

    def stage_additions(self, repo: Path, paths: Sequence[str]) -> Completed:
        return self._stage(repo, "add", paths)

    def commit_index(
        self,
        repo: Path,
        message: str,
        *,
        index_file: Path | None,
        allow_empty: bool,
        only: Sequence[str],
    ) -> Completed:
        # `-m`, not `--file` with `--cleanup=verbatim`: the cleanup is git's own for a message.
        arguments = ["commit", "-m", message]
        if allow_empty:
            arguments.append("--allow-empty")
        if only:
            # git builds the commit from HEAD plus these paths on a temporary index of its own,
            # runs the hooks on it, and updates the real index for these paths alone.
            arguments += ["--only", "--", *only]
        return self._completed(repo, arguments, index_file=index_file)

    def private_index(self, repo: Path) -> Path:
        # Beside `HEAD`, which is in this work tree's own git directory. Not beside `index`:
        # `--git-path index` answers with whatever `GIT_INDEX_FILE` names.
        git_directory = self.git_path(repo, "HEAD").parent
        folder = tempfile.mkdtemp(prefix=_PRIVATE_INDEX_PREFIX, dir=git_directory)
        return Path(folder) / "index"

    def discard_index(self, index_file: Path) -> None:
        folder = index_file.parent
        if not folder.name.startswith(_PRIVATE_INDEX_PREFIX):
            raise ValueError(f"not a path private_index gave: {str(index_file)!r}")
        shutil.rmtree(folder, ignore_errors=True)

    def _object_id_length(self, repo: Path) -> int:
        object_format = self._run(repo, ["rev-parse", "--show-object-format"]).stdout.strip()
        return 64 if object_format == "sha256" else 40

    def merge(
        self, repo: Path, revision: str, *, message: str | None, verbatim: bool
    ) -> Completed:
        if message is None:
            arguments = ["merge", "--no-ff", "--no-commit", revision]
            return self._completed_from_own_folder(repo, arguments)
        arguments = ["merge", "--no-ff", revision, "-m", message]
        if verbatim:
            arguments.append(_VERBATIM_CLEANUP)
        return self._completed_from_own_folder(repo, arguments)

    def commit_staged(self, repo: Path, message: str, *, verbatim: bool) -> Completed:
        arguments = ["commit", "-m", message]
        if verbatim:
            arguments.append(_VERBATIM_CLEANUP)
        return self._completed_from_own_folder(repo, arguments)

    def is_ancestor(self, repo: Path, ancestor: str, descendant: str) -> bool:
        arguments = ["merge-base", "--is-ancestor", ancestor, descendant]
        completed = self._completed_from_own_folder(repo, arguments)
        if completed.exit_code == _NOT_AN_ANCESTOR:
            return False
        _raise_on_failure(completed)
        return True

    def short_id(self, repo: Path, revision: str) -> str:
        completed = self._completed_from_own_folder(repo, ["rev-parse", "--short", revision])
        _raise_on_failure(completed)
        return completed.stdout.strip()

    def one_line_log(self, repo: Path, revision: str) -> str:
        completed = self._completed_from_own_folder(repo, ["log", "-1", "--format=%h %s", revision])
        _raise_on_failure(completed)
        return completed.stdout.strip()

    def _committed_read(
        self, repo: Path, base: str, revision: str, options: list[str], paths: Sequence[str]
    ) -> bytes:
        """`git diff` of what `revision` changed since it left `base`, as the bytes git wrote.

        The folder goes to git with `-C`, and the child starts in this process's own folder, so a
        folder git cannot use is git's own failure and an `OSError` still means no git program.
        """
        _refuse_leading_dash(base)
        argv = [str(self._program), "--literal-pathspecs", "-C", str(repo), "diff", *options]
        argv += [f"{base}...{revision}", "--", *paths]
        completed = self._runner.run_bytes(argv, cwd=Path(), env=self._environment(None), input="")
        _raise_on_failure(completed)
        return completed.stdout

    def _stage(self, repo: Path, command: str, paths: Sequence[str]) -> Completed:
        if not paths:
            return Completed(exit_code=0, stdout="", stderr="")
        return self._completed(repo, [command, "--", *paths])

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
        return listed_paths(self._run(repo, [*arguments, "--", *under]).stdout)
