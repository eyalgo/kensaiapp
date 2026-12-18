"""merge_text.py — the refusals and conflict-resume hints of the `merge` and `advance` operations.

Each text is the one the builder has always printed, word for word, and the caller prints it on
standard error. The two foreign-merge refusals name the merge in progress by its `%h %s` line, or
by its full id when git cannot show the commit on one line.
"""

from __future__ import annotations

from kensai.domain.commit_builder.ref_reads import merge_head_line
from kensai.ports.git import Git


def foreign_merge_refusal(repo: str, branch: str, merge_head: str, *, git: Git) -> str:
    """Why a merge already in progress will not be resumed by a command that
    names a different branch."""
    found = merge_head_line(repo, merge_head, git=git)
    return "\n".join([
        f"commit_builder: refusing to resume — the merge already in progress "
        f"is not `{branch}`.",
        f"  MERGE_HEAD is {found}",
        f"Finishing it under this command would land a merge commit whose "
        f"subject names `{branch}` while its second parent is that commit, "
        f"and `{branch}` would not be merged at all. The `commit-msg` hook "
        "cannot catch that: the trailer format would be valid and only the "
        "content false.",
        "Ways out: finish the merge in progress with the command that started "
        "it, or `git merge --abort` and re-run this one.",
    ])


CONFLICT_RESUME_HINT = (
    "commit_builder: merge conflict — the merge is left in progress, on\n"
    "purpose (this module never resolves a conflict; that is a human\n"
    "judgement). To finish it:\n"
    "  1. Resolve the conflicts in the working tree.\n"
    "  2. `git add` the resolved paths.\n"
    "  3. Re-run this exact commit_builder.py merge command again (same\n"
    "     --bump and all) — it will detect the merge already in progress,\n"
    "     apply the bump, and land the merge commit.\n"
    "Do not finish it with a plain `git commit` or `git merge --continue`:\n"
    "neither carries the bump this merge was asked to apply, and neither\n"
    "writes the canonical merge trailer format that\n"
    "core/tools/kensai/domain/commit_builder/message_format.py owns."
)


def advance_detached_head_refusal() -> str:
    return "\n".join([
        "commit_builder: refusing to advance — HEAD is detached.",
        "Ways out: check out the branch that should take the advance.",
    ])


def advance_self_ref_refusal(branch: str, from_ref: str) -> str:
    return "\n".join([
        f"commit_builder: refusing to advance — the checked-out branch {branch!r} is "
        "the ref itself.",
        "Ways out: name a --from ref other than the branch being advanced.",
    ])


def advance_unresolvable_ref_refusal(from_ref: str) -> str:
    return "\n".join([
        f"commit_builder: refusing to advance — {from_ref!r} does not resolve to a commit.",
        "Ways out: check the ref is spelled correctly and exists in this repo.",
    ])


def advance_staged_refusal(staged_paths: list[str]) -> str:
    lines = ["commit_builder: refusing to advance — the index holds staged changes:"]
    lines.extend(f"  {path}" for path in staged_paths)
    lines.append(
        "Ways out: commit or unstage them first — an advance must not carry another "
        "session's staged work into the merge commit."
    )
    return "\n".join(lines)


def advance_foreign_merge_refusal(
    repo: str, from_ref: str, merge_head: str, *, git: Git
) -> str:
    """Why a merge already in progress will not be resumed as this advance —
    `foreign_merge_refusal`'s sibling, for the ref-ancestry test `advance`
    resumes on rather than a named-branch match."""
    found = merge_head_line(repo, merge_head, git=git)
    return "\n".join([
        "commit_builder: refusing to resume — the merge already in progress does not "
        f"take {from_ref!r}'s advance.",
        f"  MERGE_HEAD is {found}",
        "Ways out: finish the merge in progress with the command that started it, or "
        "`git merge --abort` and re-run this advance.",
    ])


ADVANCE_CONFLICT_RESUME_HINT = (
    "commit_builder: merge conflict — the merge is left in progress, on\n"
    "purpose (this module never resolves a conflict; that is a human\n"
    "judgement). To finish it:\n"
    "  1. Resolve the conflicts in the working tree.\n"
    "  2. `git add` the resolved paths.\n"
    "  3. Re-run this exact commit_builder.py advance command again — it\n"
    "     will detect the merge already in progress and land the advance\n"
    "     commit.\n"
    "Do not finish it with a plain `git commit` or `git merge --continue`:\n"
    "neither writes the canonical advance trailer format that\n"
    "core/tools/kensai/domain/commit_builder/message_format.py owns."
)
