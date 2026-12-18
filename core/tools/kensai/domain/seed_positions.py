"""Which seed a repository path holds, if it holds one.

A seed is a `<name>.md` file other than `README.md`, or a `<name>/seed.md` file, in an instance's
or a project's seedbed, or in that seedbed's `unpicked/`, `trail/` or `drop/` folder. A path under
`system/archive/` holds none. A path is only ever matched as text.
"""

from __future__ import annotations

__version__ = "1.0.0"

__all__ = ["SEEDBED_FOLDERS", "seed_name"]

# The folders a listing is narrowed to; `seed_name` picks the seeds out of what they hold.
SEEDBED_FOLDERS: tuple[str, ...] = ("system/nemawashi", "system/projects")

_INSTANCE_SEEDBED = ["system", "nemawashi"]
_STATE_FOLDERS = ("unpicked", "trail", "drop")
_SUFFIX = ".md"
_FOLDER_SEED = "seed.md"
_NOT_A_SEED = "README.md"


def seed_name(path: str) -> str | None:
    """Return the name of the seed at `path`, else `None`.

    `path` is relative to the repository's top level and `/`-separated.
    """
    inside = _inside_a_seedbed(path.split("/"))
    # A state folder directly in a seedbed is always that folder, never a folder seed's name.
    if len(inside) > 1 and inside[0] in _STATE_FOLDERS:
        inside = inside[1:]
    match inside:
        case [file] if file != _NOT_A_SEED and file.endswith(_SUFFIX):
            return file.removesuffix(_SUFFIX) or None
        case [folder, file] if file == _FOLDER_SEED:
            return folder or None
    return None


def _inside_a_seedbed(parts: list[str]) -> list[str]:
    """The segments of a path below the seedbed that holds it; none when no seedbed does."""
    if parts[:2] == _INSTANCE_SEEDBED:
        return parts[2:]
    if parts[:2] == ["system", "projects"] and parts[3:5] == ["journey", "nemawashi"]:
        return parts[5:]
    return []
