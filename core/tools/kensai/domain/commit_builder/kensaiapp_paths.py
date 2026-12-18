"""kensaiapp_paths.py — whose markers these are: kensaiapp's own artifacts, and no product's.

`versioning.md` governs kensaiapp's own artifacts, and they live in four layers of an instance. A
product's `__version__` is the product's release number — content a change may need to set — and
its repository is not an instance. Read as a marker, it was refused on the branch that came to fix
it (2026-10-19, a satellite's product) and bumped by every seal that touched it.

When git gives no answer, `work_tree_root` is the folder it was given and `repo_prefix` is empty,
for a `GitError` and an `OSError` alike (a folder that is in no repository, is not there, or is a
file), so the caller reads such a folder as no instance rather than meeting a traceback.
"""

from __future__ import annotations

import posixpath
from pathlib import Path

from kensai.ports.git import Git, GitError
from kensai.ports.marker_files import MarkerFiles

__all__ = ["KENSAIAPP_LAYERS"]

_INSTANCE_IDENTITY = "kensaiapp.md"
KENSAIAPP_LAYERS = ("core", ".claude", "skills", "system")


def repo_prefix(repo: str, *, git: Git) -> str:
    """Where `repo` sits inside its work tree — `products/demo/` for a product held inside the
    instance repo, `""` at the root. `git -C <repo> add x` resolves `x` against `repo`, but
    `Git.staged_paths` reads the index from the root, so a declaration is read through this
    prefix before it is compared; without it every commit made with `--repo` at a subdirectory
    is refused for paths it declared."""
    try:
        return git.repo_prefix(Path(repo))
    except (GitError, OSError):
        return ""


def work_tree_root(repo: str, *, git: Git) -> Path:
    """The top of the work tree `repo` sits in — `repo` itself when git cannot
    say, which then reads as no instance rather than raising."""
    try:
        return git.top_level(Path(repo))
    except (GitError, OSError):
        return Path(repo)


def is_kensaiapp_path(repo: str, path: str, *, git: Git, files: MarkerFiles) -> bool:
    """Is `path` — relative to the work tree's top, as git's diffs name it —
    one of kensaiapp's own artifacts, the only files whose marker the branch
    guard, `merge --bump` and `markers --base` judge? True when the work tree
    is an instance (its top holds `kensaiapp.md`, the identity every instance
    carries) and `path` sits in one of `KENSAIAPP_LAYERS`. A product
    repository fails the first test, and an instance's internal product under
    `products/` fails the second.

    **The top, not `repo`.** `--repo` may name a subdirectory
    (`repo_prefix`); read there, an instance looked like a product and its
    markers went unguarded. The path is normalised first, so
    `core/../products/x` is judged where it lands."""
    if not files.is_file(work_tree_root(repo, git=git) / _INSTANCE_IDENTITY):
        return False
    parts = Path(posixpath.normpath(path)).parts
    return parts[:1] in {(layer,) for layer in KENSAIAPP_LAYERS}
