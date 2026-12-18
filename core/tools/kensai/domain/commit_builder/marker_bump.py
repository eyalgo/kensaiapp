"""marker_bump.py — `merge --bump`: refuse a bad spec before the merge, then move the markers.

`bump_refusal` runs BEFORE the merge, so a bad spec never leaves a half-done merge in the target
worktree. A path absent from the target's tree until the merge brings it — a file the branch added
or renamed — is read from `branch`, the copy the merge will land. `apply_bumps` runs after the
merge, when the file is on disk, and anything unusable there is a bug, not a user error.

**The rewrite is line-targeted — the line `locate_marker` matched.** It used to be a whole-file
`text.replace('"<current>"', …, 1)`, which is safe for frontmatter (always the first thing in the
file) and wrong for a module whose docstring or a constant above the marker quotes the same value.

Two bumps of one file both count, because each reads the file again after the last write.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.kensaiapp_paths import is_kensaiapp_path, repo_prefix
from kensai.domain.commit_builder.marker_at_ref import UnknownRefError, locate_marker_at_ref
from kensai.domain.commit_builder.marker_location import (
    locate_marker,
    plugin_version_span,
    read_marker_semver,
)
from kensai.domain.commit_builder.version_note import version_note
from kensai.ports.git import Git
from kensai.ports.marker_files import MarkerFiles
from kensai.ports.neutrality_check import NeutralityCheck
from kensai.ports.process_runner import Completed

__all__: list[str] = []

BUMP_LEVELS = ("major", "minor", "patch")


def _bumped(version: str, level: str) -> str:
    """`version` one `level` up, per `versioning.md` § *Bump semantics*."""
    major, minor, patch = (int(part) for part in version.split("."))
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def split_bump(spec: str) -> tuple[str, str]:
    path, _, level = spec.rpartition("=")
    return path, level


def bump_refusal(
    repo: str, specs: list[str], branch: str | None = None, *, git: Git, files: MarkerFiles
) -> str | None:
    """Every reason a `--bump` cannot be applied, checked before the merge
    runs; the refusal text, or None when every spec is usable."""
    problems = []
    for spec in specs:
        path, level = split_bump(spec)
        if not path or level not in BUMP_LEVELS:
            problems.append(
                f"  {spec} — expected <path>=<level>, level one of {list(BUMP_LEVELS)}"
            )
            continue
        if not is_kensaiapp_path(repo, repo_prefix(repo, git=git) + path, git=git, files=files):
            problems.append(
                f"  {spec} — not a kensaiapp artifact: a marker --bump moves "
                "sits under core/, .claude/, skills/ or system/ of an instance "
                "(one holding kensaiapp.md); a product's version is its own "
                "content, set by the change that needs it"
            )
            continue
        marker = read_marker_semver(Path(repo) / path, read_marker_text=files.read_text)
        if marker is None and branch is not None and not files.exists(Path(repo) / path):
            try:
                at_branch = locate_marker_at_ref(repo, path, branch, git=git)
            except UnknownRefError:
                at_branch = None  # an unresolvable branch reads as no marker: refused below
            marker = None if at_branch is None else (at_branch[0], at_branch[2])
        if marker is None:
            problems.append(
                f"  {spec} — no version marker in any of the five forms "
                "(frontmatter `version:`, `__version__`, `// Version:`, "
                "`# Version:`, a `plugin.json`'s `\"version\"`): absent file, "
                "or no marker line"
            )
            continue
        _, current = marker
        try:
            _bumped(current, level)
        except ValueError:
            problems.append(f"  {spec} — its version {current!r} is not X.Y.Z")
    if not problems:
        return None
    return "\n".join(["commit_builder: refusing to merge — unusable --bump:", *problems])


def _rewritten_marker(
    text: str, form: str, index: int, current: str, new: str, description: str
) -> str:
    """`text` with its marker moved to `new`.

    **Four forms rewrite the line; the shell form prepends a new one above
    it.** That asymmetry is the file format's, not a preference. A shell
    header is a changelog stack — measured on `ce4ecb63`, 19 of the 22 files
    carrying this form hold two or more entries newest-first, and 20 of 22
    topmost lines carry an `— description` naming what *that* version changed.
    Rewriting the digits in place would leave the old note under the new
    number: a tool writing a false sentence into 20 source files, unreviewed,
    at merge time. Prepending is also what the practice already is by hand
    (`cd669155`). The `version:` frontmatter, `__version__`, `// Version:`
    and plugin `"version"` forms are one bare value each with nothing to
    relabel, so they move in place — the plugin's by its span, because one
    line of a manifest can hold more than its version.

    The note is the merge's own `--description`, whitespace-collapsed, less
    what the vendor-neutrality check would report in this file
    (`version_note`, which `apply_bumps` passes in): a comment is one line,
    and the flag is specified as one line. It is not
    wrapped — how long a change description runs is the merge author's call
    and not this module's (`where_taste_appears.md`)."""
    if form == "plugin":
        span = plugin_version_span(text)
        assert span is not None and text[span[0] : span[1]] == current
        return text[: span[0]] + new + text[span[1] :]
    lines = text.split("\n")
    if form == "shell":
        note = " ".join(description.split())
        lines.insert(index, f"# Version: {new} — {note}" if note else f"# Version: {new}")
    else:
        lines[index] = lines[index].replace(current, new, 1)
    return "\n".join(lines)


def apply_bumps(
    repo: str,
    specs: list[str],
    description: str = "",
    *,
    git: Git,
    files: MarkerFiles,
    neutrality: NeutralityCheck,
) -> Completed:
    """Move each named file's marker one level up and stage it, so the bump
    lands inside the merge commit. Callers validate with `bump_refusal`
    first; anything unusable here is a bug, not a user error. Returns git's
    finished staging run; the caller shows it.

    `description` is the merge's one-line change description, used only by the
    shell form, which prepends rather than rewrites — see
    `_rewritten_marker`."""
    for spec in specs:
        path, level = split_bump(spec)
        target = Path(repo) / path
        located = locate_marker(target, read_marker_text=files.read_text)
        assert located is not None  # guaranteed by bump_refusal
        form, index, current = located
        note = version_note(repo, path, description, git=git, neutrality=neutrality)
        files.write_text(
            target,
            _rewritten_marker(
                files.read_text(target), form, index, current, _bumped(current, level), note
            ),
        )
    return git.stage_additions(Path(repo), [path for path, _ in map(split_bump, specs)])
