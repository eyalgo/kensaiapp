"""changelog_contract.py — what refuses a merge into `main` for its changelog, and the words of it.

It is handed the observer and decides from what the observer answers.
"""

from __future__ import annotations

from kensai.domain.commit_builder.branch_observer import GitBranchObserver
from kensai.domain.commit_builder.branch_reads import LANDING_BASE

__all__ = [
    "CHANGELOG_NAME",
    "UNRELEASED_HEADING",
    "_branch_adds_changelog_entry",
    "changelog_refusal",
    "_missing_changelog_entry_refusal",
    "_unreleased_line_numbers",
    "user_invisible_refusal",
]

# ── the changelog entry a merge to `main` declares ─────────────────────────
# A merge into `main` lands only when the branch adds an entry under `## [Unreleased]` of a
# `CHANGELOG.md`, or declares with `--user-invisible <reason>` that it changes nothing a user
# sees. The verdict is read from committed Git objects only, and writes nothing.

CHANGELOG_NAME = "CHANGELOG.md"
UNRELEASED_HEADING = "## [Unreleased]"


def _unreleased_line_numbers(lines: list[str]) -> set[int]:
    """The 1-based numbers of the lines below a line reading exactly `## [Unreleased]` (trailing
    whitespace ignored) and above the next line that begins `# ` or `## `, or the end."""
    inside = False
    numbers: set[int] = set()
    for number, line in enumerate(lines, start=1):
        if line.rstrip() == UNRELEASED_HEADING:
            inside = True
        elif line.startswith(("# ", "## ")):
            inside = False
        elif inside:
            numbers.add(number)
    return numbers


def _branch_adds_changelog_entry(
    repo: str, branch: str, observer: GitBranchObserver, base: str = LANDING_BASE
) -> bool | None:
    """Whether `branch` adds, since it left `base`, a line that is not blank, does not begin with
    `#`, and sits under `## [Unreleased]` in a file named exactly `CHANGELOG.md`; ``None`` when
    the repository cannot say. Rename identity is found before destination names are matched, so
    a pure move adds nothing; a file other than a `CHANGELOG.md` is never read."""
    changes = observer.changes(repo, base, branch)
    if changes is None:
        return None
    for status, old_path, new_path in changes:
        destination = old_path if new_path is None else new_path
        if destination.rsplit("/", 1)[-1] != CHANGELOG_NAME:
            continue
        added = observer.added_line_numbers(repo, base, branch, old_path, new_path)
        lines = observer.branch_file_lines(repo, branch, destination) if added else None
        if not added or lines is None:
            continue
        section = _unreleased_line_numbers(lines)
        for number in added:
            text = lines[number - 1] if 0 < number <= len(lines) else ""
            if number in section and text.strip() and not text.startswith("#"):
                return True
    return False


def _missing_changelog_entry_refusal(branch: str) -> str:
    return "\n".join([
        f"commit_builder: refusing to merge {branch} into {LANDING_BASE} — the branch adds no "
        f"entry under {UNRELEASED_HEADING} in any {CHANGELOG_NAME}.",
        "  An entry counts when a commit the branch carries since it left main adds it under "
        f"{UNRELEASED_HEADING}, in a file named exactly {CHANGELOG_NAME}, and it is not blank "
        "and does not start with #.",
        f"  To merge, add the change's entry under {UNRELEASED_HEADING} in a {CHANGELOG_NAME} "
        f"and commit it on {branch}.",
        "  If the merge changes nothing a user sees, pass --user-invisible \"<reason>\" "
        "instead, with a one-line reason the merge commit records.",
    ])


def user_invisible_refusal(branch: str, target: str, reason: str | None) -> str | None:
    """The refusal for an unusable `--user-invisible` reason, whatever the target; ``None`` for
    no reason or a usable one. The reason is judged as given and never trimmed."""
    if reason is None:
        return None
    if not reason.strip():
        return "\n".join([
            f"commit_builder: refusing to merge {branch} into {target} — --user-invisible was "
            "given a blank reason.",
            "  Give a one-line reason that says why the merge changes nothing a user sees.",
        ])
    if "\n" in reason or "\r" in reason:
        return "\n".join([
            f"commit_builder: refusing to merge {branch} into {target} — the --user-invisible "
            "reason contains a line break.",
            "  Give the reason on one line.",
        ])
    return None


def changelog_refusal(
    repo: str, branch: str, target: str, reason: str | None, observer: GitBranchObserver
) -> str | None:
    """The refusal of a merge into `main` that adds no entry and declares nothing. A declared
    merge, or one into any other target, is not asked, so the diff is not observed at all. A
    repository that cannot answer is not refused: the merge itself then fails on its own."""
    if reason is not None or target != LANDING_BASE:
        return None
    if _branch_adds_changelog_entry(repo, branch, observer) is False:
        return _missing_changelog_entry_refusal(branch)
    return None
