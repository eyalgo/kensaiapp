"""version_note.py — the note a shell bump writes after `# Version: x.y.z —`.

The note is the merge's description less whatever the vendor-neutrality check would report in the
file the version lands in. The check's own rules are asked of `NeutralityCheck`, and none of them is
written a second time here. `_neutrality_hits` keeps its order: normalise the path, ask whether it
is scanned, and only then ask git and the disk.
"""

from __future__ import annotations

import posixpath

from kensai.domain.commit_builder.kensaiapp_paths import repo_prefix, work_tree_root
from kensai.ports.git import Git
from kensai.ports.neutrality_check import NeutralityCheck

__all__: list[str] = []


def _neutrality_hits(
    repo: str, path: str, text: str, *, git: Git, neutrality: NeutralityCheck
) -> bool:
    """Whether the vendor-neutrality check would report `text` written into
    `path`: a journey artifact's dated stem, or a path into one of this
    instance's projects — the two kinds it decides from `repo` alone. A file
    outside the roots it scans is never reported. `path` is normalised and
    the projects are the work tree's top's, as `is_kensaiapp_path` judges
    them, so `./core/x` and a subdirectory `--repo` are read the same."""
    path = posixpath.normpath(path)
    if not neutrality.scans(path):
        return False
    names = neutrality.project_names(work_tree_root(repo, git=git))
    return neutrality.reports(path, text, names)


def version_note(
    repo: str,
    path: str,
    description: str,
    *,
    git: Git,
    neutrality: NeutralityCheck,
) -> str:
    """The note a shell bump writes after `# Version: x.y.z —`: the merge's
    description, whitespace-collapsed, less every ` — `-separated segment the
    vendor-neutrality check would report in `path` (relative to `repo`, as a
    `--bump` spec names it). Where no segment survives, the reported names
    alone are removed instead, and the note is empty only if what is left is
    still reported.

    **The note is the file's, not the merge's.** The merge subject is read in
    the instance's history, where a change's key is its name, and it keeps
    the whole description. The note lands in a vendored file every satellite
    reads, where a key is a pointer into this instance's journey. One text
    served both until the 2026-10-26 hooks merge stamped its key into
    `core/githooks/` and the neutrality check went red on `main`; the note is
    derived here so no description can put one there."""
    note = " ".join(description.split())
    top_path = repo_prefix(repo, git=git) + path

    def reported(text: str) -> bool:
        return _neutrality_hits(repo, top_path, text, git=git, neutrality=neutrality)

    kept = [part for part in note.split(" — ") if not reported(part)]
    if kept or not note:
        return " — ".join(kept)
    # No segment survived — the name was not set off by ` — `. Drop only the
    # names, so the stack keeps a note rather than a bare line.
    note = " ".join(neutrality.without_names(note).split())
    return "" if reported(note) else note
