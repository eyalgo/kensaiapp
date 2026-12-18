"""Layer-2 tests of `version_note`: the note a shell bump writes, over real trees and real git."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.neutrality_check import VendorNeutralityCheck
from kensai.adapters.process_runner import SubprocessRunner
from kensai.domain.commit_builder.version_note import version_note

from test_commit_builder_support import _scope_repo

_GIT = CommandLineGit(
    runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ
)
_NEUTRALITY = VendorNeutralityCheck()


_STAMPED_SHELL = (
    "#!/usr/bin/env bash\n#\n# hook.sh — a hook.\n#\n# Version: 1.0.0 — first\n\necho hi\n"
)


def test_a_note_that_is_only_a_change_name_leaves_a_bare_version_line(tmp_path):
    _scope_repo(tmp_path, {"core/githooks/hook.sh": _STAMPED_SHELL}, instance=True)

    note = version_note(
        str(tmp_path), "core/githooks/hook.sh", "2026-10-26_some-slug",
        git=_GIT, neutrality=_NEUTRALITY,
    )

    assert note == ""


@pytest.mark.parametrize("repo_sub, path", [
    ("", "./core/githooks/hook.sh"),
    ("system", "../core/githooks/hook.sh"),
])
def test_a_path_spelled_through_dot_segments_is_still_cleaned(tmp_path, repo_sub, path):
    _scope_repo(tmp_path, {"core/githooks/hook.sh": _STAMPED_SHELL,
                           "system/README.md": "x\n"}, instance=True)

    note = version_note(
        str(tmp_path / repo_sub) if repo_sub else str(tmp_path), path,
        "the hooks move — tools change 2026-10-26_some-slug", git=_GIT, neutrality=_NEUTRALITY,
    )

    assert note == "the hooks move"


def test_a_project_path_is_cleaned_from_a_subdirectory_repo(tmp_path):
    # A path into one of the instance's projects is the check's host-path kind; the names are
    # the top's `system/projects/`, never `--repo`'s, which may be a subdirectory.
    _scope_repo(tmp_path, {"core/githooks/hook.sh": _STAMPED_SHELL,
                           "system/projects/alpha/project.md": "x\n"}, instance=True)

    note = version_note(
        str(tmp_path / "core"), "githooks/hook.sh",
        "the hooks move — see system/projects/alpha/project.md", git=_GIT, neutrality=_NEUTRALITY,
    )

    assert note == "the hooks move"


@pytest.mark.parametrize("description, note", [
    ("hooks run on the locked python 2026-10-26_x", "hooks run on the locked python"),
    ("hooks run -- 2026-10-26_x", "hooks run --"),
    ("run (2026-10-26_x) fixed", "run () fixed"),
])
def test_a_name_not_set_off_by_a_dash_drops_only_the_name(tmp_path, description, note):
    # The seal's descriptions set the key off with ` — `, but nothing enforces it. Where no
    # segment survives, only the reported names go, so the stack keeps a note.
    _scope_repo(tmp_path, {"core/githooks/hook.sh": _STAMPED_SHELL}, instance=True)

    assert version_note(
        str(tmp_path), "core/githooks/hook.sh", description, git=_GIT, neutrality=_NEUTRALITY
    ) == note


def test_a_note_outside_the_scanned_roots_is_kept_whole(tmp_path):
    _scope_repo(tmp_path, {"system/tools/hook.sh": _STAMPED_SHELL}, instance=True)

    note = version_note(
        str(tmp_path), "system/tools/hook.sh", "the hooks move — tools change 2026-10-26_some-slug",
        git=_GIT, neutrality=_NEUTRALITY,
    )

    assert note == "the hooks move — tools change 2026-10-26_some-slug"


def test_a_path_into_a_project_that_is_not_there_is_kept(tmp_path):
    _scope_repo(tmp_path, {"core/githooks/hook.sh": _STAMPED_SHELL,
                           "system/projects/alpha/project.md": "x\n"}, instance=True)
    description = "the hooks move — see system/projects/no-such-project/project.md"

    note = version_note(
        str(tmp_path), "core/githooks/hook.sh", description, git=_GIT, neutrality=_NEUTRALITY
    )

    assert note == description
