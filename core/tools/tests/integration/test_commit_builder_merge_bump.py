"""Tests of `commit_builder.py`: paths the guard reads, and a `--bump` merge, conflicted and
resumed.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _commit_body,
    _git_raw,
    _init_repo,
    _main_in_instance,
    _merge_argv,
    _merge_probe_repo,
    _tracked_paths,
    _versioned,
)


# ── the guard reads paths, not git's display encoding ───────────────────────
# The guard's contract is "refuse what the caller did NOT declare"
# (docs/proposals/commit-builder-index-scope/ad_hoc_plan.md:202-205, :41-46),
# with coverage semantics "applied uniformly to all three declaring flag
# sets" (:221). A path the caller DID declare must therefore commit —
# whatever characters its name happens to contain. This matters here and not
# in the abstract: this repo's own vocabulary is Japanese (宿場 / 飛び石 /
# 根回し), so a journey file named in kana is an ordinary artifact,
# and `shukuba-retire` moving one is precisely the shape
# the deferred migration prescribes `--staged <old> <new>` for
# (rationale.md:339-341).

def test_add_of_a_non_ascii_path_is_covered_by_its_own_flag(tmp_path):
    # The builder stages the path itself via --add, so the declaration and
    # the staged set are the same path by construction — the guard must pass
    # and the commit must land (ad_hoc_plan.md:202-205: cover by
    # --add ∪ --rm ∪ --staged; :221: uniform coverage semantics).
    _init_repo(tmp_path)
    (tmp_path / "見本.md").write_text("a specimen\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: add a kana-named artifact",
        "--actor", "developer",
        "--add", "見本.md",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "見本.md" in _tracked_paths(tmp_path)


def test_declared_prestage_of_a_non_ascii_rename_commits(tmp_path):
    # The retire skills' migrated call shape (rationale.md:339-341) on a
    # kana-named file: `git mv` the file into trail/, declare both halves via
    # --staged. This is behaviour "The declared pre-stage commits"
    # (ad_hoc_plan.md:245-247) — the declaration is complete and exact, so
    # the guard must pass. Refusing here would be a refusal with no remedy:
    # --staged IS the remedy, and the only remaining flag, --take-index,
    # waives the guard wholesale rather than satisfying it.
    _init_repo(tmp_path)
    (tmp_path / "見本.md").write_text("a specimen\n")
    _git_raw(tmp_path, "add", "見本.md")
    _git_raw(tmp_path, "commit", "-q", "-m", "seed 見本.md")
    (tmp_path / "trail").mkdir()
    _git_raw(tmp_path, "mv", "見本.md", "trail/見本.md")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "retire: 見本 -> trail/",
        "--role", "Product",
        "--staged", "見本.md", "trail/見本.md",
        "--directional", "Shukuba: 見本 — progress: reached, retired to trail",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    tracked = _tracked_paths(tmp_path)
    assert "trail/見本.md" in tracked
    assert "見本.md" not in tracked


def test_merge_bump_lands_inside_the_merge_commit(tmp_path):
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    doctrine = tmp_path / "core/doctrine.md"
    _versioned(doctrine, "1.42.0")
    git("add", "core/doctrine.md")
    git("commit", "-q", "-m", "seed the doctrine file")

    git("checkout", "-q", "-b", "feature")
    _versioned(doctrine, "1.42.0", "body\nan added rule\n")  # version untouched
    git("commit", "-qam", "feature: add a rule, without touching the counter")
    git("checkout", "-q", main_branch)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the rule",
        "--branch-commits", "feature: add a rule",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", "core/doctrine.md=minor",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert 'version: "1.43.0"' in doctrine.read_text()
    assert "an added rule" in doctrine.read_text()
    # One merge commit carries both: two parents, and the bump in its own diff.
    assert len(git("rev-list", "--parents", "-1", "HEAD").split()) == 3
    assert "core/doctrine.md" in git("show", "--format=", "--name-only", "HEAD")
    # Nothing committed to main after the merge.
    assert git("status", "--porcelain") == ""


def test_merge_without_bump_touches_no_version(tmp_path):
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    doctrine = tmp_path / "doctrine.md"
    _versioned(doctrine, "1.42.0")
    git("add", "doctrine.md")
    git("commit", "-q", "-m", "seed")
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "other.txt").write_text("other\n")
    git("add", "other.txt")
    git("commit", "-q", "-m", "feature: unrelated")
    git("checkout", "-q", main_branch)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "unrelated",
        "--branch-commits", "feature: unrelated",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert 'version: "1.42.0"' in doctrine.read_text()


@pytest.mark.parametrize(
    "spec",
    [
        "doctrine.md=sideways",   # not a semver level
        "doctrine.md",            # no level at all
        "absent.md=minor",        # no such file
        "plain.md=minor",         # a file with no frontmatter version:
    ],
)
def test_merge_refuses_an_unusable_bump_before_merging(tmp_path, spec, capsys):
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    _versioned(tmp_path / "doctrine.md", "1.42.0")
    (tmp_path / "plain.md").write_text("no frontmatter here\n")
    git("add", "doctrine.md", "plain.md")
    git("commit", "-q", "-m", "seed")
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "other.txt").write_text("other\n")
    git("add", "other.txt")
    git("commit", "-q", "-m", "feature: unrelated")
    git("checkout", "-q", main_branch)
    before = git("rev-parse", "HEAD")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "unrelated",
        "--branch-commits", "feature: unrelated",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", spec,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    # Refused before the merge ran — main is untouched, no merge left half-done.
    assert git("rev-parse", "HEAD") == before
    assert git("status", "--porcelain") == ""
    assert "commit_builder" in capsys.readouterr().err


# ── a --bump merge that CONFLICTS ends in a stated state, and resumes ───────
# `2026-08-21_a-conflicted-merge-ends-somewhere-stated`. Before this station,
# `run_git_merge`'s two-phase (--bump) branch ran `git merge --no-ff
# --no-commit` and, on a conflict (a non-zero return code), returned
# immediately — `apply_bumps` and `run_git_commit` below it never ran. The
# caller was left mid-merge with no message and no bump, and no subcommand
# that resumed: re-running `merge` would hit git's own "you have not
# concluded your merge (MERGE_HEAD exists)" refusal, so the bump was silently
# lost unless the caller hand-authored the finish.
#
# The shape chosen here is RESUME (of the seed's three permitted shapes,
# `2026-08-21_a-conflicted-merge-drops-out-of-the-builder.md` stations item
# 1): a conflict leaves the merge exactly where git left it (conflict
# markers, `MERGE_HEAD` resolving, nothing committed) and printed guidance —
# and re-running the IDENTICAL commit_builder command a second time, once the
# caller has resolved and `git add`-ed the conflicting paths, detects the
# in-progress merge and finishes it: applies the bump and lands the commit,
# with no re-derivation of the format. The two losing shapes: "refuse to
# start" cannot know a merge will conflict without attempting it (attempting
# it *is* this shape once you keep the result rather than aborting it), and
# would either duplicate this shape or throw away the caller's already-done
# conflict resolution on the retry; "fail loudly with the exact command"
# degenerates to this shape too, because the command that finishes the job is
# always the SAME command re-run — there is no second, different command to
# print that isn't just this one again.

def test_merge_bump_conflict_leaves_a_resumable_state_then_resumes(tmp_path):
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    def git_out(*args: str) -> str:
        return git(*args).stdout.strip()

    doctrine = tmp_path / "core/doctrine.md"
    _versioned(doctrine, "1.42.0")
    registry = tmp_path / "core/registry.md"
    registry.write_text("base row\n")
    git("add", "core/doctrine.md", "core/registry.md")
    git("commit", "-q", "-m", "seed the doctrine + registry files")

    git("checkout", "-q", "-b", "feature")
    registry.write_text("feature's row\n")
    git("commit", "-qam", "feature: add a row")
    git("checkout", "-q", main_branch)
    registry.write_text("main's row\n")
    git("commit", "-qam", "main: add a different row to the same spot")

    merge_args = [
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the row",
        "--branch-commits", "feature: add a row",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", "core/doctrine.md=minor",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ]

    # First call: the merge conflicts.
    exit_code = commit_builder.main(merge_args)

    assert exit_code != 0
    # Left mid-merge on purpose — MERGE_HEAD resolves.
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
    # Nothing committed: HEAD is still main's own tip commit.
    assert "main: add a different row" in _commit_body(tmp_path)
    # The bump was NOT silently applied on a merge that never landed.
    assert 'version: "1.42.0"' in doctrine.read_text()
    # The conflict markers are on disk, unresolved — the builder did not touch them.
    assert "<<<<<<<" in registry.read_text()

    # The caller resolves the conflict by hand (the one thing the builder
    # never does) and stages it.
    registry.write_text("feature's row\nmain's row\n")
    git("add", "core/registry.md")

    # Second call: the IDENTICAL command, re-run. This is the resume.
    exit_code = commit_builder.main(merge_args)

    assert exit_code == 0
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode != 0
    assert 'version: "1.43.0"' in doctrine.read_text()
    # One merge commit carries both the resolved merge and the bump: two parents.
    assert len(git_out("rev-list", "--parents", "-1", "HEAD").split()) == 3
    body = _commit_body(tmp_path)
    assert body.startswith(f"merge: feature → {main_branch} — bring in the row")
    assert "Merge-Authorized: PM — manual" in body
    assert "core/doctrine.md" in git_out("show", "--format=", "--name-only", "HEAD")
    assert "core/registry.md" in git_out("show", "--format=", "--name-only", "HEAD")
    # Nothing left uncommitted.
    assert git_out("status", "--porcelain") == ""


def test_merge_conflict_prints_a_resume_instruction_not_a_reformat_hint(tmp_path, capsys):
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    doctrine = tmp_path / "core/doctrine.md"
    _versioned(doctrine, "1.42.0")
    registry = tmp_path / "core/registry.md"
    registry.write_text("base row\n")
    git("add", "core/doctrine.md", "core/registry.md")
    git("commit", "-q", "-m", "seed")

    git("checkout", "-q", "-b", "feature")
    registry.write_text("feature's row\n")
    git("commit", "-qam", "feature: add a row")
    git("checkout", "-q", main_branch)
    registry.write_text("main's row\n")
    git("commit", "-qam", "main: add a different row")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the row",
        "--branch-commits", "feature: add a row",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", "core/doctrine.md=minor",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    stderr = capsys.readouterr().err
    assert "commit_builder" in stderr
    assert "re-run" in stderr.lower()
    # Told not to hand-finish it with plain git — that is the exact failure
    # mode this station exists to close.
    assert "git commit" in stderr


def test_merge_conflict_with_no_bump_is_unchanged_by_the_resume_logic(tmp_path):
    # Guardrail: "No change to the commit path" / byte-identical non-bump
    # behaviour. A conflicting merge with NO --bump takes the one-shot `git
    # merge --no-ff branch -m message` path, untouched by this station —
    # `merge_in_progress` is never consulted there.
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    registry = tmp_path / "registry.md"
    registry.write_text("base row\n")
    git("add", "registry.md")
    git("commit", "-q", "-m", "seed")

    git("checkout", "-q", "-b", "feature")
    registry.write_text("feature's row\n")
    git("commit", "-qam", "feature: add a row")
    git("checkout", "-q", main_branch)
    registry.write_text("main's row\n")
    git("commit", "-qam", "main: add a different row")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the row",
        "--branch-commits", "feature: add a row",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0


def test_a_resumed_merge_applies_its_bump_exactly_once(tmp_path):
    """A resume that cannot land must not move the marker. The caller here
    does what the hint's own step 2 anticipates going wrong — resolves the
    file in the editor and re-runs before staging it — so the commit is
    refused by git for unmerged paths. The bump must not survive that."""
    main_branch, git = _merge_probe_repo(tmp_path)
    doctrine = tmp_path / "core/doctrine.md"
    argv = _merge_argv(tmp_path, main_branch)

    assert commit_builder.main(argv) != 0
    assert 'version: "1.42.0"' in doctrine.read_text()

    # Resolved on disk, not staged — the re-run cannot land the commit.
    (tmp_path / "core/registry.md").write_text("feature's row\nmain's row\n")
    assert commit_builder.main(argv) != 0
    assert 'version: "1.42.0"' in doctrine.read_text(), (
        "a resume that did not land left its bump applied — the next re-run "
        "bumps again from the moved value"
    )

    # Now staged, so this re-run lands — and the marker moves exactly one level.
    git("add", "core/registry.md")
    assert commit_builder.main(argv) == 0
    assert 'version: "1.43.0"' in doctrine.read_text()
    assert len(
        git("rev-list", "--parents", "-1", "HEAD").stdout.split()
    ) == 3


def test_a_bump_is_not_left_applied_when_the_merge_commit_is_refused(tmp_path):
    """The same invariant on a merge that never conflicts at all: the
    two-phase merge stages the bump and then commits, and that commit can be
    refused by a hook (this instance runs a `pre-commit` hook, and git
    invokes it for the ordinary commit that concludes a `--no-commit`
    merge). A refused commit must leave the marker where it was, so the
    re-run that follows the hook being satisfied applies the bump once, not
    twice."""
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    doctrine = tmp_path / "core/doctrine.md"
    _versioned(doctrine, "1.42.0")
    git("add", "core/doctrine.md")
    git("commit", "-q", "-m", "seed the doctrine file")

    # The two branches touch different files, so the merge itself is clean —
    # the refusal under test is the hook's, not a conflict's.
    git("checkout", "-q", "-b", "feature")
    (tmp_path / "core/theirs.md").write_text("theirs\n")
    git("add", "core/theirs.md")
    git("commit", "-q", "-m", "feature: add a file of its own")
    git("checkout", "-q", main_branch)
    (tmp_path / "core/ours.md").write_text("ours\n")
    git("add", "core/ours.md")
    git("commit", "-q", "-m", "main: add a different file")

    hooks = tmp_path / "githooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    git("config", "core.hooksPath", str(hooks))

    argv = _merge_argv(tmp_path, main_branch)
    assert commit_builder.main(argv) != 0
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
    assert 'version: "1.42.0"' in doctrine.read_text(), (
        "the bump outlived a commit that was refused"
    )

    hook.write_text("#!/bin/sh\nexit 0\n")
    assert commit_builder.main(argv) == 0
    assert 'version: "1.43.0"' in doctrine.read_text()


def test_a_resume_refuses_a_merge_in_progress_of_another_branch(tmp_path, capsys):
    """`--branch` names what this command merges. A merge left in progress by
    someone else — or by an earlier invocation naming a different branch — is
    not that merge, and finishing it would land a commit whose subject names
    one branch and whose second parent is another."""
    main_branch, git = _merge_probe_repo(tmp_path, extra_branch=True)
    doctrine = tmp_path / "core/doctrine.md"

    # A merge this tool never started, conflicted and then resolved by hand.
    git("merge", "--no-ff", "--no-commit", "other", check=False)
    (tmp_path / "core/registry.md").write_text("other's row\nmain's row\n")
    git("add", "core/registry.md")
    head_before = git("rev-parse", "HEAD").stdout.strip()

    exit_code = commit_builder.main(_merge_argv(tmp_path, main_branch, branch="feature"))

    assert exit_code != 0
    assert git("rev-parse", "HEAD").stdout.strip() == head_before, (
        "landed a merge commit for a merge it did not start"
    )
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
    assert 'version: "1.42.0"' in doctrine.read_text()
    stderr = capsys.readouterr().err
    assert "commit_builder" in stderr
    assert "feature" in stderr


# ── what a bump does at its edges — the builder's command, at the base ──────
# Each case pins what `merge --bump` does today, so a regression the move makes is seen.

def _git_in(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _repo_ready_to_merge(repo: Path, seed: dict[str, bytes]) -> str:
    """`seed` committed on the main branch, and `feature` adding `feature.txt` beside it."""
    main_branch = _init_repo(repo)
    for relative, content in seed.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_bytes(content)
    _git_in(repo, "add", *seed)
    _git_in(repo, "commit", "-q", "-m", "seed the files")
    _git_in(repo, "checkout", "-q", "-b", "feature")
    (repo / "feature.txt").write_text("a change\n")
    _git_in(repo, "add", "feature.txt")
    _git_in(repo, "commit", "-q", "-m", "feature: add a file")
    _git_in(repo, "checkout", "-q", main_branch)
    return main_branch


def _merge_with_bumps(repo: Path, main_branch: str, *specs: str) -> int:
    return commit_builder.main([
        "--repo", str(repo),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the file",
        "--branch-commits", "feature: add a file",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        *[arg for spec in specs for arg in ("--bump", spec)],
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])


def _framed(version: str) -> bytes:
    return f'---\nversion: "{version}"\n---\n\nbody\n'.encode()


def test_a_refused_staging_fails_the_call_shows_gits_message_and_leaves_the_merge_in_progress(
    tmp_path, capsys
):
    main_branch = _repo_ready_to_merge(tmp_path, {".gitignore": b"core/ignored.md\n"})
    (tmp_path / "core").mkdir()
    (tmp_path / "core/ignored.md").write_bytes(_framed("1.0.0"))
    head = _git_in(tmp_path, "rev-parse", "HEAD")

    exit_code = _merge_with_bumps(tmp_path, main_branch, "core/ignored.md=patch")

    assert exit_code != 0
    assert "ignored" in capsys.readouterr().err
    assert (tmp_path / "core/ignored.md").read_bytes() == _framed("1.0.0")
    assert _git_in(tmp_path, "rev-parse", "HEAD") == head
    assert _git_in(tmp_path, "rev-parse", "-q", "--verify", "MERGE_HEAD")


def test_two_bumps_of_one_file_in_one_call_both_count(tmp_path):
    main_branch = _repo_ready_to_merge(tmp_path, {"core/doc.md": _framed("1.0.0")})

    exit_code = _merge_with_bumps(
        tmp_path, main_branch, "core/doc.md=patch", "core/doc.md=patch"
    )

    assert exit_code == 0
    assert (tmp_path / "core/doc.md").read_bytes() == _framed("1.0.2")


def test_a_bumped_link_stays_a_link_and_its_target_moves(tmp_path):
    main_branch = _repo_ready_to_merge(tmp_path, {"core/real.md": _framed("1.0.0")})
    (tmp_path / "core/link.md").symlink_to("real.md")
    _git_in(tmp_path, "add", "core/link.md")
    _git_in(tmp_path, "commit", "-q", "-m", "link the file")

    exit_code = _merge_with_bumps(tmp_path, main_branch, "core/link.md=patch")

    assert exit_code == 0
    assert (tmp_path / "core/link.md").is_symlink()
    assert (tmp_path / "core/real.md").read_bytes() == _framed("1.0.1")


def test_a_bumped_0755_script_stays_0755(tmp_path):
    main_branch = _repo_ready_to_merge(tmp_path, {"core/tool.py": b'__version__ = "1.0.0"\n'})
    os.chmod(tmp_path / "core/tool.py", 0o755)
    _git_in(tmp_path, "add", "core/tool.py")
    _git_in(tmp_path, "commit", "-q", "-m", "make the script executable")

    exit_code = _merge_with_bumps(tmp_path, main_branch, "core/tool.py=patch")

    assert exit_code == 0
    assert (tmp_path / "core/tool.py").read_bytes() == b'__version__ = "1.0.1"\n'
    assert (tmp_path / "core/tool.py").stat().st_mode & 0o777 == 0o755


def test_a_file_with_crlf_is_written_back_with_lf(tmp_path):
    crlf = b'---\r\nversion: "1.0.0"\r\n---\r\n\r\nbody\r\n'
    main_branch = _repo_ready_to_merge(tmp_path, {"core/doc.md": crlf})

    exit_code = _merge_with_bumps(tmp_path, main_branch, "core/doc.md=patch")

    assert exit_code == 0
    assert (tmp_path / "core/doc.md").read_bytes() == _framed("1.0.1")


def test_what_git_prints_while_a_bump_is_staged_is_shown_when_the_staging_succeeds(
    tmp_path, capsys
):
    main_branch = _repo_ready_to_merge(tmp_path, {"core/doc.md": _framed("1.0.0")})
    # The bump is written with `\n` endings, so this setting makes `git add` warn about the file.
    _git_in(tmp_path, "config", "core.autocrlf", "true")

    exit_code = _merge_with_bumps(tmp_path, main_branch, "core/doc.md=patch")

    assert exit_code == 0
    stderr = capsys.readouterr().err
    assert "warning" in stderr and "core/doc.md" in stderr


@pytest.mark.parametrize("place", ["no-repository", "missing", "a-file"])
def test_a_bump_with_a_repo_that_cannot_answer_is_refused_by_path_and_no_traceback(
    tmp_path, capsys, place
):
    (tmp_path / "no-repository").mkdir()
    (tmp_path / "a-file").write_text("text\n")

    exit_code = _merge_with_bumps(tmp_path / place, "main", "core/doc.md=patch")

    assert exit_code == 1
    stderr = capsys.readouterr().err
    assert "core/doc.md=patch — not a kensaiapp artifact" in stderr
    assert "Traceback" not in stderr


# ── code-integrity additions (development-code-integrity, 2026-12-18) ───────
# Read off change_spec.md § Invariants, "Every text and exit status stays word for word" and
# "Git's own output still reaches the caller", never off the implementation. The hint is the
# text `merge` printed before the change, word for word.

_MERGE_CONFLICT_RESUME_HINT = (
    "commit_builder: merge conflict — the merge is left in progress, on\n"
    "purpose (this module never resolves a conflict; that is a human\n"
    "judgement). To finish it:\n"
    "  1. Resolve the conflicts in the working tree.\n"
    "  2. `git add` the resolved paths.\n"
    "  3. Re-run this exact commit_builder.py merge command again (same\n"
    "     --bump and all) — it will detect the merge already in progress,\n"
    "     apply the bump, and land the merge commit.\n"
    "Do not finish it with a plain `git commit` or `git merge --continue`:\n"
    "neither carries the bump this merge was asked to apply, and neither\n"
    "writes the canonical merge trailer format that\n"
    "core/tools/kensai/domain/commit_builder/message_format.py owns.\n"
)


def test_a_conflicted_bump_merge_shows_gits_conflict_on_stdout_and_the_hint_on_stderr(
    tmp_path, capfd
):
    main_branch, git = _merge_probe_repo(tmp_path)

    exit_code = commit_builder.main(_merge_argv(tmp_path, main_branch))

    captured = capfd.readouterr()
    assert exit_code == 1
    assert "CONFLICT (content): Merge conflict in core/registry.md" in captured.out
    assert captured.err.endswith(_MERGE_CONFLICT_RESUME_HINT)
    assert git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0
