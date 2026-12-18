"""Gate fixtures: test_gate_suite_copies_support."""

from __future__ import annotations

from pathlib import Path
import subprocess


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout
