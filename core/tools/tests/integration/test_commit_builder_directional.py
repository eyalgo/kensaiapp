"""Tests of `commit_builder.py`'s `--directional` check, through the builder's command.

The check itself is `commit_directional_refusal` in
`core/tools/kensai/domain/commit_builder/directional_check.py`, and its own cases are in
`test_directional_check.py`."""

from __future__ import annotations

import subprocess

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _REFUSAL_PREFIX,
    _commit_body,
    _init_repo,
    _main_in_instance,
    _write_finish_line,
    _write_michi,
)


# ── wiring — `commit_directional_refusal` on the CLI commit path, run BEFORE any
#    staging so a refusal leaves the index and the working tree exactly as
#    it found them. Runs regardless of --take-index/--allow-empty; the merge
#    op is untouched (it takes no --directional). ───────────────────────────

def test_directional_wiring_cli_bad_finish_line_refuses_and_names_referent(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Finish-line: versioning — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert "versioning" in capsys.readouterr().err


def test_directional_wiring_cli_refusal_leaves_add_unstaged_and_head_unmoved(tmp_path):
    head_before = _init_repo(tmp_path)
    head_sha_before = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Finish-line: versioning — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    staged = subprocess.run(
        ["git", "-C", str(tmp_path), "diff", "--cached", "--name-only"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "work.txt" not in staged
    head_sha_after = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert head_sha_after == head_sha_before
    assert head_before  # branch name sanity


def test_directional_wiring_cli_refusal_leaves_rm_target_on_disk_and_tracked(tmp_path):
    _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    (tmp_path / "keep.txt").write_text("keep\n")
    git("add", "keep.txt")
    git("commit", "-q", "-m", "add keep.txt")
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--rm", "keep.txt",
        "--directional", "Finish-line: versioning — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert (tmp_path / "keep.txt").is_file()
    tracked = git("ls-files", "keep.txt")
    assert tracked == "keep.txt"


@pytest.mark.parametrize("directional, first_line", [
    ("Finish-line: ghost — progress: x", "Finish-line: 'ghost' does not resolve."),
    ("Michi: ghost — serves: x", "Michi: 'ghost' does not resolve."),
    ("Shukuba: ghost — progress: x", "Shukuba: 'ghost' does not resolve."),
    ("Finish-line: aside: x", "Finish-line: names no project: 'Finish-line: aside: x'."),
    ("Shukuba: progress: x", "Shukuba: names no station: 'Shukuba: progress: x'."),
])
def test_directional_wiring_cli_both_operations_refuse_every_form_alike(
        tmp_path, capsys, directional, first_line):
    # Each operation is handed the tree by `main`, so each form is run through both: one refusal,
    # on standard error alone, with exit code 1 and nothing staged.
    _init_repo(tmp_path)
    _write_finish_line(tmp_path / "system" / "projects", "tools")
    _write_michi(tmp_path / "system", ["sharpen"])
    (tmp_path / "work.txt").write_text("work\n")

    check_exit = commit_builder.main([
        "--repo", str(tmp_path), "check-directional", "--directional", directional,
    ])
    checked = capsys.readouterr()
    commit_exit = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", directional,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])
    committed = capsys.readouterr()

    assert (check_exit, commit_exit) == (1, 1)
    assert checked.err.splitlines()[0] == f"{_REFUSAL_PREFIX} {first_line}"
    assert committed.err == checked.err
    assert (checked.out, committed.out) == ("", "")
    staged = subprocess.run(
        ["git", "-C", str(tmp_path), "diff", "--cached", "--name-only"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert staged == ""


def test_directional_wiring_cli_good_referent_lands_canonical_trailers(tmp_path):
    _init_repo(tmp_path)
    _write_finish_line(tmp_path / "system" / "projects", "tools")
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--body", "Proof the wiring doesn't disturb a resolving referent.",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Finish-line: tools — progress: builds it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Finish-line: tools — progress: builds it",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


@pytest.mark.parametrize("directional", [
    "Finish-line: tools — progress: defines the done",
    "Finish-line: tools — aside: hygiene",
    "Finish-line: none — stamps the project",
    "Michi: sharpen — serves: walks the Way",
    "Michi: aside: hygiene",
    "Michi: none — stamps the instance",
])
def test_directional_wiring_cli_no_open_station_commits_with_finish_line_or_michi(
        tmp_path, directional):
    # With no station open, a commit names the project's finish line or the
    # instance's Michi instead; refusing a Shukuba: line that names no
    # station must leave every one of those forms committing.
    _init_repo(tmp_path)
    _write_finish_line(tmp_path / "system" / "projects", "tools")
    shukuba = tmp_path / "system" / "projects" / "tools" / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "README.md").write_text("# Shukuba\n")
    _write_michi(tmp_path / "system", ["sharpen"])
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", directional,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    trailer_block = _commit_body(tmp_path).strip().split("\n\n")[-1]
    assert trailer_block.splitlines()[0] == directional


def test_directional_wiring_cli_no_system_dir_at_all_is_never_refused(tmp_path):
    # The shape every other CLI test in this file uses — no system/projects/
    # at all means UNCHECKABLE, never a refusal. This is why the whole
    # existing suite stays green under this wiring.
    _init_repo(tmp_path)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Finish-line: nonexistent-project — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
