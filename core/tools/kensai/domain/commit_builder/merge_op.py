"""merge_op.py — the git steps of the `merge` operation, on the shared git port.

`run_git_merge` takes the merge, with or without version bumps, and `_bump_and_commit` lands the
bumps and the merge commit as one unit. Git runs on the `Git` port, which captures what it prints,
and the output is shown through the two `Terminal`s the caller hands in: `git_terminal` for the
steps the builder once let git write straight to the process's descriptors (the merge, the merge
commit and the re-staging of a rolled-back bump), and `terminal` for the builder's own messages and
for the staging run of the bumps, which the builder relayed to its own streams at the base.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.git_relay import relay_runs, run_git_add, run_git_commit
from kensai.domain.commit_builder.marker_bump import apply_bumps, split_bump
from kensai.domain.commit_builder.merge_text import CONFLICT_RESUME_HINT, foreign_merge_refusal
from kensai.domain.commit_builder.ref_reads import merge_in_progress, rev
from kensai.ports.git import Git
from kensai.ports.marker_files import MarkerFiles
from kensai.ports.neutrality_check import NeutralityCheck
from kensai.ports.terminal import Terminal


# Rolling the bump back, rather than the obvious alternative of skipping a
# bump already applied: `versioning.md` § Bump semantics rules that one out
# outright — "Do not make the landing commit's bump idempotent
# (bump-unless-already-bumped): it would absorb exactly the deviation that
# must surface." So bump-once has to come from control flow. `apply_bumps`
# reads whatever version the file currently holds, so a bump left applied by
# a run that did not land is bumped *again* by the next run, and the marker
# ends two levels up silently — the wrong number this mechanism exists to
# prevent.
def _bump_and_commit(
    repo: str, message: str, bumps: list[str], description: str = "",
    verbatim: bool = False, *, git: Git, marker_files: MarkerFiles, neutrality: NeutralityCheck,
    terminal: Terminal, git_terminal: Terminal,
) -> int:
    """Apply the bumps and land the merge commit as one unit: a bump exists
    on disk only inside a commit that landed. If the commit is refused — a
    premature resume with paths still unmerged, a `pre-commit` hook, anything
    — every bumped file is written back as it was found and re-staged."""
    before = {
        path: marker_files.read_text(Path(repo) / path)
        for path, _ in map(split_bump, bumps)
    }
    staged = apply_bumps(
        repo, bumps, description, git=git, files=marker_files, neutrality=neutrality
    )
    relay_runs([staged], terminal=terminal)
    rc = staged.exit_code
    if rc == 0:
        rc = run_git_commit(repo, message, verbatim=verbatim, git=git, terminal=git_terminal)
    if rc != 0:
        for path, text in before.items():
            marker_files.write_text(Path(repo) / path, text)
        run_git_add(repo, list(before), git=git, terminal=git_terminal)
    return rc


def merge_without_commit(
    repo: str, ref: str, resume_hint: str, *, git: Git, terminal: Terminal, git_terminal: Terminal,
) -> int:
    """Take `ref`'s merge into the index without committing it, and give git's exit status. What
    git prints goes on `git_terminal`. When a conflict leaves the merge in progress, the caller's
    `resume_hint` is shown on `terminal`, since the caller knows the command that resumes it."""
    merged = git.merge(Path(repo), ref, message=None, verbatim=False)
    relay_runs([merged], terminal=git_terminal)
    if merged.exit_code != 0 and merge_in_progress(repo, git=git):
        terminal.err(resume_hint + "\n")
    return merged.exit_code


def _resume_merge(
    repo: str, branch: str, merge_head: str, message: str, bumps: list[str],
    description: str, verbatim: bool, *, git: Git, marker_files: MarkerFiles,
    neutrality: NeutralityCheck, terminal: Terminal, git_terminal: Terminal,
) -> int:
    """Finish a two-phase merge that a conflict left open, or refuse one this command did not
    start.

    A conflict on the two-phase path is a non-zero return code from the
    `--no-commit` merge, same as any other failure — but unlike the one-shot
    path (whose `-m message` is preserved by git itself in `MERGE_MSG` for a
    later `git commit --no-edit --cleanup=strip` to pick up — `--cleanup=strip`
    because git appends its own `# Conflicts:` block to `MERGE_MSG`, and the
    commit-msg hook then refuses the amend that would remove it, having lost
    `MERGE_HEAD` and read the result as an ordinary commit missing `Role:`),
    `--no-commit` records no message anywhere,
    so bailing here used to strand the caller with no bump and no way to
    finish through this module. This resumes instead: a call that finds
    `MERGE_HEAD` already resolving goes straight to bumping and committing —
    the identical command, re-run once the caller has resolved and staged the
    conflict by hand.

    Two things bound that resume, because `MERGE_HEAD` describes the
    *repository* and not this invocation. It is only resumed when
    `MERGE_HEAD` is the branch this command names, so a merge someone else
    left behind is refused rather than finished under a subject that would
    misname it. And the bump is applied and committed as one unit
    (`_bump_and_commit`), so a resume that does not land leaves the version
    marker exactly where it found it and the next re-run bumps once, not
    twice."""
    if rev(repo, branch, git=git) != merge_head:
        terminal.err(foreign_merge_refusal(repo, branch, merge_head, git=git) + "\n")
        return 1
    return _bump_and_commit(
        repo, message, bumps, description, verbatim, git=git, marker_files=marker_files,
        neutrality=neutrality, terminal=terminal, git_terminal=git_terminal,
    )


def run_git_merge(
    repo: str, branch: str, message: str, bumps: list[str] | None = None,
    description: str = "", verbatim: bool = False, *, git: Git, marker_files: MarkerFiles,
    neutrality: NeutralityCheck, terminal: Terminal, git_terminal: Terminal,
) -> int:
    """`git merge --no-ff`. With `bumps`, the merge is taken in two phases —
    `--no-commit`, apply the version bumps, then commit — so the bump lands
    *inside* the merge commit. It has to: `tobiishi-seal` requires that nothing
    commits to main after the merge, and §Versioning requires the commit that
    lands the edit to carry the bump. Without `bumps` the one-shot merge is
    unchanged. A merge already in progress is resumed (`_resume_merge`).

    `verbatim` keeps the message exactly as assembled through Git's cleanup, on the one-shot
    merge and on the commit that completes a bump or a resume. Git's default cleanup strips
    trailing whitespace, which would alter a declared reason; a call that declares none keeps
    today's cleanup."""
    if not bumps:
        merged = git.merge(Path(repo), branch, message=message, verbatim=verbatim)
        relay_runs([merged], terminal=git_terminal)
        return merged.exit_code

    merge_head = rev(repo, "MERGE_HEAD", git=git)
    if merge_head is not None:
        return _resume_merge(
            repo, branch, merge_head, message, bumps, description, verbatim, git=git,
            marker_files=marker_files, neutrality=neutrality, terminal=terminal,
            git_terminal=git_terminal,
        )

    merge_rc = merge_without_commit(
        repo, branch, CONFLICT_RESUME_HINT, git=git, terminal=terminal, git_terminal=git_terminal
    )
    if merge_rc != 0:
        return merge_rc
    return _bump_and_commit(
        repo, message, bumps, description, verbatim, git=git, marker_files=marker_files,
        neutrality=neutrality, terminal=terminal, git_terminal=git_terminal,
    )
