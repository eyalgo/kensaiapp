"""branch_marker_guard.py — the guard that refuses a branch commit editing a version marker.

The landing commit owns version movement. This judges what a branch changed since its merge base
with the landing base, asking every read of the repository and its working tree of the observer
the caller hands in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from kensai.domain.commit_builder.branch_reads import LANDING_BASE
from kensai.domain.commit_builder.copy_check import COPY_HINT_LINES, CopyCheck
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver
from kensai.domain.commit_builder.marker_report import semver_or_no_marker
from kensai.domain.commit_builder.moved_file_renames import with_moved_files_as_renames


def _added_file_violation(
    path: str,
    version: str,
    file_bytes: bytes | None,
    copy_sources: Sequence[tuple[str, str]],
    *,
    check_copy: Callable[
        [bytes, Sequence[tuple[str, str]]], tuple[CopyCheck, tuple[str, str] | None]
    ],
) -> str | None:
    """The refusal line for an added file above ``1.0.0``, or ``None`` when its bytes equal a
    file at a declared source. `file_bytes` are the bytes the commit carries; ``None`` (nothing
    staged to compare) never matches."""
    line = f"  {path}: new artifact starts at 1.0.0, found {version}"
    if not copy_sources:
        return line
    if file_bytes is None:
        return f"{line}, and no declared source holds a file with the same bytes"
    verdict, unresolved = check_copy(file_bytes, copy_sources)
    if verdict is CopyCheck.MATCHED:
        return None
    if verdict is CopyCheck.UNRESOLVABLE and unresolved is not None:
        source_repo, source_commit = unresolved
        return (
            f"{line}, and the declared source {source_repo} at {source_commit} "
            "no longer resolves, so the bytes could not be compared"
        )
    return f"{line}, and no declared source holds a file with the same bytes"


def _is_package_submodule_marker_drop(
    module: Path,
    before: tuple[str, str] | None,
    after: tuple[str, str] | None,
    *,
    is_file: Callable[[Path], bool],
) -> bool:
    """Is this the marker edit `versioning.md` § *A Python package carries its version once*
    asks for: a `.py` module other than `__init__.py`, in a directory holding an `__init__.py`,
    dropping the `python`-form marker it carried at the merge base? A package is a directory
    holding `__init__.py` and nothing more, asked of `is_file` for the working-tree path the
    rest of the guard reads the file at. Any other edit stays a violation: a changed value, a
    marker added, the package's own `__init__.py`, a module outside a package, a non-Python
    marker."""
    if after is not None or before is None or before[0] != "python":
        return False
    return (
        module.suffix == ".py"
        and module.name != "__init__.py"
        and is_file(module.parent / "__init__.py")
    )


def _renamed_violation(
    repo: str, old_path: str, new_path: str | None, against: str, *, observer: GitMarkerObserver
) -> str | None:
    """The refusal line for a rename whose marker changed, or ``None`` when it kept its marker."""
    before = observer.marker_at_ref(repo, old_path, against)
    after = observer.marker_in_tree(repo, str(new_path))
    if before == after:
        return None
    return (
        f"  {old_path} -> {new_path}: "
        f"{semver_or_no_marker(before)} -> {semver_or_no_marker(after)}"
    )


def _modified_violation(
    repo: str,
    kind: str,
    path: str,
    old_path: str,
    after: tuple[str, str] | None,
    against: str,
    *,
    observer: GitMarkerObserver,
) -> str | None:
    """The refusal line for a modified file whose marker changed, or ``None`` when it kept it.

    One marker edit is accepted on a modified file: a package submodule dropping its
    version marker (`_is_package_submodule_marker_drop`), because the package carries its
    version once, in its ``__init__.py``, per ``versioning.md``. Every other edit is still
    refused."""
    before = observer.marker_at_ref(repo, old_path, against)
    if before == after:
        return None
    if kind == "M" and _is_package_submodule_marker_drop(
        Path(repo) / path, before, after, is_file=observer.is_file
    ):
        return None
    return f"  {path}: {semver_or_no_marker(before)} -> {semver_or_no_marker(after)}"


def _marker_violations(
    repo: str, against: str, copy_sources: Sequence[tuple[str, str]], *, observer: GitMarkerObserver
) -> tuple[list[str], bool]:
    """Walk what the branch changed against `against`, and give each violation with whether an
    added file was among the refused.

    Deleting an artifact is not a marker edit to a surviving file and has no
    value for a landing bump to rewrite, so deletion is outside this guard. A file the branch
    moved and grew past git's rename pairing is judged as a rename too, by what the two paths
    hold (`with_moved_files_as_renames`). A path that is
    not one of kensaiapp's own artifacts (`is_kensaiapp_path`) — a product's
    files, in its own repository or under an instance's ``products/`` — is
    outside it too, whatever its version line says."""
    violations: list[str] = []
    added_file_refused = False
    changes = with_moved_files_as_renames(
        repo, against, observer.changes(repo, against), observer=observer
    )
    for status, old_path, new_path in changes:
        kind = status[0]
        if kind == "D":
            continue
        if not any(
            observer.is_kensaiapp_path(repo, str(p)) for p in (old_path, new_path) if p
        ):
            continue
        if kind == "R":
            violation = _renamed_violation(repo, old_path, new_path, against, observer=observer)
            if violation is not None:
                violations.append(violation)
            continue
        path = str(new_path or old_path)
        after = observer.marker_in_tree(repo, path)
        if kind in {"A", "C"}:
            if after is not None and after[1] != "1.0.0":
                # The staged blob, not the working file: it is what the commit lands.
                violation = _added_file_violation(
                    path, after[1], observer.staged_bytes(repo, path), copy_sources,
                    check_copy=observer.copy_check,
                )
                if violation is not None:
                    violations.append(violation)
                    added_file_refused = True
            continue
        violation = _modified_violation(
            repo, kind, path, old_path, after, against, observer=observer
        )
        if violation is not None:
            violations.append(violation)
    return violations, added_file_refused


def _marker_refusal_text(
    base: str, branch: str | None, violations: list[str], added_file_refused: bool
) -> str:
    """Word the refusal: the landing branch, the branch's own name, each violation, and the copy
    hint when an added file was refused."""
    branch_name = branch or "detached HEAD"
    return "\n".join([
        "commit_builder: refusing to commit — version markers move only in the "
        f"landing commit on {base}.",
        f"Branch {branch_name!r} carries marker changes against {base}:",
        *violations,
        "Restore existing markers to their landing-branch values; create new "
        "versioned artifacts at 1.0.0. Apply approved bumps with merge --bump.",
        *(COPY_HINT_LINES if added_file_refused else ()),
    ])


def branch_marker_refusal(
    repo: str,
    base: str = LANDING_BASE,
    copy_sources: Sequence[tuple[str, str]] = (),
    *,
    observer: GitMarkerObserver,
) -> str | None:
    """Refuse branch-local marker edits while permitting new ``1.0.0`` artifacts and verified
    verbatim copies.

    The landing commit owns version movement.  A feature branch may change an
    existing artifact's content, rename it with its marker intact, or add a new
    versioned artifact at its creation version — or add a file at another
    version when its bytes equal a file at one of `copy_sources`, the
    ``(source_repo, commit_sha)`` pairs declared with ``--copied-from``.
    Every other edit — including a rename that changes the marker — is still refused. Every
    read of the repository and its working tree is asked of `observer`, which the caller
    hands in.

    Repositories without a local ``main`` ref are outside Kensaiapp's landing
    convention and remain usable by the generic commit builder.
    """
    branch = observer.current_branch(repo)
    if branch == base or not observer.resolves(repo, base):
        return None

    # Judge what the BRANCH changed, not how it differs from `base`'s tip. A branch falls behind
    # `base` the moment another session lands anything, and a bump among that is `base`'s own
    # movement rather than this branch's edit — read against the tip, it refused every commit on a
    # live branch, empty pause commits included, until the branch was rebased (2026-09-22: seven
    # rebases inside one walk). The merge base is where this branch's own edits begin.
    against = observer.merge_base(repo, base) or base

    violations, added_file_refused = _marker_violations(
        repo, against, copy_sources, observer=observer
    )
    if not violations:
        return None
    return _marker_refusal_text(base, branch, violations, added_file_refused)
