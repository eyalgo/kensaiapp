"""Tests of `commit_builder.py`: a marker read at a ref, and the changed set it reads."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.entrypoints.commit_builder import commit_builder
from kensai.domain.commit_builder.marker_location import locate_marker
from kensai.domain.commit_builder.role_tables import AGENT_ROLE
from kensai.ports.marker_files import MarkerFiles

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _READ_TEXT,
    _advance_argv,
    _advance_repo,
    _base_sha,
    _commit_body,
    _init_repo,
    _product_commit,
    _real_collaborators,
    _stage,
)


# ── Task 3 — a marker-less path is an answer, not an error ─────────────────
# `locate_marker` already returns None for an absent, unreadable, or
# marker-less file (its own docstring, in
# `core/tools/kensai/domain/commit_builder/marker_location.py`) and
# `markers_report` (task 2) reports each the same way — these tests lock
# that guarantee with its own coverage rather than leaving it as an
# untested consequence of task 2's design.

def test_markers_reports_a_marker_less_file_without_raising(tmp_path, capsys):
    target = tmp_path / "plain.txt"
    target.write_text("no marker in here\n")

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out.strip("\n")
    assert locate_marker(target, read_marker_text=_READ_TEXT) is None
    assert out == f"{target}: no marker"


def test_markers_reports_an_absent_path_without_raising(tmp_path, capsys):
    target = tmp_path / "does-not-exist.py"

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out.strip("\n")
    assert locate_marker(target, read_marker_text=_READ_TEXT) is None
    assert out == f"{target}: no marker"


def test_markers_reports_an_unreadable_path_without_raising(tmp_path, capsys):
    target = tmp_path / "locked.py"
    target.write_text('__version__ = "1.0.0"\n')
    files = create_autospec(MarkerFiles, spec_set=True, instance=True)
    files.read_text.side_effect = PermissionError(13, "Permission denied", str(target))

    exit_code = commit_builder._main(
        ["markers", str(target)], **_real_collaborators(marker_files=files)
    )

    assert exit_code == 0
    out = capsys.readouterr().out.strip("\n")
    assert out == f"{target}: no marker"
    assert files.mock_calls == [call.read_text(target)]


def test_markers_reports_a_mixed_list_without_short_circuiting(tmp_path, capsys):
    """An obvious edge case the plan's behaviours don't spell out (Step 1b):
    a found marker and an absent path in the same call must not make the
    command stop at the first miss — every path given is answered, in
    order."""
    found = tmp_path / "found.py"
    found.write_text('__version__ = "3.0.0"\n')
    missing = tmp_path / "missing.py"

    exit_code = commit_builder.main(["markers", str(found), str(missing)])

    assert exit_code == 0
    lines = capsys.readouterr().out.strip("\n").split("\n")
    assert len(lines) == 2
    assert "3.0.0" in lines[0]
    assert lines[1] == f"{missing}: no marker"


def test_markers_base_names_a_file_that_gained_a_marker(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "core").mkdir()
    base = _base_sha(tmp_path)
    gained = tmp_path / "core/gained.py"
    gained.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "core/gained.py")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    out = capsys.readouterr().out
    assert "core/gained.py" in out
    assert "no marker" in out
    assert "1.0.0" in out


def test_markers_base_names_a_file_that_lost_its_marker(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "core").mkdir()
    losing = tmp_path / "core/losing.py"
    losing.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "core/losing.py")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add losing.py"], check=True,
    )
    base = _base_sha(tmp_path)
    losing.write_text('# no marker anymore\n')
    _stage(tmp_path, "core/losing.py")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    out = capsys.readouterr().out
    assert "core/losing.py" in out
    assert "1.0.0" in out
    assert "no marker" in out


def test_markers_base_names_a_file_whose_semver_changed(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "core").mkdir()
    bumped = tmp_path / "core/bumped.py"
    bumped.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "core/bumped.py")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add bumped.py"], check=True,
    )
    base = _base_sha(tmp_path)
    bumped.write_text('__version__ = "2.0.0"\n')
    _stage(tmp_path, "core/bumped.py")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    out = capsys.readouterr().out
    assert "core/bumped.py" in out
    assert "1.0.0" in out
    assert "2.0.0" in out


def test_markers_base_reports_nothing_and_exits_zero_when_nothing_changed(tmp_path, capsys):
    _init_repo(tmp_path)
    base = _base_sha(tmp_path)

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code == 0
    assert capsys.readouterr().out == ""


def test_markers_base_is_silent_when_content_changed_but_the_marker_did_not(tmp_path, capsys):
    """The rule is about the marker being edited, not the file changing at
    all — a docstring edit above an unmoved `__version__` line is not a
    moved marker."""
    _init_repo(tmp_path)
    steady = tmp_path / "steady.py"
    steady.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "steady.py")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add steady.py"], check=True,
    )
    base = _base_sha(tmp_path)
    steady.write_text('"""an unrelated docstring edit"""\n__version__ = "1.0.0"\n')
    _stage(tmp_path, "steady.py")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code == 0
    assert capsys.readouterr().out == ""


def test_markers_refuses_combining_base_with_explicit_paths(tmp_path, capsys):
    _init_repo(tmp_path)
    base = _base_sha(tmp_path)

    exit_code = commit_builder.main(
        ["--repo", str(tmp_path), "markers", "--base", base, "some/path.py"]
    )

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "commit_builder:" in err


def test_markers_refuses_with_neither_base_nor_paths(tmp_path, capsys):
    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers"])

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "commit_builder:" in err


def test_markers_base_refuses_an_unresolvable_ref_through_main(tmp_path, capsys):
    _init_repo(tmp_path)

    exit_code = commit_builder.main(
        ["--repo", str(tmp_path), "markers", "--base", "not-a-real-ref"]
    )

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "commit_builder:" in err
    assert "not-a-real-ref" in err


@pytest.mark.parametrize("place", ["no-repository", "missing", "a-file"])
def test_markers_base_with_a_repo_that_cannot_answer_exits_1_names_the_ref_and_no_traceback(
    tmp_path, capsys, place
):
    (tmp_path / "no-repository").mkdir()
    (tmp_path / "a-file").write_text("text\n")

    exit_code = commit_builder.main(
        ["--repo", str(tmp_path / place), "markers", "--base", "no-such-ref"]
    )

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "no-such-ref" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("place", ["no-repository", "missing", "a-file"])
def test_markers_of_a_path_asks_git_nothing_so_a_repo_that_cannot_answer_changes_nothing(
    tmp_path, capsys, place
):
    (tmp_path / "no-repository").mkdir()
    (tmp_path / "a-file").write_text("text\n")
    target = tmp_path / "tool.py"
    target.write_text('__version__ = "1.0.0"\n')

    exit_code = commit_builder.main(["--repo", str(tmp_path / place), "markers", str(target)])

    assert exit_code == 0
    assert capsys.readouterr().out == f"{target}: python line 1 semver 1.0.0\n"


def test_markers_with_explicit_paths_and_no_base_is_unchanged(tmp_path, capsys):
    """Guardrail: station 1's surface is untouched by `--base`'s arrival."""
    target = tmp_path / "a.py"
    target.write_text('__version__ = "1.0.0"\n')

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert f"{target}: python line 1 semver 1.0.0" in out


# ── code-integrity — the changed set is discovered, so it is not all text ───
# station `2026-09-08_the-builder-answers-what-a-branch-moved`. `markers
# <paths>` is handed its files by a caller; `--base` **walks the files
# changed** between the ref and the working tree (task 2's intent), so it
# meets whatever the branch touched — a PNG, a `.ico`, a latin-1 fixture. A
# file that is not decodable text carries no version marker in any of
# `MARKER_FORMS`, so it is "no marker" on both sides and did not move.
# Reached-when 2 makes the exit code load-bearing — "usable as a gate without
# parsing output" — and `languages/python/errors_logging.md` § The cut binds
# the entry point: "Never a traceback."

def _write_binary(path: Path) -> None:
    path.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00not utf-8")


def test_markers_base_survives_a_binary_file_in_the_changed_set(tmp_path, capsys):
    """Reached-when 2: a branch that added an image and moved no marker is
    clean — no names, exit 0 — not a traceback out of `main()`."""
    _init_repo(tmp_path)
    base = _base_sha(tmp_path)
    _write_binary(tmp_path / "logo.png")
    _stage(tmp_path, "logo.png")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code == 0
    assert capsys.readouterr().out == ""


def test_markers_base_still_names_a_moved_marker_beside_a_binary_file(tmp_path, capsys):
    """The undecodable file must not stop the walk before the file that did
    move — `_moved_markers` reports every path in the changed set, and git's
    order puts `logo.png` first."""
    _init_repo(tmp_path)
    (tmp_path / "core").mkdir()
    bumped = tmp_path / "core/zz_bumped.py"
    bumped.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "core/zz_bumped.py")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add zz_bumped.py"],
        check=True,
    )
    base = _base_sha(tmp_path)
    _write_binary(tmp_path / "logo.png")
    bumped.write_text('__version__ = "2.0.0"\n')
    _stage(tmp_path, "logo.png", "core/zz_bumped.py")

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    out = capsys.readouterr().out
    assert "zz_bumped.py: 1.0.0 -> 2.0.0" in out
    assert "logo.png" not in out


# ── a binary in a branch's diff — every commit on the branch walks it ───────
# example-0615e7 `2026-09-23_the-native-shell` deferred six tasks on this: the branch
# marker guard reads each changed path through `read_marker_semver`, so the
# first binary the branch added (`example-0615e7-mac/icon.icns`) ended every commit
# with a `UnicodeDecodeError`. Not decodable is "no marker", on every caller.

def test_a_feature_commit_that_adds_a_binary_file_lands(tmp_path):
    main_branch = _init_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(tmp_path), "branch", "-M", main_branch, "main"], check=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "checkout", "-q", "-b", "feature"], check=True,
    )
    _write_binary(tmp_path / "icon.icns")

    assert _product_commit(tmp_path, "icon.icns") == 0


def test_markers_answers_no_marker_for_a_binary_path(tmp_path, capsys):
    target = tmp_path / "logo.png"
    _write_binary(target)

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    assert f"{target}: no marker" in capsys.readouterr().out


# ── code-integrity — "between `<ref>` and the working tree" means the tree ──
# Task 2's intent names the working tree, not the index; every task-2 test
# above stages its edit, so the unstaged half of that phrase is unproven.

def test_markers_base_names_an_unstaged_working_tree_marker_edit(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "core").mkdir()
    bumped = tmp_path / "core/bumped.py"
    bumped.write_text('__version__ = "1.0.0"\n')
    _stage(tmp_path, "core/bumped.py")
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add bumped.py"], check=True,
    )
    base = _base_sha(tmp_path)
    bumped.write_text('__version__ = "1.1.0"\n')  # edited, never staged

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    assert "bumped.py: 1.0.0 -> 1.1.0" in capsys.readouterr().out


def test_advance_lands_a_two_parent_merge_of_the_ref_into_the_branch(tmp_path):
    # CP-115.
    main_branch, git = _advance_repo(tmp_path)
    feature_before = git("rev-parse", "HEAD").stdout.strip()
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    main_tip = git("rev-parse", main_branch).stdout.strip()
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").stdout.split()
    assert parents[1:] == [feature_before, main_tip]
    assert git("rev-parse", main_branch).stdout.strip() == main_tip  # main did not move


def test_advance_makes_a_merge_commit_even_when_the_branch_could_fast_forward(tmp_path):
    # CP-115: the branch has no commits of its own — a plain merge would fast-forward.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").stdout.split()
    assert len(parents) == 3


def test_advance_message_is_the_merge_shape_pointed_into_the_branch(tmp_path):
    # CP-116.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    main_tip = git("rev-parse", main_branch).stdout.strip()
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert body.startswith(f"merge: {main_branch} → feature — take {main_branch}'s advance")
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        f"Merge-Authorized: Developer — takes {main_branch} at {main_tip}",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


def test_advance_message_carries_no_role_directional_or_provenance_lines(tmp_path):
    # CP-116.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert "Role:" not in body
    assert "Shukuba:" not in body
    assert "Finish-line:" not in body
    assert "Michi:" not in body
    assert "Skill-Version:" not in body
    assert "Prompt-Version:" not in body
    assert "Workflow-Version:" not in body


def test_advance_omits_co_authored_by_and_claude_session_when_not_given(tmp_path):
    # CP-116.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "advance", "--from", main_branch,
        "--actor", "developer", "--surface", "Claude Code",
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert "Co-Authored-By:" not in body
    assert "Claude-Session:" not in body


@pytest.mark.parametrize("actor,role", AGENT_ROLE.items())
def test_every_commit_actor_may_authorize_an_advance(tmp_path, actor, role):
    # CP-117.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch, actor=actor))

    assert exit_code == 0
    assert f"Merge-Authorized: {role} — takes {main_branch} at" in _commit_body(tmp_path)


def test_an_interactive_advance_may_be_authorized_by_product(tmp_path):
    # CP-117.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "advance", "--from", main_branch,
        "--authorizer", "Product", "--surface", "Claude Code",
    ])

    assert exit_code == 0
    assert f"Merge-Authorized: Product — takes {main_branch} at" in _commit_body(tmp_path)


def test_advance_refuses_an_unknown_actor_and_an_unknown_authorizer(tmp_path, capsys):
    # CP-117.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")
    head_before = git("rev-parse", "HEAD").stdout.strip()
    index_before = git("diff", "--cached", "--name-only").stdout

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch, actor="bogus"))

    assert exit_code == 1
    assert "bogus" in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before
    assert git("diff", "--cached", "--name-only").stdout == index_before
    assert git("status", "--porcelain").stdout.strip() == ""

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "advance", "--from", main_branch,
        "--authorizer", "Nobody", "--surface", "Claude Code",
    ])

    assert exit_code == 1
    assert "Nobody" in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before
    assert git("status", "--porcelain").stdout.strip() == ""


def test_merge_still_refuses_a_developer_authorizer_after_advance_exists(tmp_path):
    # CP-117 — the merge verb itself is unchanged by this task.
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("checkout", "-q", "-b", "feature")
    (tmp_path / "feature.txt").write_text("feature\n")
    git("add", "feature.txt")
    git("commit", "-q", "-m", "feature: add a thing")
    git("checkout", "-q", main_branch)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the feature",
        "--branch-commits", "feature: add a thing",
        "--actor", "developer",
        "--merge-context", "manual",
        "--surface", "Claude Code",
    ])

    assert exit_code != 0


def test_advance_with_nothing_to_take_exits_zero_and_commits_nothing(tmp_path, capsys):
    # CP-118.
    main_branch, git = _advance_repo(tmp_path)
    head_before = git("rev-parse", "HEAD").stdout.strip()
    short = git("rev-parse", "--short", main_branch).stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    assert (
        capsys.readouterr().out.strip()
        == f"commit_builder: feature already holds {main_branch} ({short}) — nothing to take"
    )
    assert git("rev-parse", "HEAD").stdout.strip() == head_before


def test_advance_refuses_on_a_detached_head(tmp_path, capsys):
    # CP-119.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", "--detach", "feature")
    head_before = git("rev-parse", "HEAD").stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 1
    assert "detached" in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before
