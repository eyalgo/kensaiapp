"""Tests of `commit_builder.py`: the `advance` operation, `--reasoning-effort max` and the merge
check.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    BUILDER,
    CO_AUTHORED_BY,
    _advance_argv,
    _advance_repo,
    _commit_body,
    _git_raw,
    _init_repo,
    _merge_argv,
    _merge_probe_repo,
    _product_commit,
)


def test_advance_refuses_when_the_branch_is_the_ref_itself(tmp_path, capsys):
    # CP-119.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    head_before = git("rev-parse", "HEAD").stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 1
    assert main_branch in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before


def test_advance_refuses_an_unresolvable_ref(tmp_path, capsys):
    # CP-120.
    main_branch, git = _advance_repo(tmp_path)
    head_before = git("rev-parse", "HEAD").stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, "does-not-exist"))

    assert exit_code == 1
    assert "does-not-exist" in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before


def test_advance_refuses_a_staged_index_naming_each_path(tmp_path, capsys):
    # CP-121.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")
    (tmp_path / "a.txt").write_text("a\n")
    (tmp_path / "b.txt").write_text("b\n")
    git("add", "a.txt", "b.txt")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 1
    stderr = capsys.readouterr().err
    assert "a.txt" in stderr
    assert "b.txt" in stderr
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0
    assert set(git("diff", "--cached", "--name-only").stdout.split()) == {"a.txt", "b.txt"}


def test_advance_conflict_leaves_the_merge_in_progress_with_the_resume_instruction(
    tmp_path, capsys
):
    # CP-122.
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "reg.txt").write_text("feature row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)
    (tmp_path / "reg.txt").write_text("main row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code != 0
    stderr = capsys.readouterr().err
    assert "resolve" in stderr.lower()
    assert "git add" in stderr
    assert "re-run" in stderr.lower()
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0


def test_advance_rerun_after_resolving_lands_the_advance_commit(tmp_path):
    # CP-123.
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "reg.txt").write_text("feature row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)
    (tmp_path / "reg.txt").write_text("main row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "main row")
    main_tip = git("rev-parse", main_branch).stdout.strip()
    git("checkout", "-q", "feature")
    commit_builder.main(_advance_argv(tmp_path, main_branch))

    (tmp_path / "reg.txt").write_text("resolved\n")
    git("add", "reg.txt")
    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert body.startswith(f"merge: {main_branch} → feature — take {main_branch}'s advance")
    assert f"Merge-Authorized: Developer — takes {main_branch} at {main_tip}" in body
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").stdout.split()
    assert len(parents) == 3


def test_advance_resume_after_the_ref_moved_names_the_commit_actually_merged(tmp_path):
    # CP-123.
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "reg.txt").write_text("feature row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)
    (tmp_path / "reg.txt").write_text("main row 1\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "main row 1")
    first_main_tip = git("rev-parse", main_branch).stdout.strip()
    git("checkout", "-q", "feature")
    commit_builder.main(_advance_argv(tmp_path, main_branch))

    # main advances again while the conflict is open — via plumbing, since it is not
    # checked out anywhere and the working feature branch is mid-conflict.
    new_tree = git("rev-parse", f"{first_main_tip}^{{tree}}").stdout.strip()
    new_commit = git(
        "commit-tree", "-p", first_main_tip, "-m", "main row 2", new_tree
    ).stdout.strip()
    git("update-ref", f"refs/heads/{main_branch}", new_commit)

    (tmp_path / "reg.txt").write_text("resolved\n")
    git("add", "reg.txt")
    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert f"Merge-Authorized: Developer — takes {main_branch} at {first_main_tip}" in body
    assert new_commit not in body


def test_advance_refuses_a_foreign_merge_in_progress(tmp_path, capsys):
    # CP-123.
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", "-b", "other")
    (tmp_path / "reg.txt").write_text("other row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "other row")
    other_tip = git("rev-parse", "other").stdout.strip()
    git("checkout", "-q", "feature")
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")
    git("merge", "--no-ff", "--no-commit", "other", check=False)

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 1
    assert other_tip[:7] in capsys.readouterr().err
    assert git("rev-parse", "MERGE_HEAD").stdout.strip() == other_tip


def test_advance_taking_a_bumped_marker_lands(tmp_path):
    # CP-124.
    versioned = tmp_path / "versioned.py"
    versioned.write_text('__version__ = "1.0.0"\n')

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        )

    _init_repo(tmp_path)
    git("add", "versioned.py")
    git("commit", "-q", "-m", "add versioned.py")
    main_branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    git("checkout", "-q", "-b", "feature")
    git("checkout", "-q", main_branch)
    versioned.write_text('__version__ = "1.1.0"\n')
    git("commit", "-qam", "main: bump version")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    assert '__version__ = "1.1.0"' in versioned.read_text()


def test_a_commit_after_an_advance_is_not_refused_by_the_marker_guard(tmp_path):
    # CP-124.
    _init_repo(tmp_path)
    versioned = tmp_path / "versioned.py"
    versioned.write_text('__version__ = "1.0.0"\n')

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        )

    git("add", "versioned.py")
    git("commit", "-q", "-m", "seed")
    main_branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    git("checkout", "-q", "-b", "feature")
    git("checkout", "-q", main_branch)
    versioned.write_text('__version__ = "1.1.0"\n')
    git("commit", "-qam", "main: bump version")
    git("checkout", "-q", "feature")
    assert commit_builder.main(_advance_argv(tmp_path, main_branch)) == 0

    (tmp_path / "other.py").write_text("print(1)\n")
    exit_code = _product_commit(tmp_path, "other.py")

    assert exit_code == 0


def test_a_developer_advance_lands_through_the_real_commit_msg_hook(tmp_path):
    # CP-125.
    hooks = Path(__file__).resolve().parents[3] / "githooks"
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")
    git("config", "core.hooksPath", str(hooks))

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert "Merge-Authorized:" in body
    assert "Surface:" in body


# ── code-integrity additions (development-code-integrity, 2026-09-23) ───────
# Each is read off change_spec.md / tl_instruction.md, never off the implementation.

def _main_gains_a_commit(git, main_branch: str, tmp_path: Path) -> str:
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")
    return git("rev-parse", main_branch).stdout.strip()


def test_advance_message_is_exactly_subject_empty_body_and_four_trailers_in_order(tmp_path):
    # CP-116: "subject …, an empty body, then the trailers in this order — Merge-Authorized:,
    # Surface:, then Co-Authored-By: and Claude-Session:". The whole message, not its pieces:
    # no body paragraph between subject and trailers, and Claude-Session: last.
    main_branch, git = _advance_repo(tmp_path)
    main_tip = _main_gains_a_commit(git, main_branch, tmp_path)
    session = "https://claude.ai/code/session_x"

    exit_code = commit_builder.main(
        _advance_argv(tmp_path, main_branch) + ["--claude-session", session]
    )

    assert exit_code == 0
    assert _commit_body(tmp_path).rstrip("\n") == "\n".join([
        f"merge: {main_branch} → feature — take {main_branch}'s advance",
        "",
        f"Merge-Authorized: Developer — takes {main_branch} at {main_tip}",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
        f"Claude-Session: {session}",
    ])


def test_advance_with_nothing_to_take_when_the_branch_is_ahead_of_the_ref(tmp_path, capsys):
    # CP-118: "already in the branch's history" — not only equal to the branch's tip. The
    # branch carries its own commit beyond the ref, and the ref has nothing new.
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "f.txt").write_text("f\n")
    git("add", "f.txt")
    git("commit", "-q", "-m", "feature row")
    head_before = git("rev-parse", "HEAD").stdout.strip()
    short = git("rev-parse", "--short", main_branch).stdout.strip()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    assert exit_code == 0
    assert (
        capsys.readouterr().out.strip()
        == f"commit_builder: feature already holds {main_branch} ({short}) — nothing to take"
    )
    assert git("rev-parse", "HEAD").stdout.strip() == head_before


@pytest.mark.parametrize("identity", [
    ["--actor", "developer", "--authorizer", "Product"],
    [],
])
def test_advance_takes_exactly_one_of_actor_or_authorizer(tmp_path, identity):
    # CP-117: "The authorizer is given by exactly one of --actor or --authorizer." Both, or
    # neither, lands nothing.
    main_branch, git = _advance_repo(tmp_path)
    _main_gains_a_commit(git, main_branch, tmp_path)
    head_before = git("rev-parse", "HEAD").stdout.strip()

    with pytest.raises(SystemExit) as exc:
        commit_builder.main([
            "--repo", str(tmp_path), "advance", "--from", main_branch,
            *identity, "--surface", "Claude Code",
        ])

    assert exc.value.code != 0
    assert git("rev-parse", "HEAD").stdout.strip() == head_before
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0


def test_advance_resume_with_an_unknown_actor_refuses_and_keeps_the_merge(tmp_path, capsys):
    # CP-117 × CP-123: an unknown value refuses with the repo unchanged — mid-conflict too,
    # so the caller's resolution and the merge in progress both survive the refusal.
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "reg.txt").write_text("feature row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)
    (tmp_path / "reg.txt").write_text("main row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "main row")
    main_tip = git("rev-parse", main_branch).stdout.strip()
    git("checkout", "-q", "feature")
    commit_builder.main(_advance_argv(tmp_path, main_branch))
    (tmp_path / "reg.txt").write_text("resolved\n")
    git("add", "reg.txt")
    head_before = git("rev-parse", "HEAD").stdout.strip()
    capsys.readouterr()

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch, actor="bogus"))

    assert exit_code == 1
    assert "bogus" in capsys.readouterr().err
    assert git("rev-parse", "HEAD").stdout.strip() == head_before
    assert git("rev-parse", "MERGE_HEAD").stdout.strip() == main_tip
    assert (tmp_path / "reg.txt").read_text() == "resolved\n"


# ── `--reasoning-effort max` through the real operations ───────────────────
# The cases above hand `build_message` a level the parser admitted. These run each operation's
# own entry point against a throwaway repository and read the commit it made, so a `max` that
# parses and is then dropped on the way to the message cannot pass.


def _reasoning_effort_lines_and_the_line_before(repo: Path) -> tuple[list[str], str]:
    lines = _commit_body(repo).strip().split("\n\n")[-1].splitlines()
    effort_lines = [line for line in lines if line.startswith("Reasoning-Effort:")]
    return effort_lines, lines[lines.index(effort_lines[0]) - 1]


_MAX_AFTER_CO_AUTHOR = (["Reasoning-Effort: max"], f"Co-Authored-By: {CO_AUTHORED_BY}")


def test_commit_run_at_max_lands_one_max_trailer_after_co_authored_by(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "commit", "--subject", "work", "--role", "Product",
        "--add", "work.txt", "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code", "--co-authored-by", CO_AUTHORED_BY,
        "--reasoning-effort", "max",
    ])

    assert exit_code == 0
    assert _reasoning_effort_lines_and_the_line_before(tmp_path) == _MAX_AFTER_CO_AUTHOR


def test_merge_run_at_max_lands_one_max_trailer_after_co_authored_by(tmp_path):
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "f.txt").write_text("f\n")
    git("add", "f.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path), "merge", "--branch", "feature",
        "--target-branch", main_branch, "--description", "bring in the row",
        "--actor", "pm", "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY, "--reasoning-effort", "max",
    ])

    assert exit_code == 0
    assert _reasoning_effort_lines_and_the_line_before(tmp_path) == _MAX_AFTER_CO_AUTHOR


def test_advance_run_at_max_lands_one_max_trailer_after_co_authored_by(tmp_path):
    main_branch, git = _advance_repo(tmp_path)
    git("checkout", "-q", main_branch)
    (tmp_path / "m.txt").write_text("m\n")
    git("add", "m.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(
        [*_advance_argv(tmp_path, main_branch), "--reasoning-effort", "max"]
    )

    assert exit_code == 0
    assert _reasoning_effort_lines_and_the_line_before(tmp_path) == _MAX_AFTER_CO_AUTHOR


# Read-only delivery preflight: real CLI and complete repository observations.
def _check_snapshot(repo):
    commands = (
        ("show-ref",), ("status", "--porcelain"), ("ls-files", "--stage"),
        ("worktree", "list", "--porcelain"), ("rev-parse", "-q", "--verify", "MERGE_HEAD"),
    )
    observations = []
    for command in commands:
        result = subprocess.run(
            ["git", "-C", str(repo), *command], capture_output=True,
        )
        observations.append((result.returncode, result.stdout, result.stderr))
    files = {str(p.relative_to(repo)): p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    return observations, files


def _check_cli(repo, args):
    return subprocess.run(
        [sys.executable, str(BUILDER), *args], capture_output=True, text=True,
    )


def test_merge_check_accepts_without_effects(tmp_path):
    branch, _ = _merge_probe_repo(tmp_path)
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*_merge_argv(tmp_path, branch), "--check-only"])
    assert result.returncode == 0, result.stderr
    assert _check_snapshot(tmp_path) == before


def test_merge_check_does_not_run_commit_hooks(tmp_path):
    branch, _ = _merge_probe_repo(tmp_path)
    hook = tmp_path / ".git/hooks/commit-msg"
    hook.write_text("#!/bin/sh\nexit 42\n")
    hook.chmod(0o755)
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*_merge_argv(tmp_path, branch), "--check-only"])
    assert result.returncode == 0, result.stderr
    assert _check_snapshot(tmp_path) == before


@pytest.mark.parametrize("flag,value", [("--actor", "unknown"), ("--authorizer", "Developer")])
def test_merge_check_refuses_invalid_identity_without_effects(tmp_path, flag, value):
    branch, _ = _merge_probe_repo(tmp_path)
    args = _merge_argv(tmp_path, branch)
    index = args.index("--actor")
    args[index:index + 2] = [flag, value]
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*args, "--check-only"])
    assert result.returncode == 1
    assert "commit_builder:" in result.stderr
    assert "unrecognized arguments" not in result.stderr
    assert _check_snapshot(tmp_path) == before


@pytest.mark.parametrize("spec", ["absent.py=minor", "doctrine.md=bad", "bad", "bad.py=patch"])
def test_merge_check_refuses_unusable_bump_without_effects(tmp_path, spec):
    branch, _ = _merge_probe_repo(tmp_path)
    (tmp_path / "bad.py").write_text('__version__ = "broken"\n')
    args = _merge_argv(tmp_path, branch)
    args[args.index("--bump") + 1] = spec
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*args, "--check-only"])
    assert result.returncode == 1
    assert "unusable --bump" in result.stderr
    assert _check_snapshot(tmp_path) == before


@pytest.mark.parametrize("entry", ["", "   "])
def test_merge_check_refuses_blank_commit_entry_without_effects(tmp_path, entry):
    branch, _ = _merge_probe_repo(tmp_path)
    args = _merge_argv(tmp_path, branch)
    args[args.index("--branch-commits") + 1] = entry
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*args, "--check-only"])
    assert result.returncode == 1
    assert "blank entry" in result.stderr and "Traceback" not in result.stderr
    assert _check_snapshot(tmp_path) == before


@pytest.mark.parametrize("mode", ["valid", "identity", "commits", "bump"])
def test_merge_check_and_merge_validate_the_same_inputs(tmp_path, mode):
    valid = mode == "valid"
    results = []
    for name, check in [("check", True), ("merge", False)]:
        repo = tmp_path / name
        repo.mkdir()
        branch = _init_repo(repo)
        subprocess.run(["git", "-C", str(repo), "checkout", "-qb", "feature"], check=True)
        (repo / "new").write_text("change")
        subprocess.run(["git", "-C", str(repo), "add", "new"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-qm", "change"], check=True)
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", branch], check=True)
        args = _merge_argv(repo, branch)
        index = args.index("--bump")
        del args[index:index + 2]
        if mode == "identity":
            args[args.index("--actor") + 1] = "unknown"
        elif mode == "commits":
            args[args.index("--branch-commits") + 1] = " "
        elif mode == "bump":
            args.extend(["--bump", "absent.py=minor"])
        result = _check_cli(repo, [*args, *(["--check-only"] if check else [])])
        results.append(result.returncode)
        if valid and not check:
            assert len(_git_raw(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()) == 3
    assert results == ([0, 0] if valid else [1, 1])


@pytest.mark.parametrize("optional", [[], ["--reasoning-effort", "max", "--claude-session", "literal",
    "--branch-commits", "one", "two", "--bump", "core/doctrine.md=patch"]])
def test_merge_check_accepts_supplied_optional_metadata(tmp_path, optional):
    branch, _ = _merge_probe_repo(tmp_path)
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, [*_merge_argv(tmp_path, branch), *optional, "--check-only"])
    assert result.returncode == 0, result.stderr
    assert _check_snapshot(tmp_path) == before


@pytest.mark.parametrize("extra", [["--reasoning-effort", "invalid"], []])
def test_merge_check_retains_usage_errors(tmp_path, extra):
    _init_repo(tmp_path)
    before = _check_snapshot(tmp_path)
    result = _check_cli(tmp_path, ["--repo", str(tmp_path), "merge", "--check-only", *extra])
    assert result.returncode == 2
    assert "usage:" in result.stderr
    assert _check_snapshot(tmp_path) == before



# ── code-integrity additions (development-code-integrity, 2026-12-18) ───────
# Read off change_spec.md § Invariants, "Every text and exit status stays word for word" and
# "Git's own output still reaches the caller", never off the implementation. The hint is the
# text `advance` printed before the change, word for word.

_ADVANCE_CONFLICT_RESUME_HINT = (
    "commit_builder: merge conflict — the merge is left in progress, on\n"
    "purpose (this module never resolves a conflict; that is a human\n"
    "judgement). To finish it:\n"
    "  1. Resolve the conflicts in the working tree.\n"
    "  2. `git add` the resolved paths.\n"
    "  3. Re-run this exact commit_builder.py advance command again — it\n"
    "     will detect the merge already in progress and land the advance\n"
    "     commit.\n"
    "Do not finish it with a plain `git commit` or `git merge --continue`:\n"
    "neither writes the canonical advance trailer format that\n"
    "core/tools/kensai/domain/commit_builder/message_format.py owns.\n"
)


def test_a_conflicted_advance_shows_gits_conflict_on_stdout_and_the_hint_on_stderr(
    tmp_path, capfd
):
    main_branch, git = _advance_repo(tmp_path)
    (tmp_path / "reg.txt").write_text("feature row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "feature row")
    git("checkout", "-q", main_branch)
    (tmp_path / "reg.txt").write_text("main row\n")
    git("add", "reg.txt")
    git("commit", "-q", "-m", "main row")
    git("checkout", "-q", "feature")

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    assert exit_code == 1
    assert "CONFLICT (add/add): Merge conflict in reg.txt" in captured.out
    assert captured.err.endswith(_ADVANCE_CONFLICT_RESUME_HINT)


def test_a_landed_advance_shows_gits_commit_summary_on_stdout(tmp_path, capfd):
    main_branch, git = _advance_repo(tmp_path)
    _main_gains_a_commit(git, main_branch, tmp_path)

    exit_code = commit_builder.main(_advance_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    short = git("rev-parse", "--short", "HEAD").stdout.strip()
    assert exit_code == 0
    assert f"[feature {short}] " in captured.out
