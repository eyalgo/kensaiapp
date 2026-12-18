"""Tests of `commit_builder.py`: the closing marker, `check-directional` and the changelog guard."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import call

import pytest

from kensai.entrypoints.commit_builder import commit_builder
from kensai.domain.commit_builder.branch_observer import GitBranchObserver

from test_adapters_git_committed_reads import commit_paths
from test_commit_builder_support import (
    _CL_BASE,
    _CL_CONTROL_BRANCH,
    _CL_REFUSAL_PREFIX,
    _CL_WITH_ENTRY,
    _REFUSAL_PREFIX,
    _cl_argv,
    _cl_assert_landed,
    _cl_git,
    _cl_repo,
    _cl_run,
    _cl_state,
    _commit_argv,
    _commit_body,
    _git_out,
    _head,
    _init_repo,
    _real_collaborators,
    _versioned,
)


# ── a closing marker is committed as any empty commit is (CP-2217) ──────────

CLOSING_KEY = "2026-11-28_x"
CLOSING_SUBJECT = f"developer: {CLOSING_KEY} — implementation complete"


def _closing_repo(path: Path) -> Path:
    """A throwaway repo checked out on the change branch."""
    path.mkdir(parents=True, exist_ok=True)
    _init_repo(path)
    subprocess.run(["git", "-C", str(path), "checkout", "-q", "-b", CLOSING_KEY], check=True)
    return path


def _assert_one_empty_commit(repo: Path, before: str) -> None:
    assert _git_out(repo, "rev-parse", "HEAD~1").strip() == before.strip()
    assert _git_out(repo, "log", "-1", "--format=%s").strip() == CLOSING_SUBJECT
    assert _git_out(repo, "diff", "--name-only", "HEAD~1", "HEAD") == ""


def test_closing_marker_without_suite_lines_commits_empty(tmp_path):
    repo = _closing_repo(tmp_path / "repo")
    before = _head(repo)
    body = "\n".join([
        "Language resolution:", "- Python", "",
        "Step 1b review:", "- Design coverage: covered", "",
        "Deferred: task 2 — a blocked case — change_spec.md", "",
        "Developer Review Notes (vs tl_instruction.md):", "- none",
    ])

    code = commit_builder._main(
        _commit_argv(repo, "--allow-empty", "--body", body, subject=CLOSING_SUBJECT),
        **_real_collaborators(),
    )

    assert code == 0
    _assert_one_empty_commit(repo, before)
    committed = _commit_body(repo)
    for absent in ("Suite:", "Environment:", "Failing:", "Whole-suite run:"):
        assert absent not in committed


def test_closing_marker_commits_through_main_whatever_its_body_holds(tmp_path):
    repo = _closing_repo(tmp_path / "repo")
    before = _head(repo)
    body = "Suite: red\nEnvironment: unresolved — nothing"

    code = commit_builder.main(
        _commit_argv(repo, "--allow-empty", "--body", body, subject=CLOSING_SUBJECT))

    assert code == 0
    _assert_one_empty_commit(repo, before)
    assert "Suite: red" in _commit_body(repo)


# ── check-directional — a directional line judged without a commit, so a caller that commits
#    late (the seal, after its product merge) can refuse the line before anything lands. ──────

def test_check_directional_accepts_a_line_that_names_its_station(tmp_path, capsys):
    shukuba = tmp_path / "system" / "projects" / "tools" / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "2026-10-24_x.md").write_text("# x\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "check-directional",
        "--directional", "Shukuba: 2026-10-24_x — progress: sealed",
    ])

    assert exit_code == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("directional", [
    "Shukuba: progress: sealed 2026-10-24_x",
    "Shukuba: 2026-10-24_not-a-station — progress: sealed",
])
def test_check_directional_refuses_what_commit_refuses(tmp_path, capsys, directional):
    _init_repo(tmp_path)
    (tmp_path / "system" / "projects" / "tools").mkdir(parents=True)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "check-directional", "--directional", directional,
    ])
    checked = capsys.readouterr().err
    commit_exit = commit_builder.main([
        "--repo", str(tmp_path), "commit", "--subject", "pm: x", "--actor", "pm",
        "--add", "work.txt", "--directional", directional, "--surface", "Claude Code",
    ])

    assert exit_code == 1
    assert checked.startswith(_REFUSAL_PREFIX)
    assert commit_exit == 1
    assert capsys.readouterr().err == checked


def test_check_directional_changes_nothing(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "work.txt").write_text("work\n")
    status = ["git", "-C", str(tmp_path), "status", "--porcelain"]
    before = subprocess.run(status, capture_output=True, text=True, check=True).stdout

    commit_builder.main([
        "--repo", str(tmp_path), "check-directional",
        "--directional", "Shukuba: progress: x",
    ])

    assert subprocess.run(status, capture_output=True, text=True, check=True).stdout == before
_CL_WITH_RELEASED_ENTRY = (
    "# Changelog\n\n## [Unreleased]\n\n## [0.4.0]\n\n- old entry\n- late entry\n"
)


def _cl_assert_refused(repo: Path, before: tuple, code: int, out: str, err: str) -> None:
    assert code == 1
    assert out == ""
    assert err.startswith(_CL_REFUSAL_PREFIX)
    assert _cl_state(repo) == before


def _cl_missing_entry_text(branch: str = "feature") -> str:
    return (
        f"commit_builder: refusing to merge {branch} into main — the branch adds no entry "
        "under ## [Unreleased] in any CHANGELOG.md.\n"
        "  An entry counts when a commit the branch carries since it left main adds it under "
        "## [Unreleased], in a file named exactly CHANGELOG.md, and it is not blank and does "
        "not start with #.\n"
        f"  To merge, add the change's entry under ## [Unreleased] in a CHANGELOG.md and "
        f"commit it on {branch}.\n"
        "  If the merge changes nothing a user sees, pass --user-invisible \"<reason>\" "
        "instead, with a one-line reason the merge commit records.\n"
    )


def _cl_expect(tmp_path, capsys, name, *, base=(), branch, lands: bool, on_main=(), config=(),
               **options):
    """One scenario in its own repository, the same scenario under `--check-only` in an
    equivalent one (CP-1028: the same verdict and bytes, and nothing written), plus its refusing
    control in a third. `config` is repository-local Git configuration set before the run."""
    def built(suffix: str, edits) -> Path:
        made = _cl_repo(tmp_path, f"{name}{suffix}", base=base, branch=edits, on_main=on_main)
        for key, value in config:
            _cl_git(made, "config", key, value)
        return made

    repo = built("", branch)
    before = _cl_state(repo)
    merged = _cl_run(repo, capsys, **options)
    code, out, err = merged
    if lands:
        assert (code, err) == (0, ""), f"{name}: {err}"
        _cl_assert_landed(repo)
    else:
        _cl_assert_refused(repo, before, code, out, err)
        assert err == _cl_missing_entry_text()
    twin = built("-check", branch)
    twin_before = _cl_state(twin)
    assert _cl_run(twin, capsys, check=True, **options) == merged, f"{name}: --check-only"
    assert _cl_state(twin) == twin_before
    control = built("-control", _CL_CONTROL_BRANCH)
    control_before = _cl_state(control)
    code, out, err = _cl_run(control, capsys, **options)
    _cl_assert_refused(control, control_before, code, out, err)


def test_changelog_missing_entry_refuses_main_merge(tmp_path, capsys):
    repo = _cl_repo(tmp_path, "r", branch=(("w", "a.txt", "a\n"),))
    before = _cl_state(repo)

    code, out, err = _cl_run(repo, capsys)

    _cl_assert_refused(repo, before, code, out, err)
    assert err == _cl_missing_entry_text()
    for needle in ("feature", "CHANGELOG.md", "## [Unreleased]", "--user-invisible"):
        assert needle in err
    qualifying = _cl_repo(tmp_path, "q", base=(("CHANGELOG.md", _CL_BASE),),
                          branch=(("w", "CHANGELOG.md", _CL_WITH_ENTRY),))
    code, _, err = _cl_run(qualifying, capsys)
    assert (code, err) == (0, "")


def test_changelog_unreleased_addition_lands(tmp_path, capsys):
    scenarios = {
        "root": ((("CHANGELOG.md", _CL_BASE),), (("w", "CHANGELOG.md", _CL_WITH_ENTRY),)),
        "nested": (
            (("core/tools/CHANGELOG.md", _CL_BASE),),
            (("w", "core/tools/CHANGELOG.md", _CL_WITH_ENTRY),),
        ),
        "new": ((), (("w", "products/x/CHANGELOG.md", "## [Unreleased]\n\n- first\n"),)),
        "changed": (
            (("CHANGELOG.md", "## [Unreleased]\n\n- old\n"),),
            (("w", "CHANGELOG.md", "## [Unreleased]\n\n- rewritten\n"),),
        ),
        "several": (
            (("a/CHANGELOG.md", _CL_BASE), ("b/CHANGELOG.md", _CL_BASE)),
            (
                ("w", "a/CHANGELOG.md", _CL_WITH_RELEASED_ENTRY),
                ("w", "b/CHANGELOG.md", _CL_WITH_ENTRY),
            ),
        ),
        "spaces": (
            (("my dir/CHANGELOG.md", _CL_BASE),),
            (("w", "my dir/CHANGELOG.md", _CL_WITH_ENTRY),),
        ),
    }
    for name, (base, branch) in scenarios.items():
        _cl_expect(tmp_path, capsys, name, base=base, branch=branch, lands=True)


def test_changelog_released_addition_does_not_count(tmp_path, capsys):
    _cl_expect(tmp_path, capsys, "released", base=(("CHANGELOG.md", _CL_BASE),),
               branch=(("w", "CHANGELOG.md", _CL_WITH_RELEASED_ENTRY),), lands=False)
    _cl_expect(tmp_path, capsys, "unreleased", base=(("CHANGELOG.md", _CL_BASE),),
               branch=(("w", "CHANGELOG.md", _CL_WITH_ENTRY),), lands=True)


@pytest.mark.parametrize("name", ["NOTES.md", "changelog.md", "CHANGELOG.txt", "CHANGELOG.md.bak"])
def test_changelog_other_basenames_do_not_count(tmp_path, capsys, name):
    _cl_expect(tmp_path, capsys, "other", base=((name, _CL_BASE),),
               branch=(("w", name, _CL_WITH_ENTRY),), lands=False)


@pytest.mark.parametrize(
    "name,text",
    [
        ("whitespace", "# Changelog\n\n## [Unreleased]\n   \n\t\n\n## [0.4.0]\n\n- old entry\n"),
        ("heading", "# Changelog\n\n## [Unreleased]\n\n### Added\n\n## [0.4.0]\n\n- old entry\n"),
        ("no-section", "# Changelog\n\n- entry with no section\n"),
    ],
)
def test_changelog_only_blank_or_heading_additions_refuse(tmp_path, capsys, name, text):
    _cl_expect(tmp_path, capsys, name, base=(("CHANGELOG.md", "# Changelog\n"),),
               branch=(("w", "CHANGELOG.md", text),), lands=False)
    _cl_expect(tmp_path, capsys, f"{name}-ok", base=(("CHANGELOG.md", "# Changelog\n"),),
               branch=(("w", "CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n- real\n"),),
               lands=True)


@pytest.mark.parametrize(
    "name,text,lands",
    [
        ("trailing-space", "# Changelog\n\n## [Unreleased]  \n\n- e1\n", True),
        ("leading-space", "# Changelog\n\n ## [Unreleased]\n\n- e2\n", False),
        ("wrong-case", "# Changelog\n\n## [unreleased]\n\n- e3\n", False),
        ("after-release", "# Changelog\n\n## [Unreleased]\n\n## [0.4.0]\n\n- e4\n", False),
        ("after-h1", "# Changelog\n\n## [Unreleased]\n\n# Other\n\n- e5\n", False),
        ("under-h3", "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- e6\n", True),
        ("indented-text", "# Changelog\n\n## [Unreleased]\n\n   indented e7\n", True),
        ("indented-hash", "# Changelog\n\n## [Unreleased]\n\n  # e8\n", True),
        ("hash-start", "# Changelog\n\n## [Unreleased]\n\n#e9\n", False),
    ],
)
def test_changelog_literal_section_boundaries(tmp_path, capsys, name, text, lands):
    _cl_expect(tmp_path, capsys, name, base=(("CHANGELOG.md", "# Changelog\n"),),
               branch=(("w", "CHANGELOG.md", text),), lands=lands)


@pytest.mark.parametrize(
    "config",
    [(), (("diff.interHunkContext", "3"),),
     (("diff.interHunkContext", "3"), ("diff.suppressBlankEmpty", "true"))],
    ids=["default-diff", "inter-hunk-context", "suppress-blank-empty"],
)
def test_changelog_unchanged_lines_never_count_as_added(tmp_path, capsys, config):
    # CP-1024 counts added lines only, and an entry already present at the merge base is not one.
    # The branch adds a heading and a blank line on either side of an existing entry, so a diff
    # that fuses the two edits into one hunk shows the entry as context, never as added. The
    # repository's own diff configuration must not change the verdict.
    base = (("CHANGELOG.md",
             "# Changelog\n\n## [Unreleased]\n\n- existing entry\n\n## [0.4.0]\n\n- old\n"),)
    _cl_expect(
        tmp_path, capsys, "around-existing", base=base, config=config,
        branch=(("w", "CHANGELOG.md",
                 "# Changelog\n\n## [Unreleased]\n### Added\n- existing entry\n\n\n"
                 "## [0.4.0]\n\n- old\n"),),
        lands=False,
    )
    _cl_expect(
        tmp_path, capsys, "beside-existing", base=base, config=config,
        branch=(("w", "CHANGELOG.md",
                 "# Changelog\n\n## [Unreleased]\n### Added\n- existing entry\n- new entry\n\n"
                 "## [0.4.0]\n\n- old\n"),),
        lands=True,
    )
    # A blank unchanged line between the two edits still holds its place, so the entry after
    # it is read at its own line, not at the blank one above it.
    _cl_expect(
        tmp_path, capsys, "after-blank-context", base=base, config=config,
        branch=(("w", "CHANGELOG.md",
                 "# Changelog\n\n## [Unreleased]\n### Added\n- existing entry\n\n- new entry\n"
                 "## [0.4.0]\n\n- old\n"),),
        lands=True,
    )


def test_changelog_removal_or_pure_rename_does_not_count(tmp_path, capsys):
    two_entries = "## [Unreleased]\n\n- one\n- two\n"
    _cl_expect(tmp_path, capsys, "removed-entry", base=(("CHANGELOG.md", two_entries),),
               branch=(("w", "CHANGELOG.md", "## [Unreleased]\n\n- one\n"),), lands=False)
    _cl_expect(tmp_path, capsys, "removed-file", base=(("CHANGELOG.md", two_entries),),
               branch=(("rm", "CHANGELOG.md"),), lands=False)
    _cl_expect(tmp_path, capsys, "pure-move", base=(("docs/CHANGELOG.md", two_entries),),
               branch=(("mv", "docs/CHANGELOG.md", "CHANGELOG.md"),), lands=False)
    _cl_expect(tmp_path, capsys, "pure-rename-in", base=(("docs/NOTES.md", two_entries),),
               branch=(("mv", "docs/NOTES.md", "docs/CHANGELOG.md"),), lands=False)
    _cl_expect(
        tmp_path, capsys, "modified-rename", base=(("docs/CHANGELOG.md", two_entries),),
        branch=(
            ("mv", "docs/CHANGELOG.md", "CHANGELOG.md"),
            ("w", "CHANGELOG.md", two_entries + "- three\n"),
        ),
        lands=True,
    )


def test_changelog_only_named_branch_commits_count(tmp_path, capsys):
    old = (("CHANGELOG.md", "## [Unreleased]\n\n- old\n"),)
    _cl_expect(tmp_path, capsys, "old-entry", base=old, branch=_CL_CONTROL_BRANCH, lands=False)
    _cl_expect(tmp_path, capsys, "main-only", base=(("CHANGELOG.md", "## [Unreleased]\n"),),
               branch=_CL_CONTROL_BRANCH,
               on_main=(("w", "CHANGELOG.md", "## [Unreleased]\n\n- on main\n"),), lands=False)

    for check in (False, True):
        dirty = _cl_repo(tmp_path, f"dirty-{check}", base=(("CHANGELOG.md", "## [Unreleased]\n"),),
                         branch=_CL_CONTROL_BRANCH)
        (dirty / "CHANGELOG.md").write_text("## [Unreleased]\n\n- staged\n")
        _cl_git(dirty, "add", "CHANGELOG.md")
        (dirty / "seed.txt").write_text("unstaged\n")
        before = _cl_state(dirty)
        code, out, err = _cl_run(dirty, capsys, check=check)
        _cl_assert_refused(dirty, before, code, out, err)
        assert err == _cl_missing_entry_text()

    # The checkout is a third branch that itself holds an entry; the named branch decides.
    for check in (False, True):
        repo = _cl_repo(tmp_path, f"named-{check}", base=(("CHANGELOG.md", "## [Unreleased]\n"),),
                        branch=_CL_CONTROL_BRANCH)
        _cl_git(repo, "checkout", "-q", "-b", "entry", "main")
        (repo / "CHANGELOG.md").write_text("## [Unreleased]\n\n- on entry\n")
        _cl_git(repo, "commit", "-qam", "entry: write it")
        _cl_git(repo, "checkout", "-q", "-b", "side", "main")
        (repo / "docs").mkdir()
        (repo / "docs" / "CHANGELOG.md").write_text("## [Unreleased]\n\n- on side\n")
        _cl_git(repo, "add", "docs/CHANGELOG.md")
        _cl_git(repo, "commit", "-qm", "side: write it")
        before = _cl_state(repo)
        code, out, err = _cl_run(repo, capsys, branch="feature", check=check)
        assert code == 1 and out == "" and err == _cl_missing_entry_text()
        assert _cl_state(repo) == before
        code, _, err = _cl_run(repo, capsys, branch="entry", check=check)
        assert (code, err) == (0, "")
        if check:
            assert _cl_state(repo) == before
        else:
            _cl_assert_landed(repo, branch="entry", into="side")


def test_changelog_what_left_is_never_a_candidate(tmp_path, capsys):
    # The refusal is asserted through the plain entry point first, so the contract itself is what
    # fails on a builder without it, ahead of the observer seam below.
    plain = _cl_repo(
        tmp_path, "wl-plain", base=(("docs/what_left.md", "## [Unreleased]\n\n- item\n"),),
        branch=(("w", "docs/what_left.md", "## [Unreleased]\n\n- item\n- more\n"),),
    )
    plain_before = _cl_state(plain)
    code, out, err = _cl_run(plain, capsys)
    _cl_assert_refused(plain, plain_before, code, out, err)

    class Recording(GitBranchObserver):
        def __init__(self):
            super().__init__(commit_builder._index_git())
            self.read: list[str] = []

        def branch_file_lines(self, repo, branch, path):
            self.read.append(path)
            return super().branch_file_lines(repo, branch, path)

    repo = _cl_repo(
        tmp_path, "wl", base=(("docs/what_left.md", "## [Unreleased]\n\n- item\n"),),
        branch=(("w", "docs/what_left.md", "## [Unreleased]\n\n- item\n- more\n"),),
    )
    before = _cl_state(repo)
    observer = Recording()
    capsys.readouterr()

    code = commit_builder._main(_cl_argv(repo), **_real_collaborators(branch_observer=observer))

    captured = capsys.readouterr()
    _cl_assert_refused(repo, before, code, captured.out, captured.err)
    assert observer.read == []
    assert not (repo / "CHANGELOG.md").exists()


def test_changelog_user_invisible_lands_and_is_recorded(tmp_path, capsys):
    plain = _cl_repo(tmp_path, "plain", branch=_CL_CONTROL_BRANCH)
    code, _, err = _cl_run(plain, capsys)
    assert code == 1 and err.startswith(_CL_REFUSAL_PREFIX)

    repo = _cl_repo(tmp_path, "r", branch=_CL_CONTROL_BRANCH)
    code, _, err = _cl_run(repo, capsys, "--user-invisible", "test fixtures only",
                           commits=("feature: one", "feature: two"))
    assert (code, err) == (0, "")
    _cl_assert_landed(repo)
    lines = _cl_git(repo, "log", "-1", "--format=%B", "main").splitlines()
    assert lines[0] == "merge: feature → main — bring it in"
    assert lines[1:5] == [
        "", "-> feature: one", "-> feature: two", "User-invisible: test fixtures only",
    ]
    assert lines[5] == ""
    assert lines[6].startswith("Merge-Authorized: ")
    assert lines[7] == "Surface: Claude Code"

    bare = _cl_repo(tmp_path, "bare", branch=_CL_CONTROL_BRANCH)
    code, _, _ = _cl_run(bare, capsys, "--user-invisible", "no entries", commits=())
    assert code == 0
    assert _cl_git(bare, "log", "-1", "--format=%B", "main").splitlines()[1:3] == [
        "", "User-invisible: no entries",
    ]

    both = _cl_repo(tmp_path, "both", base=(("CHANGELOG.md", _CL_BASE),),
                    branch=(("w", "CHANGELOG.md", _CL_WITH_ENTRY),))
    code, _, _ = _cl_run(both, capsys, "--user-invisible", "also declared")
    assert code == 0
    assert "User-invisible: also declared" in _cl_git(both, "log", "-1", "--format=%B", "main")


def _cl_conflicted_repo(tmp_path: Path, name: str) -> Path:
    repo = _cl_repo(
        tmp_path, name, base=(("core/registry.md", "base row\n"),),
        branch=(("w", "core/registry.md", "feature row\n"),),
        on_main=(("w", "core/registry.md", "main row\n"),),
    )
    _versioned(repo / "core/doctrine.md", "1.42.0")
    _cl_git(repo, "add", "core/doctrine.md")
    _cl_git(repo, "commit", "-q", "-m", "seed the versioned file")
    return repo


def test_changelog_reason_survives_real_git_cleanup(tmp_path, capsys):
    padded = "  padded reason  "
    expected = f"User-invisible: {padded}"

    ordinary = _cl_repo(tmp_path, "ordinary", branch=_CL_CONTROL_BRANCH)
    _cl_git(ordinary, "config", "commit.cleanup", "strip")
    code, _, err = _cl_run(ordinary, capsys, "--user-invisible", padded)
    assert (code, err) == (0, "")
    assert expected in _cl_git(ordinary, "log", "-1", "--format=%B", "main").split("\n")
    assert _cl_git(ordinary, "log", "-1", "--format=%B", "main").count("\n" + expected + "\n") == 1

    bumped = _cl_conflicted_repo(tmp_path, "bumped")
    _cl_git(bumped, "config", "commit.cleanup", "strip")
    code, _, _ = _cl_run(bumped, capsys, "--user-invisible", padded,
                         "--bump", "core/doctrine.md=minor")
    assert code != 0 and (bumped / ".git" / "MERGE_HEAD").exists()
    (bumped / "core/registry.md").write_text("resolved row\n")
    _cl_git(bumped, "add", "core/registry.md")
    code, _, err = _cl_run(bumped, capsys, "--user-invisible", padded,
                           "--bump", "core/doctrine.md=minor")
    assert (code, err) == (0, "")
    _cl_assert_landed(bumped)
    body = _cl_git(bumped, "log", "-1", "--format=%B", "main")
    assert ("\n" + expected + "\n") in body
    assert 'version: "1.43.0"' in (bumped / "core/doctrine.md").read_text()
    bump_log = _cl_git(bumped, "log", "main", "--format=%s", "--", "core/doctrine.md")
    assert bump_log.count("merge:") == 1


def test_changelog_declaration_skips_diff_observation(tmp_path, capsys, monkeypatch):
    log = tmp_path / "git-calls.log"
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    real_git = shutil.which("git")
    shim = shim_dir / "git"
    shim.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$*" >> "{log}"\nexec "{real_git}" "$@"\n')
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim_dir}:{os.environ['PATH']}")

    def observed(repo, *extra, **options):
        log.write_text("")
        code, _, err = _cl_run(repo, capsys, *extra, **options)
        return code, err, log.read_text().splitlines()

    declared = _cl_repo(tmp_path, "declared", branch=_CL_CONTROL_BRANCH)
    code, err, calls = observed(declared, "--user-invisible", "nothing visible")
    assert (code, err) == (0, "")
    _cl_assert_landed(declared)
    assert not [
        call for call in calls
        if " diff " in f" {call} " or "cat-file" in call or " show " in f" {call} "
    ]

    off_main = _cl_repo(tmp_path, "off-main", branch=_CL_CONTROL_BRANCH)
    code, err, calls = observed(off_main, "--user-invisible", "nothing visible", target="elsewhere")
    assert code == 0
    assert not [call for call in calls if " diff " in f" {call} "]

    bumped = _cl_conflicted_repo(tmp_path, "bumped")
    code, _, calls = observed(bumped, "--user-invisible", "nothing visible",
                              "--bump", "core/doctrine.md=minor")
    assert not [call for call in calls if " diff " in f" {call} " and "main...feature" in call]

    # The control: with no declaration, the same shim does see the diff observation.
    undeclared = _cl_repo(tmp_path, "undeclared", branch=_CL_CONTROL_BRANCH)
    code, err, calls = observed(undeclared)
    assert code == 1
    assert [call for call in calls if " diff " in f" {call} "]


@pytest.mark.parametrize("target", ["main", "feature-x"])
@pytest.mark.parametrize("with_entry", [False, True])
def test_changelog_invalid_reason_refuses_without_effects(tmp_path, capsys, target, with_entry):
    base = (("CHANGELOG.md", _CL_BASE),) if with_entry else ()
    branch = (("w", "CHANGELOG.md", _CL_WITH_ENTRY),) if with_entry else _CL_CONTROL_BRANCH
    blank = (
        f"commit_builder: refusing to merge feature into {target} — --user-invisible was given "
        "a blank reason.\n  Give a one-line reason that says why the merge changes nothing a "
        "user sees.\n"
    )
    line_break = (
        f"commit_builder: refusing to merge feature into {target} — the --user-invisible "
        "reason contains a line break.\n  Give the reason on one line.\n"
    )
    cases = [("", blank), ("   ", blank), ("\t \t", blank), ("\n", blank), ("\r", blank),
             ("two\nlines", line_break), ("two\rlines", line_break)]
    for index, (reason, expected) in enumerate(cases):
        repo = _cl_repo(tmp_path, f"r{index}", base=base, branch=branch)
        before = _cl_state(repo)
        code, out, err = _cl_run(repo, capsys, "--user-invisible", reason, target=target)
        assert (code, out) == (1, "")
        assert err == expected
        assert _cl_state(repo) == before
        twin = _cl_repo(tmp_path, f"r{index}-check", base=base, branch=branch)
        twin_before = _cl_state(twin)
        assert _cl_run(twin, capsys, "--user-invisible", reason, target=target,
                       check=True) == (code, out, err)
        assert _cl_state(twin) == twin_before
    kept = _cl_repo(tmp_path, "kept", base=base, branch=branch)
    code, _, err = _cl_run(kept, capsys, "--user-invisible", "  kept as given  ", target=target)
    assert (code, err) == (0, "")
    stored = _cl_git(kept, "log", "-1", "--format=%B", "main")
    assert "\nUser-invisible:   kept as given  \n" in stored


def test_changelog_check_only_matches_merge_without_effects(tmp_path, capsys):
    default_base = (("CHANGELOG.md", _CL_BASE),)
    heading_only = "# Changelog\n\n## [Unreleased]\n\n### Added\n\n## [0.4.0]\n\n- old entry\n"
    removed = "# Changelog\n\n## [Unreleased]\n\n## [0.4.0]\n"
    indented = "# Changelog\n\n## [Unreleased]\n\n  indented line\n\n## [0.4.0]\n"
    entry = (("w", "CHANGELOG.md", _CL_WITH_ENTRY),)
    # name: (base, branch edits, extra argv, options)
    scenarios = {
        "missing": (default_base, _CL_CONTROL_BRANCH, (), {}),
        "entry": (default_base, entry, (), {}),
        "nested-with-space": (
            default_base, (("w", "sub dir/CHANGELOG.md", _CL_WITH_ENTRY),), (), {}),
        "released-only": (
            default_base, (("w", "CHANGELOG.md", _CL_WITH_RELEASED_ENTRY),), (), {}),
        "other-basename": (default_base, (("w", "NOTES.md", _CL_WITH_ENTRY),), (), {}),
        "heading-only": (default_base, (("w", "CHANGELOG.md", heading_only),), (), {}),
        "indented-line": (default_base, (("w", "CHANGELOG.md", indented),), (), {}),
        "removed-entry": (default_base, (("w", "CHANGELOG.md", removed),), (), {}),
        "pure-rename": (
            (("docs/NOTES.md", _CL_WITH_ENTRY),),
            (("mv", "docs/NOTES.md", "docs/CHANGELOG.md"),), (), {}),
        "what-left": (
            (("docs/what_left.md", "# left\n"),),
            (("w", "docs/what_left.md", _CL_WITH_ENTRY),), (), {}),
        "declared": (default_base, _CL_CONTROL_BRANCH, ("--user-invisible", "nothing visible"), {}),
        "blank": (default_base, _CL_CONTROL_BRANCH, ("--user-invisible", "  "), {}),
        "line-break": (default_base, _CL_CONTROL_BRANCH, ("--user-invisible", "a\nb"), {}),
        "off-main": (default_base, _CL_CONTROL_BRANCH, (), {"target": "elsewhere"}),
        "off-main-blank": (
            default_base, _CL_CONTROL_BRANCH, ("--user-invisible", ""), {"target": "elsewhere"}),
    }
    verdicts = set()
    for name, (base, branch, extra, options) in scenarios.items():
        pair = []
        for kind in ("merge", "check"):
            repo = _cl_repo(tmp_path, f"{name}-{kind}", base=base, branch=branch)
            hook = repo / ".git" / "hooks" / "pre-merge-commit"
            hook.write_text("#!/bin/sh\ntouch .git/hook-ran\n")
            hook.chmod(0o755)
            before = _cl_state(repo)
            ran = _cl_run(repo, capsys, *extra, check=kind == "check", **options)
            pair.append((repo, before, ran))
        (merge_repo, _, merged), (check_repo, check_before, checked) = pair
        assert checked == merged, name
        verdicts.add(merged[0])
        assert _cl_state(check_repo) == check_before
        assert not (check_repo / ".git" / "hook-ran").exists()
        if merged[0] == 0:
            _cl_assert_landed(merge_repo)
            assert (merge_repo / ".git" / "hook-ran").exists()
            assert _cl_git(check_repo, "rev-list", "--merges", "-n", "1", "main") == ""
    assert verdicts == {0, 1}


# ── the order of the refusals, git that cannot compare a branch, a host with no git ─────────

@pytest.mark.parametrize("extra, first", [
    (("--user-invisible", " ", "--bump", "absent.md=minor"), "unusable --bump"),
    (("--user-invisible", " "), "given a blank reason"),
    ((), "the branch adds no entry"),
])
def test_the_three_refusals_keep_their_order(tmp_path, capsys, extra, first):
    repo = _cl_repo(tmp_path, "r", branch=_CL_CONTROL_BRANCH)
    before = _cl_state(repo)

    code, out, err = _cl_run(repo, capsys, *extra)

    assert (code, out) == (1, "")
    assert first in err
    others = ("unusable --bump", "given a blank reason", "the branch adds no entry")
    assert not [text for text in others if text != first and text in err]
    assert _cl_state(repo) == before


def _cl_unresolved(repo: Path, argv: list[str]) -> list[str]:
    return [*argv[:argv.index("--branch")], "--branch", "nosuch", *argv[argv.index("--branch") + 2:]]


def _cl_dash_branch(repo: Path, argv: list[str]) -> list[str]:
    at = argv.index("--branch")
    return [*argv[:at], "--branch=-x", *argv[at + 2:]]


def _cl_no_merge_base(repo: Path, argv: list[str]) -> list[str]:
    _cl_git(repo, "checkout", "-q", "--orphan", "lone")
    (repo / "lone.txt").write_text("lone\n")
    _cl_git(repo, "add", "-A")
    _cl_git(repo, "commit", "-q", "-m", "lone")
    _cl_git(repo, "checkout", "-q", "main")
    at = argv.index("--branch")
    return [*argv[:at], "--branch", "lone", *argv[at + 2:]]


def _cl_no_local_main(repo: Path, argv: list[str]) -> list[str]:
    _cl_git(repo, "branch", "-m", "main", "trunk")
    return argv


def _cl_repo_swapped(target: Path):
    def swap(repo: Path, argv: list[str]) -> list[str]:
        at = argv.index("--repo")
        return [*argv[:at + 1], str(target), *argv[at + 2:]]
    return swap


@pytest.mark.parametrize("case", [
    "unresolved", "dash-branch", "no-merge-base", "no-local-main", "absent-repo", "file-repo",
    "no-repository",
])
def test_check_only_passes_a_branch_git_cannot_compare(tmp_path, capsys, case):
    repo = _cl_repo(tmp_path, "r", branch=_CL_CONTROL_BRANCH)
    (tmp_path / "a-file").write_text("not a folder\n")
    (tmp_path / "plain").mkdir()
    shape = {
        "unresolved": _cl_unresolved, "dash-branch": _cl_dash_branch,
        "no-merge-base": _cl_no_merge_base, "no-local-main": _cl_no_local_main,
        "absent-repo": _cl_repo_swapped(tmp_path / "absent"),
        "file-repo": _cl_repo_swapped(tmp_path / "a-file"),
        "no-repository": _cl_repo_swapped(tmp_path / "plain"),
    }[case]
    argv = shape(repo, _cl_argv(repo, check=True))
    capsys.readouterr()

    code = commit_builder.main(argv)

    captured = capsys.readouterr()
    assert (code, captured.out, captured.err) == (0, "", "")


# Some disks refuse these paths, so the branch is written with git's object commands and judged
# under `--check-only`, which needs no working tree.
@pytest.mark.parametrize("folder", [
    b"[ab]", b"a*", b"q?", b":top", b":(glob)x", b"dir\r", b"bad\xff",
])
def test_an_entry_counts_at_a_path_with_any_name(tmp_path, capsys, folder):
    repo = _cl_repo(tmp_path, "r")
    path = folder + b"/CHANGELOG.md"
    commit_paths(repo, "entry", {path: b"## [Unreleased]\n- new\n"}, "main")
    commit_paths(repo, "none", {path: b"## [Unreleased]\n"}, "main")

    assert _cl_run(repo, capsys, branch="entry", check=True) == (0, "", "")
    refused = (1, "", _cl_missing_entry_text("none"))
    assert _cl_run(repo, capsys, branch="none", check=True) == refused


# The branch adds one line below lines already on `main`, so the verdict rests on the added line's
# number and the changelog's text being counted alike.
@pytest.mark.parametrize("before, added, code", [
    (b"## [Unreleased]\r\n\r\n", b"- new\r\n", 0),
    ("- \r \v \f \u0085 \u2028\n## [Unreleased]\n".encode(), b"- new\n", 0),
    (b"- \xff\n## [Unreleased]\n", b"- \xfe\n", 0),
    (b"## [Unreleased]\r- same line\n", b"- new\n", 1),
], ids=["crlf", "separators", "not-utf8", "lone-cr-heading"])
def test_lines_are_numbered_as_git_numbers_them(tmp_path, capsys, before, added, code):
    repo = _cl_repo(tmp_path, "r")
    commit_paths(repo, "base", {b"CHANGELOG.md": before}, "main")
    _cl_git(repo, "reset", "-q", "--hard", "base")
    commit_paths(repo, "entry", {b"CHANGELOG.md": before + added}, "main")

    expected = (0, "", "") if code == 0 else (1, "", _cl_missing_entry_text("entry"))
    assert _cl_run(repo, capsys, branch="entry", check=True) == expected


@pytest.mark.parametrize("check", [True, False])
@pytest.mark.parametrize("repo_there", [True, False])
def test_a_host_with_no_git_fails_with_a_file_not_found_traceback(tmp_path, check, repo_there):
    repo = _cl_repo(tmp_path, "r", branch=_CL_CONTROL_BRANCH)
    no_git = tmp_path / "no-git"
    no_git.mkdir()
    argv = _cl_argv(repo, check=check)
    if not repo_there:
        argv = _cl_repo_swapped(tmp_path / "absent")(repo, argv)

    ran = subprocess.run(
        [sys.executable, commit_builder.__file__, *argv],
        capture_output=True, text=True, env={"PATH": str(no_git)},
    )

    assert (ran.returncode, ran.stdout) == (1, "")
    assert ran.stderr.splitlines()[-1] == (
        "FileNotFoundError: [Errno 2] No such file or directory: 'git'"
    )
