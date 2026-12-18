"""Tests of `commit_builder.py`: `--only`, the changelog's refusals, and a moved, grown file as
the command judges it. The guard's own cases are in `test_branch_marker_guard.py` and
`test_commit_builder_branch_marker_guard.py`.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _CL_BASE,
    _CL_CONTROL_BRANCH,
    _CL_REFUSAL_PREFIX,
    _CL_WITH_ENTRY,
    _cl_assert_landed,
    _cl_repo,
    _cl_run,
    _cl_state,
    _commit_all,
    _commit_argv,
    _git_out,
    _git_raw,
    _head,
    _init_repo,
    _name_status,
    _new_file,
    _only_argv,
    _product_commit,
    _staged_set,
    _tracked_paths,
)


@pytest.mark.parametrize(
    "label,options,extra",
    [
        ("unknown-actor", {"actor": ("--actor", "nobody")}, ()),
        ("invalid-authorizer", {"actor": ("--authorizer", "Nobody")}, ()),
        ("blank-entry", {"commits": ("",)}, ()),
        ("unusable-bump", {}, ("--bump", "absent.md=minor")),
    ],
)
def test_changelog_existing_refusals_win(tmp_path, capsys, label, options, extra):
    for check in (False, True):
        results = []
        for case, reason in (("no-line", ()), ("bad-reason", ("--user-invisible", " ")),
                             ("with-line", None)):
            if reason is None:
                repo = _cl_repo(
                    tmp_path, f"{label}-{check}-{case}", base=(("CHANGELOG.md", _CL_BASE),),
                    branch=(("w", "CHANGELOG.md", _CL_WITH_ENTRY),),
                )
                reason = ()
            else:
                repo = _cl_repo(tmp_path, f"{label}-{check}-{case}", branch=_CL_CONTROL_BRANCH)
            before = _cl_state(repo)
            results.append(_cl_run(repo, capsys, *extra, *reason, check=check, **options))
            assert _cl_state(repo) == before
        assert results[0] == results[1] == results[2]
        assert results[0][0] == 1
        assert "changelog" not in results[0][2].lower()
        assert "--user-invisible" not in results[0][2]


def test_changelog_non_main_target_needs_no_entry(tmp_path, capsys):
    repo = _cl_repo(tmp_path, "elsewhere", branch=_CL_CONTROL_BRANCH)
    code, _, err = _cl_run(repo, capsys, target="feature-x")
    assert (code, err) == (0, "")
    _cl_assert_landed(repo)
    refused = _cl_repo(tmp_path, "main-refused", branch=_CL_CONTROL_BRANCH)
    code, _, err = _cl_run(refused, capsys)
    assert code == 1 and err.startswith(_CL_REFUSAL_PREFIX)


def test_changelog_help_explains_one_line_reason(capsys):
    with pytest.raises(SystemExit) as exited:
        commit_builder.main(["merge", "--help"])
    assert exited.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "--user-invisible REASON" in help_text
    assert (
        "declare that this merge changes nothing a user sees, with a one-line REASON. The merge "
        "commit's body ends with 'User-invisible: REASON'. Without it, a merge into main is "
        "refused unless the branch adds an entry under '## [Unreleased]' in a CHANGELOG.md."
    ) in help_text
    assert (
        "validate merge metadata, bumps, the --user-invisible reason and, for a merge into main, "
        "the changelog entry, without any repository effects"
    ) in help_text


def test_only_commits_the_declared_path_and_leaves_another_staged_path_staged(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    declared = _new_file(tmp_path, "own.txt")

    exit_code = commit_builder.main(_only_argv(tmp_path, "--add", declared))

    assert exit_code == 0
    assert _name_status(tmp_path).split() == ["A", "own.txt"]
    assert _staged_set(tmp_path) == {"foreign.txt"}
    assert "foreign.txt" not in _tracked_paths(tmp_path)


def test_only_commit_tree_differs_from_head_by_the_declared_paths_only(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    tip = _head(tmp_path)
    first, second = _new_file(tmp_path, "one.txt"), _new_file(tmp_path, "two.txt")

    exit_code = commit_builder.main(_only_argv(tmp_path, "--add", first, second))

    assert exit_code == 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD~1").strip() == tip
    changed = _git_raw(tmp_path, "diff", "--name-only", tip, "HEAD").split()
    assert sorted(changed) == ["one.txt", "two.txt"]


def test_only_commits_a_declared_removal(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")

    exit_code = commit_builder.main(_only_argv(tmp_path, "--rm", "seed.txt"))

    assert exit_code == 0
    assert _name_status(tmp_path).split() == ["D", "seed.txt"]
    assert _staged_set(tmp_path) == {"foreign.txt"}


def test_only_commits_a_declared_staged_path(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    (tmp_path / "mine.txt").write_text("mine\n")
    _git_raw(tmp_path, "add", "foreign.txt", "mine.txt")

    exit_code = commit_builder.main(_only_argv(tmp_path, "--staged", "mine.txt"))

    assert exit_code == 0
    assert _name_status(tmp_path).split() == ["A", "mine.txt"]
    assert _staged_set(tmp_path) == {"foreign.txt"}


def test_only_with_take_index_is_refused_and_makes_no_commit(tmp_path, capsys):
    _init_repo(tmp_path)
    declared = _new_file(tmp_path)
    before = _head(tmp_path)

    exit_code = commit_builder.main(_only_argv(tmp_path, "--add", declared, "--take-index"))

    assert exit_code != 0
    err = capsys.readouterr().err
    assert "--only" in err and "--take-index" in err
    assert _head(tmp_path) == before
    assert _staged_set(tmp_path) == set()


def test_only_without_a_declared_path_is_refused_and_makes_no_commit(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    before = _head(tmp_path)

    exit_code = commit_builder.main(_only_argv(tmp_path))

    assert exit_code != 0
    assert "--only" in capsys.readouterr().err
    assert _head(tmp_path) == before
    assert _staged_set(tmp_path) == {"foreign.txt"}


def test_only_refused_by_a_hook_exits_non_zero_makes_no_commit_and_unstages_its_add(tmp_path):
    _init_repo(tmp_path)
    hooks = tmp_path / "refusing-hooks"
    hooks.mkdir()
    hook = hooks / "commit-msg"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    _git_raw(tmp_path, "config", "core.hooksPath", str(hooks))
    declared = _new_file(tmp_path)
    before = _head(tmp_path)

    exit_code = commit_builder.main(_only_argv(tmp_path, "--add", declared))

    assert exit_code != 0
    assert _head(tmp_path) == before
    assert _staged_set(tmp_path) == set()


def test_commit_help_describes_only(capsys):
    with pytest.raises(SystemExit) as exited:
        commit_builder.main(["commit", "--help"])

    assert exited.value.code == 0
    assert "--only" in capsys.readouterr().out


# ── a moved, grown file: the fixture and what stays as it is ────────────────

_REFUSAL_HEADER = (
    "commit_builder: refusing to commit — version markers move only in the "
    "landing commit on main."
)
_OLD_PATH = "core/versioned.py"
_NEW_PATH = "core/moved/versioned.py"
_MOVED_LISTING = [f"A\t{_NEW_PATH}", f"D\t{_OLD_PATH}"]


def _numbered_lines(tag: str, count: int) -> str:
    return "".join(f"{tag}_{number} = {number}\n" for number in range(count))


_OLD_BODY = _numbered_lines("old", 40)


def _versioned_text(version: str, body: str) -> str:
    return f'__version__ = "{version}"\n{body}'


def _instance_with_long_versioned_file(repo: Path, *, on_main: dict[str, str] | None = None) -> str:
    """An instance repository whose `main` holds `core/versioned.py` at 1.3.0 with 40 further
    lines, and the files of `on_main`; `feature` is cut from it and checked out. Returns the
    merge base."""
    _init_repo(repo)
    _git_out(repo, "branch", "-M", "main")
    files = {_OLD_PATH: _versioned_text("1.3.0", _OLD_BODY), **(on_main or {})}
    for relative, text in files.items():
        _write(repo, relative, text)
    _git_out(repo, "add", *files)
    _git_out(repo, "commit", "-q", "-m", "add the versioned files")
    _git_out(repo, "checkout", "-q", "-b", "feature")
    return _head(repo)


def _write(repo: Path, relative: str, text: str) -> None:
    target = repo / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _move(repo: Path, new_path: str = _NEW_PATH) -> None:
    (repo / new_path).parent.mkdir(parents=True, exist_ok=True)
    _git_out(repo, "mv", _OLD_PATH, new_path)


def _append(repo: Path, relative: str, text: str) -> None:
    target = repo / relative
    target.write_text(target.read_text(encoding="utf-8") + text, encoding="utf-8")


def _listing(repo: Path, base: str) -> list[str]:
    return _git_out(repo, "diff", base, "--name-status", "--find-renames").splitlines()


def _assert_lands(repo: Path, capsys, *paths: str) -> None:
    head_before = _head(repo)

    exit_code = _product_commit(repo, *paths)

    error = capsys.readouterr().err
    assert exit_code == 0, error
    assert _head(repo) != head_before
    assert "new artifact starts at 1.0.0" not in error


def _assert_refused(repo: Path, capsys, line: str, *paths: str) -> None:
    head_before = _head(repo)

    exit_code = _product_commit(repo, *paths)

    error = capsys.readouterr().err
    assert exit_code == 1, error
    assert _head(repo) == head_before
    assert error.startswith(_REFUSAL_HEADER), error
    assert line in error.split("\n"), error


def test_merging_a_moved_and_grown_file_lands(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path)
    _commit_all(tmp_path, "move")
    _append(tmp_path, _NEW_PATH, _numbered_lines("new", 200))
    _commit_all(tmp_path, "grow")
    assert _listing(tmp_path, base) == _MOVED_LISTING
    _git_out(tmp_path, "checkout", "-q", "main")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", "main",
        "--description", "bring in the moved file",
        "--branch-commits", "move; grow",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    error = capsys.readouterr().err
    assert exit_code == 0, error
    assert len(_git_out(tmp_path, "log", "-1", "--format=%P", "main").split()) == 2
    assert "new artifact starts at 1.0.0" not in error


def test_an_added_file_beside_an_unrelated_deletion_of_the_same_version_is_refused(
    tmp_path, capsys
):
    _instance_with_long_versioned_file(
        tmp_path, on_main={"core/other.py": _versioned_text("1.2.0", _numbered_lines("other", 10))}
    )
    _git_out(tmp_path, "rm", "-q", "core/other.py")
    _commit_all(tmp_path, "delete the other file")
    _write(tmp_path, "core/added.py", _versioned_text("1.2.0", _numbered_lines("added", 10)))

    _assert_refused(
        tmp_path, capsys, "  core/added.py: new artifact starts at 1.0.0, found 1.2.0",
        "core/added.py",
    )


def _assert_added_file_is_refused_as_new(
    repo: Path, capsys, base: str, new_path: str, *deleted: str
) -> None:
    """With the branch's work committed, the listing pairs nothing: `new_path` is added and each of
    `deleted` deleted, and a commit of an unrelated file is refused for `new_path` as a new
    artifact at 1.3.0."""
    _commit_all(repo, "the branch's work")
    expected = {f"A\t{new_path}", *(f"D\t{path}" for path in deleted)}
    assert set(_listing(repo, base)) == expected
    _write(repo, "other.txt", "unrelated\n")

    _assert_refused(
        repo, capsys, f"  {new_path}: new artifact starts at 1.0.0, found 1.3.0", "other.txt"
    )


def test_an_added_file_holding_only_the_deleted_files_marker_is_refused(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _git_out(tmp_path, "rm", "-q", _OLD_PATH)
    _write(tmp_path, _NEW_PATH, _versioned_text("1.3.0", _numbered_lines("new", 40)))

    _assert_added_file_is_refused_as_new(tmp_path, capsys, base, _NEW_PATH, _OLD_PATH)


def test_a_moved_file_with_a_rewritten_old_line_git_does_not_pair_is_refused(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path)
    _commit_all(tmp_path, "move")
    rewritten = _OLD_BODY.replace("old_7 = 7\n", "old_7 = 700\n")
    _write(tmp_path, _NEW_PATH, _versioned_text("1.3.0", rewritten + _numbered_lines("new", 200)))

    _assert_added_file_is_refused_as_new(tmp_path, capsys, base, _NEW_PATH, _OLD_PATH)


def test_a_file_holding_two_deleted_files_lines_is_refused(tmp_path, capsys):
    second_body = _numbered_lines("second", 10)
    base = _instance_with_long_versioned_file(
        tmp_path, on_main={"core/second.py": _versioned_text("1.3.0", second_body)}
    )
    _git_out(tmp_path, "rm", "-q", _OLD_PATH, "core/second.py")
    _write(
        tmp_path, "core/merged.py",
        _versioned_text("1.3.0", _OLD_BODY + second_body + _numbered_lines("new", 200)),
    )

    _assert_added_file_is_refused_as_new(
        tmp_path, capsys, base, "core/merged.py", "core/second.py", _OLD_PATH
    )


def test_a_deleted_marker_only_file_gives_no_added_file_its_identity(tmp_path, capsys):
    base = _instance_with_long_versioned_file(
        tmp_path, on_main={"core/stub.py": _versioned_text("1.3.0", "")}
    )
    _git_out(tmp_path, "rm", "-q", "core/stub.py")
    _write(tmp_path, "core/grown.py", _versioned_text("1.3.0", _numbered_lines("grown", 200)))

    _assert_added_file_is_refused_as_new(
        tmp_path, capsys, base, "core/grown.py", "core/stub.py"
    )


def test_a_slightly_grown_move_git_pairs_still_lands(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path)
    _append(tmp_path, _NEW_PATH, _numbered_lines("new", 2))
    _commit_all(tmp_path, "move and grow slightly")
    [row] = _listing(tmp_path, base)
    assert row.startswith("R") and row.endswith(f"\t{_OLD_PATH}\t{_NEW_PATH}")
    _write(tmp_path, "other.txt", "unrelated\n")

    _assert_lands(tmp_path, capsys, "other.txt")


def test_a_path_git_pairs_as_a_rename_gives_no_other_added_file_its_identity(tmp_path, capsys):
    # CP-2337: a pair git lists as `R` keeps both its paths out of every other moved file, so a
    # second added file holding the renamed file's lines is an added file and is refused as new.
    base = _instance_with_long_versioned_file(tmp_path)
    _git_out(tmp_path, "mv", _OLD_PATH, "core/renamed.py")
    _write(
        tmp_path, "core/copy.py", _versioned_text("1.3.0", _OLD_BODY + _numbered_lines("new", 200))
    )
    _commit_all(tmp_path, "rename, and add a grown copy")
    assert sorted(_listing(tmp_path, base)) == [
        "A\tcore/copy.py", f"R100\t{_OLD_PATH}\tcore/renamed.py"
    ]
    _write(tmp_path, "other.txt", "unrelated\n")

    _assert_refused(
        tmp_path, capsys, "  core/copy.py: new artifact starts at 1.0.0, found 1.3.0", "other.txt"
    )


# ── a moved, grown file is judged as a rename ───────────────────────────────

def _moved_and_grown_branch(repo: Path, *, grown_by: int = 200) -> str:
    """The long fixture with `core/versioned.py` moved in one commit and grown in the next, past
    what git pairs. Returns the merge base."""
    base = _instance_with_long_versioned_file(repo)
    _move(repo)
    _commit_all(repo, "move")
    _append(repo, _NEW_PATH, _numbered_lines("new", grown_by))
    _commit_all(repo, "grow")
    assert _listing(repo, base) == _MOVED_LISTING
    return base


def _commit_other_file_lands(repo: Path, capsys) -> None:
    _write(repo, "other.txt", "unrelated\n")

    _assert_lands(repo, capsys, "other.txt")


def test_a_commit_after_moving_and_growing_a_file_lands(tmp_path, capsys):
    _moved_and_grown_branch(tmp_path)

    _commit_other_file_lands(tmp_path, capsys)


def test_further_growth_of_a_moved_file_lands(tmp_path, capsys):
    _moved_and_grown_branch(tmp_path)
    _append(tmp_path, _NEW_PATH, "later = 1\n")

    _assert_lands(tmp_path, capsys, _NEW_PATH)


def test_a_move_and_growth_committed_together_stays_moved(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path)
    _append(tmp_path, _NEW_PATH, _numbered_lines("new", 200))
    _commit_all(tmp_path, "move and grow")
    assert _listing(tmp_path, base) == _MOVED_LISTING

    _commit_other_file_lands(tmp_path, capsys)


def test_a_move_still_in_the_working_tree_is_read_as_moved(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path)
    _append(tmp_path, _NEW_PATH, _numbered_lines("new", 200))
    assert _listing(tmp_path, base) == _MOVED_LISTING
    head_before = _head(tmp_path)

    exit_code = commit_builder.main(_commit_argv(
        tmp_path, "--staged", _OLD_PATH, _NEW_PATH, "--add", _NEW_PATH
    ))

    error = capsys.readouterr().err
    assert exit_code == 0, error
    assert _head(tmp_path) != head_before
    assert "new artifact starts at 1.0.0" not in error
    assert _listing(tmp_path, base) == _MOVED_LISTING
    assert _git_out(tmp_path, "status", "--porcelain") == ""


def test_a_moved_file_grown_many_times_over_stays_moved(tmp_path, capsys):
    _moved_and_grown_branch(tmp_path, grown_by=2000)

    _commit_other_file_lands(tmp_path, capsys)


@pytest.mark.parametrize(
    ("marker_line", "after"),
    [
        pytest.param('__version__ = "1.4.0"\n', "1.4.0", id="bumped"),
        pytest.param('__version__ = "1.0.0"\n', "1.0.0", id="set-back-to-creation"),
        pytest.param("", "no marker", id="removed"),
    ],
)
def test_a_moved_files_marker_change_is_refused_with_the_rename_line(
    tmp_path, capsys, marker_line, after
):
    base = _moved_and_grown_branch(tmp_path)
    moved = tmp_path / _NEW_PATH
    text = moved.read_text(encoding="utf-8")
    moved.write_text(text.replace('__version__ = "1.3.0"\n', marker_line), encoding="utf-8")
    _commit_all(tmp_path, "change the marker")
    assert _listing(tmp_path, base) == _MOVED_LISTING
    _write(tmp_path, "other.txt", "unrelated\n")

    _assert_refused(
        tmp_path, capsys, f"  {_OLD_PATH} -> {_NEW_PATH}: 1.3.0 -> {after}", "other.txt"
    )


def test_a_marker_change_moved_and_grown_out_of_a_layer_is_refused(tmp_path, capsys):
    base = _instance_with_long_versioned_file(tmp_path)
    _move(tmp_path, "docs/versioned.py")
    _write(
        tmp_path, "docs/versioned.py",
        _versioned_text("1.4.0", _OLD_BODY + _numbered_lines("new", 200)),
    )
    _commit_all(tmp_path, "move out, grow and bump")
    assert sorted(_listing(tmp_path, base)) == ["A\tdocs/versioned.py", f"D\t{_OLD_PATH}"]
    _write(tmp_path, "other.txt", "unrelated\n")

    _assert_refused(
        tmp_path, capsys, f"  {_OLD_PATH} -> docs/versioned.py: 1.3.0 -> 1.4.0", "other.txt"
    )

