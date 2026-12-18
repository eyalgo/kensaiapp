"""Whether a launcher takes a leading `--instance-root <dir>` as its instance root.

WHY THIS EXISTS
The start-of-run checks keep a table of the launchers that take the flag, and a test holds the
table to the launchers on disk. Reading a launcher's source for one spelling of the parse misses
every parse written another way, so the property is read from what a launch does: a launcher takes
the flag when its launch stands in `<dir>` by the time it stops.

A copy of the launcher runs with the shared argument reader and a stand-in `pin_run.sh`.
The stand-in is the real library with the pin entry replaced by an `EXIT` trap that records where
the shell stood. Other tools are absent, so the probe starts no run.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

__version__ = "1.0.0"

# A fixed value, never the caller's: no provider program may be found on it.
_PROBE_PATH = "/usr/bin:/bin"
_PROBE_PROJECT = "probeproject"

_STAND_IN = """source {library}
_probe_record_where_the_launch_stood() {{ pwd -P > {record}; }}
pin_enter() {{ trap _probe_record_where_the_launch_stood EXIT; return 0; }}
pin_enter_renewing() {{ pin_enter "$@"; }}
"""


class ProbeFiles:
    """The filesystem work the probe does."""

    def copy(self, source: Path, target: Path) -> None:
        shutil.copy2(source, target)

    def make_folder(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)

    def write(self, path: Path, text: str) -> None:
        path.write_text(text)

    def read(self, path: Path) -> str | None:
        """The file's text, or `None` when there is no such file."""
        try:
            return path.read_text()
        except FileNotFoundError:
            return None


def takes_instance_root(
    launcher: Path,
    core_dir: Path,
    scratch: Path,
    *,
    run: Callable[..., subprocess.CompletedProcess],
    files: ProbeFiles,
) -> bool:
    """Whether a launch of a copy of `launcher`, a script under `core_dir`, enters the directory a
    leading `--instance-root <dir>` names. Everything is written under `scratch`.

    Raises `AssertionError` when the launch leaves no record of where it stopped."""
    # The copy sits at the same path under a scratch core, so its own `CORE_DIR` lands there.
    scratch_core = scratch / "core"
    copy = scratch_core / launcher.relative_to(core_dir)
    stand_in = scratch_core / "tools" / "pin_run.sh"
    named_root, working_dir, home = scratch / "named-root", scratch / "cwd", scratch / "home"
    for folder in (copy.parent, stand_in.parent, named_root, working_dir, home):
        files.make_folder(folder)

    record = scratch / "where-the-launch-stood"
    files.copy(launcher, copy)
    parser = Path("tools/kensai/domain/pin_arguments.sh")
    files.make_folder((scratch_core / parser).parent)
    files.copy(core_dir / parser, scratch_core / parser)
    files.write(
        stand_in,
        _STAND_IN.format(
            library=shlex.quote(str(core_dir / "tools" / "pin_run.sh")),
            record=shlex.quote(str(record)),
        ),
    )

    result = run(
        ["bash", str(copy), "--instance-root", str(named_root), _PROBE_PROJECT],
        cwd=str(working_dir),
        env={"PATH": _PROBE_PATH, "HOME": str(home)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )

    stood = files.read(record)
    if stood is None:
        raise AssertionError(
            f"{launcher}: the probe launch left no record of where it stopped "
            f"(status {result.returncode}): {result.stderr.strip()}"
        )
    return Path(stood.rstrip("\n")).resolve() == named_root.resolve()
