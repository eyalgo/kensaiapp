"""The commit builder's command has one home: its package, with nothing left at the old path."""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
PACKAGE = "core/tools/kensai/entrypoints/commit_builder"
OLD_PROGRAM = "core/tools/" + "commit_builder.py"
OLD_NAME = r"tools/commit_builder\.py|^[[:space:]]*(import|from)[[:space:]]+commit_builder"
# The old path built from parts (CP-2839's fifth way), which `OLD_NAME` cannot see: a
# `with_name`, a `/` join or an `os.path.join` from `tools` onto the bare file name.
OLD_PATH_FROM_PARTS = (
    r'''(with_name\(|/[[:space:]]*|["']tools["'],[[:space:]]*)["']commit_builder\.py["']'''
)
RECORDS_NOT_CHECKED = (
    "**/docs/**", "**/trail/**", "**/drop/**", "**/journey/**", "system/nemawashi/**",
    "**/CHANGELOG.md", "system/projects/*/contexts/**",
)


def _git(*args: str) -> list[str]:
    done = subprocess.run(
        ["git", "-C", str(REPO), *args], capture_output=True, text=True, check=False)
    assert done.returncode in (0, 1), done.stderr
    return done.stdout.splitlines()


def _grep_outside_the_records(pattern: str) -> list[str]:
    excluded = [f":(exclude,glob){record}" for record in RECORDS_NOT_CHECKED]
    return _git("grep", "-nE", pattern, "--", ".", *excluded,
                ":(exclude).claude/workflows/code-integrity-report.md")


def test_the_old_program_file_is_not_tracked():
    assert _git("ls-files", OLD_PROGRAM) == []


def test_no_tracked_file_names_the_old_program_or_imports_it_flat():
    assert _grep_outside_the_records(OLD_NAME) == []


def test_no_tracked_file_builds_the_old_program_path_from_parts():
    assert _grep_outside_the_records(OLD_PATH_FROM_PARTS) == []


def test_the_package_defines_main_and_the_parser_once_each():
    assert len(_git("grep", "-nE", r"^def main\(", "--", PACKAGE)) == 1
    assert len(_git("grep", "-nE", r"^def _main\(", "--", PACKAGE)) == 1
    assert len(_git("grep", "-nE", r"^def build_arg_parser\(", "--", PACKAGE)) == 1
    assert len(_git("ls-files", PACKAGE)) >= 2
