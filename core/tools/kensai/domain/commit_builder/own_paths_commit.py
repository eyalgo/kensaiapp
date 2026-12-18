"""Keep one `commit` call to the index entries its own call declared.

A declaration is one value of `--add`, `--rm` or `--staged`, read relative to `--repo`.

WHY THIS EXISTS

Every session working in a checkout shares one index. A commit of that index takes whatever anyone
staged in it, and a call that failed used to leave its staging there for the next commit to take.
So, unless the call asks for the shared index, the commit is made from a private one holding
`HEAD`'s tree with the declared paths set to what the shared index holds for them when the private
one is built. A path the call did not declare stays out of the commit. A call that ends without a
commit after a refusal, a failed step or an interrupt puts back what its own `--rm` and `--add`
changed, and nothing else. A call killed by any other signal puts nothing back and may still land
its commit (`core/doctrine/governance/commit_format.md`, "A call killed from outside puts nothing
back").

Checking harder before the commit was rejected: any check of the shared index leaves a window
before git reads it. So was `git commit-tree`, which runs no `commit-msg` hook.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from kensai.ports.git import Git, GitError, IndexEntry
from kensai.ports.process_runner import Completed


@dataclass(frozen=True)
class CommitCall:
    """One `commit` call: its message, its declarations as passed, and its flags."""

    repo: Path
    """Absolute."""
    message: str
    add: tuple[str, ...]
    rm: tuple[str, ...]
    staged: tuple[str, ...]
    take_index: bool
    only: bool
    allow_empty: bool


class CommitRefused(Exception):
    """A guard refused the commit; `reason` is the guard's own text."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class GitStepFailed(Exception):
    """git refused a staging step or the commit; `runs` ends with the refused one."""

    def __init__(self, runs: list[Completed]) -> None:
        super().__init__(runs[-1].stderr)
        self.runs = runs


class StagingNotPutBack(Exception):
    """git refused the put-back of the call's staging, and `paths` are what it could not put back.

    When `index_read` is true, `paths` were read back from the shared index, and they still hold
    what the call staged because git refused to write them back. When it is false, git refused to
    read the shared index or to match the call's declared values against it, so `paths` are the
    call's `--rm` then `--add` values, and which of them still hold what the call staged is not
    known.

    `root` is the absolute folder each of `paths` is relative to. Raised from the failure that
    called for the put-back.
    """

    def __init__(
        self, paths: tuple[str, ...], stderr: str, root: Path, *, index_read: bool
    ) -> None:
        super().__init__(f"staging not put back: {', '.join(paths)}: {stderr}")
        self.paths = paths
        self.stderr = stderr
        self.root = root
        self.index_read = index_read


@dataclass(frozen=True)
class _Before:
    """The shared index as the call found it."""

    entries: dict[str, tuple[IndexEntry, ...]]
    matched: set[str]
    """The paths git matched for the call's `--rm` and `--add` values."""


def commit_own_paths(
    call: CommitCall, *, git: Git, marker_refusal: Callable[[], str | None]
) -> list[Completed]:
    """Stage the call's paths, run its guards and commit; return every git run, in order.

    On any failure the call's own staging is put back first. Raises `CommitRefused` when a guard
    refuses, `GitStepFailed` when git refuses a step, `StagingNotPutBack` when git refuses the
    put-back, and whatever else a collaborator raised.
    """
    prefix = git.repo_prefix(call.repo)
    own_values = (*call.rm, *call.add)
    before = _Before(_read_index(call.repo, git), git.matching_paths(call.repo, own_values))
    try:
        runs = _stage(call, git)
        _check_guards(call, prefix, git=git, marker_refusal=marker_refusal)
        return _commit(call, prefix, runs, git)
    except BaseException as failure:
        # Whatever ended the call, an interrupt included, its staging must not outlive it.
        _put_back(call, prefix, before, failure, git)
        raise


def covers(declared: str, path: str) -> bool:
    """A declared path covers a path when it equals it exactly, or when it is a directory prefix
    of it at a `/` boundary — a string-only prefix (`docs/prop` against `docs/proposals/x`) does
    not count.

    A trailing slash on the declaration is stripped first. `docs/x/` is how a caller naturally
    writes a directory, and it names exactly what `docs/x` names; git never emits one, so left in
    it produced `docs/x//` and matched nothing — the caller then got their declaration rejected as
    matching-nothing *and* its own paths reported undeclared, two refusals for one correct call.
    Stripping cannot widen coverage, because the `/` boundary is re-added here rather than taken
    from the caller."""
    declared = declared.rstrip("/")
    return path == declared or path.startswith(f"{declared}/")


def only_refusal(
    take_index: bool, add_paths: Sequence[str], rm_paths: Sequence[str],
    staged_paths: Sequence[str],
) -> str | None:
    """Why `--only` cannot run, or None. Judged before anything is staged."""
    if take_index:
        return (
            "commit_builder: refusing — --only keeps every undeclared staged entry out of the "
            "commit and --take-index takes the whole index in; pass one of them, not both"
        )
    if not (add_paths or rm_paths or staged_paths):
        return (
            "commit_builder: refusing — --only commits the declared paths and nothing else, "
            "and none is declared; pass --add, --rm or --staged with the paths to commit"
        )
    return None


def staged_set_refusal(
    staged: Sequence[str],
    prefix: str,
    *,
    add: Sequence[str],
    rm: Sequence[str],
    staged_declared: Sequence[str],
) -> str | None:
    """Decide whether the staged-set guard refuses the commit. It passes when every staged path is
    covered by what the call declared (`--add` ∪ `--rm` ∪ `--staged`) and every `--staged`
    declaration matches something actually staged. Returns the refusal text to print, or `None` when
    the guard passes and the commit may proceed. The `commit` op runs it after the call's own
    staging and before the commit, so it sees the final staged set. It only decides: putting back
    the call's own staging after a refusal is the op's work, not the guard's.

    `staged` holds paths from the top level and `prefix` is where `--repo` sits under it, so each
    declaration is read through the prefix before it is compared."""
    declared = [prefix + value for value in (*add, *rm, *staged_declared)]
    uncovered = [path for path in staged if not any(covers(value, path) for value in declared)]
    unmatched = [
        value
        for value in staged_declared
        if not any(covers(prefix + value, path) for path in staged)
    ]

    if not uncovered and not unmatched:
        return None

    lines = ["commit_builder: refusing to commit — staged content is not fully declared."]
    if uncovered:
        lines.append("Staged but not covered by --add/--rm/--staged:")
        lines.extend(f"  {path}" for path in uncovered)
        lines.append(
            "Ways out: if you staged these deliberately outside the builder (e.g. a "
            "git mv), declare them with --staged; if you are an interactive session "
            "accepting the whole index, pass --take-index. If a path above is not "
            "yours, stop and look — another session may have staged it."
        )
    if unmatched:
        lines.append("--staged declaration(s) that match nothing in the staged set:")
        lines.extend(f"  {path}" for path in unmatched)
        lines.append(
            "The move a declaration names may not have happened, or the path is wrong."
        )
    return "\n".join(lines)


def _read_index(
    repo: Path, git: Git, *, index_file: Path | None = None
) -> dict[str, tuple[IndexEntry, ...]]:
    """Each path of an index with its entries at every stage, so a path compares as one value."""
    entries: dict[str, tuple[IndexEntry, ...]] = {}
    for entry in git.index_entries(repo, index_file=index_file):
        entries[entry.path] = (*entries.get(entry.path, ()), entry)
    return entries


def _covered(path: str, prefix: str, values: Sequence[str]) -> bool:
    return any(covers(prefix + value, path) for value in values)


def _stage(call: CommitCall, git: Git) -> list[Completed]:
    """Removals first, then additions."""
    runs: list[Completed] = []
    for stage, paths in ((git.stage_removals, call.rm), (git.stage_additions, call.add)):
        if paths:
            runs.append(stage(call.repo, paths))
            _require_success(runs)
    return runs


def _require_success(runs: list[Completed]) -> None:
    if runs[-1].exit_code != 0:
        raise GitStepFailed(runs)


def _check_guards(
    call: CommitCall, prefix: str, *, git: Git, marker_refusal: Callable[[], str | None]
) -> None:
    """The staged-set guard, which `--take-index` and `--only` waive, then the marker guard."""
    if not call.take_index and not call.only:
        refusal = staged_set_refusal(
            git.staged_paths(call.repo),
            prefix,
            add=call.add,
            rm=call.rm,
            staged_declared=call.staged,
        )
        if refusal is not None:
            raise CommitRefused(refusal)
    refusal = marker_refusal()
    if refusal is not None:
        raise CommitRefused(refusal)


def _commit(call: CommitCall, prefix: str, runs: list[Completed], git: Git) -> list[Completed]:
    if call.take_index:
        completed = _commit_from(call, None, git)
    elif call.only:
        completed = _commit_from(call, None, git, only=(*call.rm, *call.add, *call.staged))
    else:
        completed = _commit_declared_paths(call, prefix, git)
    runs.append(completed)
    _require_success(runs)
    return runs


def _commit_from(
    call: CommitCall, index_file: Path | None, git: Git, *, only: tuple[str, ...] = ()
) -> Completed:
    return git.commit_index(
        call.repo, call.message, index_file=index_file, allow_empty=call.allow_empty, only=only
    )


def _commit_declared_paths(call: CommitCall, prefix: str, git: Git) -> Completed:
    """Commit from a private index, built again whenever `HEAD` moves while it is being built.

    A commit made from a tree built on an older `HEAD` would revert whatever moved it.
    """
    while True:
        index_file = git.private_index(call.repo)
        try:
            head = _head_or_none(call.repo, git)
            _build_private_index(call, prefix, head, index_file, git)
            # Nothing may come between this read and the commit.
            if _head_or_none(call.repo, git) == head:
                return _commit_from(call, index_file, git)
        finally:
            git.discard_index(index_file)


def _head_or_none(repo: Path, git: Git) -> str | None:
    """The commit `HEAD` names, or None on a branch that has no commit yet."""
    try:
        return git.head(repo)
    except GitError:
        return None


def _build_private_index(
    call: CommitCall, prefix: str, head: str | None, index_file: Path, git: Git
) -> None:
    """`head`'s tree, with each declared path set to what the shared index holds for it."""
    declared = (*call.add, *call.rm, *call.staged)
    git.fill_index(call.repo, head, index_file=index_file)
    committed = _read_index(call.repo, git, index_file=index_file)
    shared = {
        path: entries
        for path, entries in _read_index(call.repo, git).items()
        if _covered(path, prefix, declared)
    }
    # A path in conflict has no stage 0 to overwrite the committed entry with, so it is removed.
    removed = sorted(
        path
        for path in committed
        if _covered(path, prefix, declared)
        and not any(entry.stage == 0 for entry in shared.get(path, ()))
    )
    git.set_index_entries(
        call.repo,
        [entry for entries in shared.values() for entry in entries],
        removed=removed,
        index_file=index_file,
    )


def _put_back(
    call: CommitCall, prefix: str, before: _Before, failure: BaseException, git: Git
) -> None:
    """Write back each path of the call's own staging that differs from `before`.

    Only the index is written, never the working tree. Raises `StagingNotPutBack` from `failure`.
    """
    own_values = (*call.rm, *call.add)
    changed: list[str] = []
    try:
        now = _read_index(call.repo, git)
        matched = before.matched | git.matching_paths(call.repo, own_values)
        changed = sorted(
            path
            for path in before.entries.keys() | now.keys()
            if (path in matched or _covered(path, prefix, own_values))
            and before.entries.get(path) != now.get(path)
        )
        if changed:
            git.set_index_entries(
                call.repo,
                [entry for path in changed for entry in before.entries.get(path, ())],
                removed=changed,
                index_file=None,
            )
    except GitError as refused:
        # With the index unreadable, the declared values are the best account of what is staged.
        # Index entries are read from the work tree's top, declared values from `--repo`.
        if changed:
            top = _work_tree_top(call.repo, prefix)
            raise StagingNotPutBack(
                tuple(changed), refused.stderr, top, index_read=True
            ) from failure
        raise StagingNotPutBack(
            own_values, refused.stderr, call.repo, index_read=False
        ) from failure


def _work_tree_top(repo: Path, prefix: str) -> Path:
    """The top of the work tree in which `repo` sits at `prefix`."""
    for _ in PurePosixPath(prefix).parts:
        repo = repo.parent
    return repo
