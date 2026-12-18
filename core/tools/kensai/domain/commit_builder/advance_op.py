"""advance_op.py — the git steps of the `advance` operation, on the shared git port.

`advance` takes the refusals, the resume test, the nothing-to-take test, the message build and the
merge with its closing commit, and returns the exit status the command ends with. Git runs on the
`Git` port, which captures what it prints. The builder's own messages go on `terminal`, and the
output of the merge and of the closing commit, which the builder once let git write straight to the
process's descriptors, goes on `git_terminal`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kensai.domain.commit_builder.git_relay import run_git_commit
from kensai.domain.commit_builder.merge_text import (
    ADVANCE_CONFLICT_RESUME_HINT,
    advance_detached_head_refusal,
    advance_foreign_merge_refusal,
    advance_self_ref_refusal,
    advance_staged_refusal,
    advance_unresolvable_ref_refusal,
)
from kensai.domain.commit_builder.merge_op import merge_without_commit
from kensai.domain.commit_builder.message_format import UnknownActorError, build_message
from kensai.domain.commit_builder.ref_reads import (
    current_branch,
    is_ancestor,
    rev,
    short_sha,
)
from kensai.ports.git import Git
from kensai.ports.referent_tree import ReferentTree
from kensai.ports.terminal import Terminal


@dataclass(frozen=True)
class AdvanceCall:
    """What the command line hands the `advance` operation: where to run, which ref to take, and
    who authorizes the merge commit. `actor` or `authorizer` is given, never both."""

    repo: str
    from_ref: str
    actor: str | None
    authorizer: str | None
    surface: str
    co_authored_by: str | None
    reasoning_effort: str | None
    claude_session: str | None


@dataclass(frozen=True)
class _Taking:
    """The commit an advance takes. `ends_with` is set when the advance ends before any merge,
    on a refusal (1) or on nothing to take (0), and then `sha` and `merge_head` are unset.
    `merge_head` is the open merge a resume carries, and `None` on a fresh advance."""

    ends_with: int | None = None
    sha: str | None = None
    merge_head: str | None = None


def _advance_target(call: AdvanceCall, *, git: Git, terminal: Terminal) -> tuple[str, str] | None:
    """Find the checked-out branch and the commit `call.from_ref` names, as `(branch, taken)`.
    Refuse, giving `None`, a detached head, the branch itself or a ref that resolves to nothing."""
    repo = call.repo
    branch = current_branch(repo, git=git)
    if branch is None:
        terminal.err(advance_detached_head_refusal() + "\n")
        return None
    if branch == call.from_ref:
        terminal.err(advance_self_ref_refusal(branch, call.from_ref) + "\n")
        return None
    taken = rev(repo, call.from_ref, git=git)
    if taken is None:
        terminal.err(advance_unresolvable_ref_refusal(call.from_ref) + "\n")
        return None
    return branch, taken


def _taken_commit(
    call: AdvanceCall, branch: str, taken: str, *, git: Git, referent_tree: ReferentTree,
    terminal: Terminal,
) -> _Taking:
    """Decide which commit the advance takes: on a resume, the open merge's commit, and on a
    fresh advance, the ref's. Decide too when the advance ends early, on a foreign merge, a
    staged index or nothing to take."""
    repo = call.repo
    # A resume is recognised by MERGE_HEAD being `<ref>`'s commit or an ancestor of it —
    # `<ref>` may have advanced further while the conflict was open. Anything else is a
    # foreign merge in progress and is refused untouched.
    merge_head = rev(repo, "MERGE_HEAD", git=git)
    if merge_head is not None:
        if not is_ancestor(repo, merge_head, taken, git=git):
            refusal = advance_foreign_merge_refusal(repo, call.from_ref, merge_head, git=git)
            terminal.err(refusal + "\n")
            return _Taking(ends_with=1)
        return _Taking(sha=merge_head, merge_head=merge_head)
    # The staged-index and nothing-to-take checks apply only to a fresh advance — a
    # resume's staged paths are the conflict's own resolution, not foreign work.
    staged = git.staged_paths(referent_tree.resolved(Path(repo)))
    if staged:
        terminal.err(advance_staged_refusal(staged) + "\n")
        return _Taking(ends_with=1)
    if is_ancestor(repo, taken, "HEAD", git=git):
        short = short_sha(repo, taken, git=git)
        terminal.out(
            f"commit_builder: {branch} already holds {call.from_ref} ({short}) "
            "— nothing to take\n"
        )
        return _Taking(ends_with=0)
    return _Taking(sha=taken)


def _build_advance_message(
    call: AdvanceCall, branch: str, taken_sha: str, *, terminal: Terminal
) -> str | None:
    """Build the advance's message, or refuse an unknown actor, giving `None`."""
    # Resolved before any git write (the merge --no-commit below), so an unknown actor
    # or authorizer leaves HEAD, the index, and the working tree exactly as found.
    try:
        return build_message(
            "advance",
            actor=call.actor,
            authorizer=call.authorizer,
            branch=branch,
            from_ref=call.from_ref,
            taken_sha=taken_sha,
            surface=call.surface,
            co_authored_by=call.co_authored_by,
            reasoning_effort=call.reasoning_effort,
            claude_session=call.claude_session,
        )
    except UnknownActorError as exc:
        terminal.err(f"commit_builder: {exc}\n")
        return None


# ── the `advance` op — a branch takes a named ref's advance ────────────────
# A `--no-ff` merge of `--from <ref>`'s commit into the checked-out branch,
# authorized by the branch's own actor (`_advance_authorizer_for`, in
# `core/tools/kensai/domain/commit_builder/message_format.py`).
# Two-phase like the `--bump` path of `run_git_merge`: `--no-commit` first,
# then a plain `git commit -F` with the built message, so a conflict re-run is
# the identical command. Unlike `merge`, this runs neither the staged-set
# guard (`staged_set_refusal`, `commit`-only) nor `branch_marker_refusal`
# (`commit`-only too) — the merge commits the advance itself, and any version
# markers it brings in are `main`'s, not the branch's own edit.
def advance(
    call: AdvanceCall, *, git: Git, referent_tree: ReferentTree, terminal: Terminal,
    git_terminal: Terminal,
) -> int:
    """Merge `call.from_ref`'s commit into the checked-out branch, or refuse, and give the exit
    status. A merge already in progress is resumed when it is `<ref>`'s commit or an ancestor."""
    target = _advance_target(call, git=git, terminal=terminal)
    if target is None:
        return 1
    branch, taken = target
    taking = _taken_commit(
        call, branch, taken, git=git, referent_tree=referent_tree, terminal=terminal
    )
    if taking.ends_with is not None:
        return taking.ends_with
    message = _build_advance_message(call, branch, taking.sha, terminal=terminal)
    if message is None:
        return 1
    if taking.merge_head is None:
        merge_rc = merge_without_commit(
            call.repo, taken, ADVANCE_CONFLICT_RESUME_HINT, git=git, terminal=terminal,
            git_terminal=git_terminal,
        )
        if merge_rc != 0:
            return merge_rc
    return run_git_commit(call.repo, message, git=git, terminal=git_terminal)
