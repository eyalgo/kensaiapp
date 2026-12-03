"""Where the owner-run launchers sit — the one test-side owner of that fact.

A suite that sweeps "every launcher" asks here, so a launcher that moves home stays swept.
Every function reads the core folder it is handed.
"""

from __future__ import annotations

from pathlib import Path

# Each home under core/, with the boundary a launcher there strips its own path at to reach core.
LAUNCHER_HOMES: tuple[tuple[str, str], ...] = (
    ("launchers", "/launchers/"),
    ("tools/kensai/entrypoints", "/tools/kensai/"),
)


def launcher_scripts(core_dir: Path) -> list[Path]:
    """Every `launcher.sh` under every home, at any depth, sorted."""
    return sorted(
        script
        for home, _ in LAUNCHER_HOMES
        for script in (core_dir / home).rglob("launcher.sh")
    )


def launcher_script(core_dir: Path, name: str) -> Path:
    """The one launcher whose folder is `name`; `LookupError` on none or more than one."""
    found = [script for script in launcher_scripts(core_dir) if script.parent.name == name]
    if len(found) != 1:
        listed = ", ".join(str(script) for script in found) or "none"
        raise LookupError(f"expected one launcher named {name!r} under {core_dir}, found: {listed}")
    return found[0]


def core_dir_boundary(script: Path, core_dir: Path) -> str:
    """The boundary of the home `script` sits under; `LookupError` when it is under none."""
    for home, boundary in LAUNCHER_HOMES:
        if script.is_relative_to(core_dir / home):
            return boundary
    raise LookupError(f"{script} sits under no launcher home of {core_dir}")
