"""Tests of `commit_builder.py`: the staged-set guard and its staging flags."""

from __future__ import annotations

import subprocess
import sys

import pytest

import kensai.entrypoints.commit_builder as builder_package
from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    BUILDER,
    CO_AUTHORED_BY,
    _commit_body,
    _git_raw,
    _init_repo,
    _main_in_instance,
    _name_status,
    _tracked_paths,
    _working_tree_clean,
)


def test_observed_incident_refuses(tmp_path, capsys):
    # The exact recorded incident: a concurrent session stages a foreign file
    # (a raw `git add`, nothing to do with this call), then the builder runs
    # with --add naming only its own file. Before the guard this committed
    # both, silently. The guard must refuse, make no commit, and name the
    # foreign path.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    (tmp_path / "own.txt").write_text("mine\n")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    stderr = capsys.readouterr().err
    assert "foreign.txt" in stderr


def test_empty_marker_sweep_refuses(tmp_path, capsys):
    # The empty-marker shape (nothing named, --allow-empty — the closing
    # marker every development-implementation run makes) with a
    # foreign file pre-staged: before the guard this swept the foreign file
    # into a commit that claimed to be empty. The guard must refuse it too.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: <key> — implementation complete",
        "--actor", "developer",
        "--allow-empty",
        "--directional", "Shukuba: proto — progress: closing marker",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    stderr = capsys.readouterr().err
    assert "foreign.txt" in stderr


def test_declared_prestage_commits_rename_and_added_file(tmp_path):
    # The sanctioned pre-stage pattern: a rename staged by `git mv`, declared
    # via --staged with both halves, plus an --add file for something else
    # edited in the same commit — exit 0; the commit contains the rename AND
    # the added file; nothing else.
    _init_repo(tmp_path)
    (tmp_path / "old.md").write_text("content\n")
    _git_raw(tmp_path, "add", "old.md")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed old.md")
    _git_raw(tmp_path, "mv", "old.md", "new.md")
    (tmp_path / "extra.txt").write_text("extra\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: retire old -> new",
        "--actor", "pm",
        "--staged", "old.md", "new.md",
        "--add", "extra.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "new.md" in tracked
    assert "old.md" not in tracked
    assert "extra.txt" in tracked
    assert "seed.txt" in tracked  # the repo's untouched pre-existing file


def test_directory_prefix_coverage_commits_folder_move(tmp_path):
    # A `git mv` of a whole folder, declared as --staged <old-folder>
    # <new-folder> (not every file underneath, one entry per side) — commits.
    _init_repo(tmp_path)
    folder = tmp_path / "docs" / "proposals" / "x"
    folder.mkdir(parents=True)
    (folder / "plan.md").write_text("plan\n")
    _git_raw(tmp_path, "add", "docs")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed docs/proposals/x")
    _git_raw(tmp_path, "mv", "docs/proposals/x", "docs/proposals/y")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: retire docs/proposals/x -> y",
        "--actor", "pm",
        "--staged", "docs/proposals/x", "docs/proposals/y",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "docs/proposals/y/plan.md" in tracked
    assert "docs/proposals/x/plan.md" not in tracked


def test_directory_prefix_requires_slash_boundary_not_string_prefix(tmp_path, capsys):
    # A prefix that matches only as a string, not at a `/` boundary
    # (--staged docs/prop against docs/proposals/x/plan.md), must NOT cover —
    # the guard refuses instead of silently treating a string-prefix hit as
    # a real directory declaration.
    _init_repo(tmp_path)
    folder = tmp_path / "docs" / "proposals" / "x"
    folder.mkdir(parents=True)
    (folder / "plan.md").write_text("plan\n")
    _git_raw(tmp_path, "add", "docs")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed docs/proposals/x")
    _git_raw(tmp_path, "mv", "docs/proposals/x", "docs/proposals/y")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: retire docs/proposals/x -> y",
        "--actor", "pm",
        "--staged", "docs/prop", "docs/proposals/y",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    stderr = capsys.readouterr().err
    assert "docs/proposals/x/plan.md" in stderr


def test_directory_prefix_with_trailing_slash_covers(tmp_path):
    # The same folder move, declared with the trailing slash a caller naturally
    # types for a directory. `docs/proposals/x/` names exactly what
    # `docs/proposals/x` names, so it covers the same staged paths — before this
    # was fixed the guard built `docs/proposals/x//` and matched nothing, so the
    # declaration was rejected as matching-nothing AND its paths reported
    # undeclared: two refusals for one correct call.
    _init_repo(tmp_path)
    folder = tmp_path / "docs" / "proposals" / "x"
    folder.mkdir(parents=True)
    (folder / "plan.md").write_text("plan\n")
    _git_raw(tmp_path, "add", "docs")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed docs/proposals/x")
    _git_raw(tmp_path, "mv", "docs/proposals/x", "docs/proposals/y")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: retire docs/proposals/x -> y",
        "--actor", "pm",
        "--staged", "docs/proposals/x/", "docs/proposals/y/",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "docs/proposals/y/plan.md" in tracked
    assert "docs/proposals/x/plan.md" not in tracked


def test_staged_declaration_matching_nothing_refuses(tmp_path, capsys):
    # --staged <path> where nothing is staged at or under <path> — a stale or
    # wrong declaration (the move it names never happened) — refuses, names
    # the declaration, and makes no commit. Distinct from the uncovered-path
    # case: here the caller's OWN --add file is fully covered, but the
    # declared --staged path is a dangling promise.
    _init_repo(tmp_path)
    (tmp_path / "own.txt").write_text("mine\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--staged", "never-moved.md",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    stderr = capsys.readouterr().err
    assert "never-moved.md" in stderr
    assert "match" in stderr.lower()


def test_take_index_accepts_whole_index(tmp_path):
    # The escape hatch really is whole-index acceptance, not a softer check:
    # the foreign pre-staged file again, builder called with --take-index and
    # its own --add file — exit 0, the commit contains BOTH.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    (tmp_path / "own.txt").write_text("mine\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--take-index",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    names = _name_status(tmp_path)
    assert "A\tforeign.txt" in names
    assert "A\town.txt" in names


def test_take_index_composes_with_allow_empty_marker(tmp_path):
    # --take-index + clean index + --allow-empty → an empty commit, exactly
    # as the clean-marker case; the hatch does not manufacture content.
    _init_repo(tmp_path)  # clean tree, nothing staged

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: <key> — implementation complete",
        "--actor", "developer",
        "--take-index",
        "--allow-empty",
        "--directional", "Shukuba: proto — progress: closing marker",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    diff = subprocess.run(
        ["git", "-C", str(tmp_path), "diff", "--stat", "HEAD~1", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert diff == ""


def test_refusal_names_staged_and_take_index_and_stop_and_look(tmp_path, capsys):
    # The refusal is actionable — pinned, not hoped. It must list every
    # uncovered staged path and name both ways out BY FLAG NAME (--staged,
    # --take-index), plus the third possibility: if the path is not yours,
    # stop and look, another session staged it.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    (tmp_path / "own.txt").write_text("mine\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    stderr = capsys.readouterr().err
    assert "--staged" in stderr
    assert "--take-index" in stderr
    assert "stop and look" in stderr.lower()


def test_unmigrated_mover_shape_refuses_actionably(tmp_path, capsys):
    # A journey mover's `git mv <file>` followed by the builder with NO
    # staging flags at all — the shape the retire skills were written against
    # before they declared their renames, and the shape any hand-driven `git
    # mv` + builder call still has. Whoever hits the refusal must be able to
    # fix the call in one step without reading the builder's source: both
    # rename halves named, both remedies offered. (The migrated shape — a
    # `--staged` naming both halves — is
    # `skills/scrum-master/.claude/skills/shukuba-retire/SKILL.md` Step 5, covered below by
    # test_declared_prestage_of_a_non_ascii_rename_commits.)
    _init_repo(tmp_path)
    (tmp_path / "thing.md").write_text("content\n")
    _git_raw(tmp_path, "add", "thing.md")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed thing.md")
    (tmp_path / "trail").mkdir()
    _git_raw(tmp_path, "mv", "thing.md", "trail/thing.md")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "retire: thing -> trail/",
        "--role", "Product",
        "--directional", "Shukuba: thing — progress: reached, retired to trail",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    stderr = capsys.readouterr().err
    assert "thing.md" in stderr
    assert "trail/thing.md" in stderr
    assert "--staged" in stderr
    assert "--take-index" in stderr


def test_refusal_unstages_its_own_path_and_leaves_a_foreign_one_staged(tmp_path):
    # HEAD unchanged, and the builder's own --add staging is put back, so the
    # next commit in this checkout cannot pick it up. What another session
    # staged is not the call's to touch.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    (tmp_path / "own.txt").write_text("mine\n")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    staged = set(_git_raw(tmp_path, "diff", "--cached", "--name-only").split())
    assert staged == {"foreign.txt"}


def test_guard_and_hatch_absent_from_merge_parser(tmp_path):
    # The merge op takes neither --staged nor --take-index and performs no
    # staged-set check — the guard and the hatch exist only on the commit
    # path.
    with pytest.raises(SystemExit):
        commit_builder.main([
            "--repo", str(tmp_path),
            "merge",
            "--branch", "feature",
            "--target-branch", "main",
            "--description", "thing",
            "--staged", "x",
            "--actor", "pm",
            "--merge-context", "manual",
            "--surface", "Claude Code",
            "--co-authored-by", CO_AUTHORED_BY,
        ])


def test_module_and_flag_help_state_the_boundaries():
    # The guard only reads once; the private index is what keeps a late stage
    # out. --take-index waives both. A later reader must find each stated.
    proc = subprocess.run(
        [sys.executable, str(BUILDER), "commit", "--help"],
        capture_output=True, text=True, check=True,
    )
    help_text = proc.stdout.lower()
    assert "--staged" in help_text
    assert "--take-index" in help_text
    combined = ((builder_package.__doc__ or "").lower() + help_text).replace("**", "")
    words = " ".join(combined.split())
    assert "stays out of the commit and stays staged" in words
    assert "puts back every index entry" in words
    assert "waive" in words


def test_end_to_end_merge_omits_line(tmp_path):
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
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert "Skill-Version:" not in body


# ── Task 2: repeated staging flags accumulate instead of keeping the last ───
# `--add`, `--rm`, `--staged`, and `--branch-commits` were all `nargs="*"`
# with the plain `store` action, so a repeated flag silently replaced the
# earlier occurrence — the caller's dropped paths were never staged, never
# committed, and nothing failed (the trap
# `core/doctrine/governance/commit_via_builder.md` documents in prose).
# The staged-set guard (Task 1) cannot catch this: a dropped path is simply
# absent from the index, so the declaration and the staged set stay
# consistent while the commit is silently partial. Both call shapes must now
# be correct: `--add a b` and `--add a --add b` both stage `a` and `b`.

def test_repeated_add_flags_accumulate_and_commit_both(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("a\n")
    (tmp_path / "b.txt").write_text("b\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: add both via repeated flags",
        "--actor", "developer",
        "--add", "a.txt",
        "--add", "b.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    names = _name_status(tmp_path)
    assert "A\ta.txt" in names
    assert "A\tb.txt" in names
    assert _working_tree_clean(tmp_path)


def test_repeated_rm_flags_stage_both_deletions(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "x.txt").write_text("x\n")
    (tmp_path / "y.txt").write_text("y\n")
    _git_raw(tmp_path, "add", "x.txt", "y.txt")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed x.txt + y.txt")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: remove both via repeated flags",
        "--actor", "developer",
        "--rm", "x.txt",
        "--rm", "y.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    names = _name_status(tmp_path)
    assert "D\tx.txt" in names
    assert "D\ty.txt" in names


def test_repeated_staged_flags_declare_both_for_the_guard(tmp_path):
    # Both --staged occurrences must accumulate so the guard sees both
    # declarations — otherwise a rename declared across two --staged flags
    # would refuse on whichever half the earlier occurrence dropped.
    _init_repo(tmp_path)
    (tmp_path / "old.md").write_text("content\n")
    _git_raw(tmp_path, "add", "old.md")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed old.md")
    _git_raw(tmp_path, "mv", "old.md", "new.md")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: retire old -> new",
        "--actor", "pm",
        "--staged", "old.md",
        "--staged", "new.md",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "new.md" in tracked
    assert "old.md" not in tracked


def test_a_repo_that_is_a_subdirectory_declares_paths_relative_to_it(tmp_path):
    # `git -C <sub> add x` stages `<sub>/x`, but the staged set is read back
    # from the repo root — so a declaration relative to --repo must be read
    # the same way, or every commit from a product inside the instance repo
    # is refused (product-skeleton, tracker17, 2026-10-07).
    _init_repo(tmp_path)
    product = tmp_path / "products" / "demo"
    (product / "tests").mkdir(parents=True)
    (product / "main.py").write_text("print()\n")
    (product / "tests" / "conftest.py").write_text("\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(product),
        "commit",
        "--subject", "skeleton: demo",
        "--role", "Product",
        "--add", "main.py", "tests/conftest.py",
        "--directional", "Finish-line: none",
        "--surface", "product-skeleton",
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "products/demo/main.py" in tracked
    assert "products/demo/tests/conftest.py" in tracked


def test_a_subdirectory_repo_still_refuses_staged_work_outside_it(tmp_path):
    # The prefix applies to declarations only: the guard still reads the
    # whole index, so another session's staged file elsewhere is refused.
    _init_repo(tmp_path)
    product = tmp_path / "products" / "demo"
    product.mkdir(parents=True)
    (product / "main.py").write_text("print()\n")
    (tmp_path / "foreign.md").write_text("someone else's\n")
    _git_raw(tmp_path, "add", "foreign.md")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(product),
        "commit",
        "--subject", "skeleton: demo",
        "--role", "Product",
        "--add", "main.py",
        "--directional", "Finish-line: none",
        "--surface", "product-skeleton",
    ])

    assert exit_code != 0
    assert "products/demo/main.py" not in _tracked_paths(tmp_path)


def test_repeated_branch_commits_flags_land_both_dash_lines(tmp_path):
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
        "--branch-commits", "l1",
        "--branch-commits", "l2",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert "-> l1" in body
    assert "-> l2" in body


def test_single_flag_multi_path_form_unchanged(tmp_path):
    # The plan's rationale asserts an existing test already pins `--add a b`
    # (multiple paths under one flag occurrence) — verified false this
    # session (no call site in the pre-existing suite passed more than one
    # path in a single --add/--rm occurrence). Added directly so the
    # behaviour — still correct, and the documented house style — has real
    # coverage instead of an assumed one (Implementer Review Notes).
    _init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("a\n")
    (tmp_path / "b.txt").write_text("b\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: add both via one flag",
        "--actor", "developer",
        "--add", "a.txt", "b.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    names = _name_status(tmp_path)
    assert "A\ta.txt" in names
    assert "A\tb.txt" in names
