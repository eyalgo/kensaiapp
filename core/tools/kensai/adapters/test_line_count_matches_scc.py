"""`counted_lines` is the budget's count: scc's `Lines`, over every tracked source of the six
registered languages. The files come from git, never from a list, and scc is the real program."""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess

import pytest

from kensai.domain.code_quality.scope import EXTENSIONS
from kensai.domain.run_sizes.sizing import counted_lines

BATCH = 200
SOURCE_SUFFIXES = tuple(suffix for suffixes in EXTENSIONS.values() for suffix in suffixes)


def scc_program(search_path: str | None = None) -> str:
    """scc's path. Its absence fails the test that needs it, so a machine without scc never reads
    as one where the count was checked."""
    program = shutil.which("scc", path=search_path)
    assert program is not None, "scc is not on PATH, so the line count cannot be checked against it"
    return program


def _tracked_sources(root: Path) -> list[str]:
    listing = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True,
                             capture_output=True).stdout.decode().split("\0")
    return sorted(name for name in listing
                  if name and PurePosixPath(name).suffix in SOURCE_SUFFIXES
                  and (root / name).is_file())


def _scc_lines(program: str, root: Path, names: list[str]) -> dict[str, int]:
    """scc's `Lines` per file, asked of the named files only, a batch at a time."""
    lines: dict[str, int] = {}
    for start in range(0, len(names), BATCH):
        batch = names[start:start + BATCH]
        output = subprocess.run(
            [program, "--no-config", "--no-gitignore", "--no-ignore", "--no-scc-ignore",
             "--by-file", "--format", "json", *batch],
            cwd=root, check=True, capture_output=True).stdout
        for group in json.loads(output):
            for item in group["Files"]:
                lines[PurePosixPath(item["Location"]).as_posix().removeprefix("./")] = item["Lines"]
    return lines


def test_counted_lines_equal_scc_lines_for_every_tracked_source():
    root = Path(subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse",
                                "--show-toplevel"], check=True, capture_output=True,
                               text=True).stdout.strip())
    program = scc_program()
    names = _tracked_sources(root)
    scc = _scc_lines(program, root, names)

    assert names, "no tracked source of a registered language was found"
    ours = {name: counted_lines((root / name).read_bytes()) for name in names}
    # A file scc lists no row for is an empty one, which has no lines either way.
    expected = {name: scc.get(name, 0) for name in names}
    assert {name: ours[name] for name in names if ours[name] != expected[name]} == {}


def test_scc_missing_is_a_failure():
    with pytest.raises(AssertionError, match="scc is not on PATH"):
        scc_program(search_path="")
