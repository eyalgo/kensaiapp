"""Tests of `commit_builder.py`: its command line."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import kensai.ports.git as git_port
from kensai.entrypoints.commit_builder import commit_builder, effort_levels, program_path

from test_commit_builder_support import (
    BUILDER,
    CO_AUTHORED_BY,
    _base_sha,
    _commit_body,
    _feature_repo_with_versioned_file,
    _init_repo,
    _main_in_instance,
    _product_commit,
)


# ── CLI smoke (Task 1 verification gate) ────────────────────────────────────

def test_help_exits_cleanly():
    proc = subprocess.run(
        [sys.executable, str(BUILDER), "--help"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "usage" in proc.stdout.lower()


def test_commit_op_runs_git_and_lands_canonical_trailers(tmp_path):
    _init_repo(tmp_path)
    # main() resolves Skill-Version against the instance repo (where the skill
    # source lives), never --repo. Pin it to the throwaway repo so this test
    # stays hermetic: tmp_path carries no .claude/skills/, so a producing actor
    # still resolves to None and the 4-line trailer block holds.
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--body", "Proof the builder runs the git op.",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: commit-builder — progress: builds it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: commit-builder — progress: builds it",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


def test_commit_op_allow_empty_makes_empty_marker_commit(tmp_path):
    # development-implementation's closing commit is an empty marker
    # (`git commit --allow-empty`) — nothing staged. The builder must be able
    # to make it, so every producer (implementation included) routes through
    # the one builder. Without --allow-empty git refuses an empty commit.
    _init_repo(tmp_path)  # clean tree, nothing staged
    # Pin skill resolution to the throwaway repo (see the note above) — no
    # .claude/skills/ here, so the marker commit stays at the 4-line block.

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: <key> — implementation complete",
        "--body", "Developer Review Notes: none.",
        "--actor", "developer",
        "--directional", "Shukuba: proto — progress: closing marker",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
        "--allow-empty",
    ])

    assert exit_code == 0
    # An empty commit: its tree equals its parent's — no file changes.
    diff = subprocess.run(
        ["git", "-C", str(tmp_path), "diff", "--stat", "HEAD~1", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert diff == ""
    trailer_block = _commit_body(tmp_path).strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: proto — progress: closing marker",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


def test_commit_op_without_allow_empty_refuses_empty_commit(tmp_path):
    # The flag is opt-in: without it, an empty tree still refuses (git's
    # default), so the marker-commit capability can't fire by accident.
    _init_repo(tmp_path)  # clean tree, nothing staged

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "work",
        "--actor", "developer",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0


def test_feature_commit_refuses_an_existing_artifact_version_bump(
    tmp_path, capsys
):
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    head_before = _base_sha(tmp_path)

    exit_code = _product_commit(tmp_path, "core/versioned.py")

    assert exit_code == 1
    assert _base_sha(tmp_path) == head_before
    error = capsys.readouterr().err
    assert "version markers move only in the landing commit on main" in error
    assert "core/versioned.py: 1.0.0 -> 1.1.0" in error


def test_a_commit_both_guards_would_refuse_gets_the_staged_set_refusal_alone(tmp_path, capsys):
    """The marker guard runs after the staged-set guard, so a call both would refuse is told of
    the undeclared path and not of the marker."""
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    (tmp_path / "undeclared.txt").write_text("another run's\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "undeclared.txt"], check=True)
    head_before = _base_sha(tmp_path)

    exit_code = _product_commit(tmp_path, "core/versioned.py")

    assert exit_code == 1
    assert _base_sha(tmp_path) == head_before
    error = capsys.readouterr().err
    assert "undeclared.txt" in error
    assert "version markers move only" not in error


def test_feature_commit_allows_content_change_with_an_unchanged_marker(tmp_path):
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text(
        '"""Changed behaviour."""\n__version__ = "1.0.0"\n',
        encoding="utf-8",
    )

    exit_code = _product_commit(tmp_path, "core/versioned.py")

    assert exit_code == 0


def test_feature_commit_allows_a_new_artifact_at_creation_version(tmp_path):
    _feature_repo_with_versioned_file(tmp_path)
    added = tmp_path / "core/added.py"
    added.write_text('__version__ = "1.0.0"\n', encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/added.py")

    assert exit_code == 0


def test_feature_commit_refuses_a_new_artifact_above_creation_version(
    tmp_path, capsys
):
    _feature_repo_with_versioned_file(tmp_path)
    added = tmp_path / "core/added.py"
    added.write_text('__version__ = "1.2.0"\n', encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/added.py")

    assert exit_code == 1
    assert "new artifact starts at 1.0.0, found 1.2.0" in capsys.readouterr().err


def test_feature_commit_preserves_a_renamed_artifacts_existing_version(tmp_path):
    target = _feature_repo_with_versioned_file(tmp_path, version="2.3.0")
    renamed = tmp_path / "core/renamed.py"
    subprocess.run(
        ["git", "-C", str(tmp_path), "mv", "core/versioned.py", "core/renamed.py"], check=True
    )

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "product: rename the artifact",
        "--role", "Product",
        "--directional", "Michi: none — exercise the branch marker gate",
        "--surface", "Codex",
        "--staged", "core/versioned.py", "core/renamed.py",
    ])

    assert exit_code == 0


def test_feature_commit_is_not_refused_for_a_bump_main_made_meanwhile(tmp_path):
    """The branch is merely behind. On 2026-09-22 this refused every commit on a live change
    branch — including its empty pause commits — whenever another session landed a bump in a file
    the branch never opened, and the runs answered by rebasing mid-walk (seven times in one walk).
    The guard judges what the branch itself changed, which is nothing here."""
    target = _feature_repo_with_versioned_file(tmp_path)
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "main"], check=True)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qam", "main: bump"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "feature"], check=True)
    untouched = tmp_path / "other.py"
    untouched.write_text("print('branch work')\n", encoding="utf-8")

    exit_code = _product_commit(tmp_path, "other.py")

    assert exit_code == 0


def test_feature_commit_still_refuses_its_own_bump_while_main_moved(tmp_path, capsys):
    target = _feature_repo_with_versioned_file(tmp_path)
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "main"], check=True)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qam", "main: bump"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "feature"], check=True)
    target.write_text('__version__ = "9.9.9"\n', encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/versioned.py")

    assert exit_code == 1
    assert "1.0.0 -> 9.9.9" in capsys.readouterr().err


_PACKAGE_MODULE = (
    '"""A module of the package."""\n'
    '__version__ = "1.0.0"\n'
    "\n"
    "FIRST = 1\nSECOND = 2\nTHIRD = 3\nFOURTH = 4\nFIFTH = 5\n"
)
_PACKAGE_INIT = '"""The package."""\n__version__ = "1.0.0"\n'


def _feature_repo_with_files(tmp_path: Path, files: dict[str, str]) -> None:
    """A repo whose `main` holds `files` (path -> text), on a branch `feature` cut from it."""
    _init_repo(tmp_path)
    subprocess.run(["git", "-C", str(tmp_path), "branch", "-M", "main"], check=True)
    for relative, text in files.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", *files], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add the artifacts"], check=True
    )
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "-b", "feature"], check=True)


def _drop_marker_lines(text: str, *needles: str) -> str:
    return "".join(
        line for line in text.splitlines(keepends=True)
        if not any(needle in line for needle in needles)
    )


def test_feature_commit_allows_a_package_submodule_to_drop_its_marker(tmp_path):
    """`versioning.md` § A Python package carries its version once: the marker lives in the
    package's `__init__.py`, and its submodules carry none. Before this the guard refused every
    removal, so a branch could not bring a submodule to the rule."""
    _feature_repo_with_files(
        tmp_path,
        {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/module.py": _PACKAGE_MODULE},
    )
    module = tmp_path / "core/pkg/module.py"
    module.write_text(_drop_marker_lines(_PACKAGE_MODULE, "__version__"), encoding="utf-8")
    head_before = _base_sha(tmp_path)

    exit_code = _product_commit(tmp_path, "core/pkg/module.py")

    assert exit_code == 0
    assert _base_sha(tmp_path) != head_before
    assert "__version__" not in _committed_text(tmp_path, "core/pkg/module.py")


def _committed_text(repo: Path, path: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"HEAD:{path}"],
        capture_output=True, text=True, check=True,
    ).stdout


def test_feature_commit_allows_the_drop_when_the_branch_adds_the_packages_init(tmp_path):
    """The request reads the package from the working tree the guard already reads, so an
    `__init__.py` the branch itself adds makes the directory a package for the drop."""
    _feature_repo_with_files(tmp_path, {"core/pkg/module.py": _PACKAGE_MODULE})
    (tmp_path / "core/pkg/__init__.py").write_text(_PACKAGE_INIT, encoding="utf-8")
    (tmp_path / "core/pkg/module.py").write_text(
        _drop_marker_lines(_PACKAGE_MODULE, "__version__"), encoding="utf-8"
    )

    exit_code = _product_commit(tmp_path, "core/pkg/__init__.py", "core/pkg/module.py")

    assert exit_code == 0


def test_feature_commit_refuses_a_marker_drop_when_only_a_parent_directory_holds_init(
    tmp_path, capsys
):
    """"Its directory holds an `__init__.py`": the module's own directory, not an ancestor."""
    _feature_repo_with_files(
        tmp_path,
        {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/sub/module.py": _PACKAGE_MODULE},
    )
    (tmp_path / "core/pkg/sub/module.py").write_text(
        _drop_marker_lines(_PACKAGE_MODULE, "__version__"), encoding="utf-8"
    )

    exit_code = _product_commit(tmp_path, "core/pkg/sub/module.py")

    assert exit_code == 1
    assert "core/pkg/sub/module.py: 1.0.0 -> no marker" in capsys.readouterr().err


def test_feature_commit_refuses_a_marker_drop_in_a_directory_without_init(tmp_path, capsys):
    _feature_repo_with_files(tmp_path, {"core/loose/module.py": _PACKAGE_MODULE})
    (tmp_path / "core/loose/module.py").write_text(
        _drop_marker_lines(_PACKAGE_MODULE, "__version__"), encoding="utf-8"
    )

    exit_code = _product_commit(tmp_path, "core/loose/module.py")

    assert exit_code == 1
    assert "core/loose/module.py: 1.0.0 -> no marker" in capsys.readouterr().err


def test_feature_commit_refuses_a_marker_drop_from_a_packages_init(tmp_path, capsys):
    _feature_repo_with_files(
        tmp_path,
        {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/module.py": _PACKAGE_MODULE},
    )
    (tmp_path / "core/pkg/__init__.py").write_text('"""The package."""\n', encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/pkg/__init__.py")

    assert exit_code == 1
    assert "core/pkg/__init__.py: 1.0.0 -> no marker" in capsys.readouterr().err


def test_feature_commit_refuses_a_frontmatter_marker_drop_inside_a_package(tmp_path, capsys):
    guide = '---\nversion: "1.0.0"\n---\n\n# Guide\n'
    _feature_repo_with_files(
        tmp_path, {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/guide.md": guide}
    )
    (tmp_path / "core/pkg/guide.md").write_text("---\n---\n\n# Guide\n", encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/pkg/guide.md")

    assert exit_code == 1
    assert "core/pkg/guide.md: 1.0.0 -> no marker" in capsys.readouterr().err


def test_feature_commit_refuses_a_shell_marker_drop_inside_a_package(tmp_path, capsys):
    script = "#!/bin/sh\n# Version: 1.0.0\necho hello\n"
    _feature_repo_with_files(
        tmp_path, {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/run.sh": script}
    )
    (tmp_path / "core/pkg/run.sh").write_text("#!/bin/sh\necho hello\n", encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/pkg/run.sh")

    assert exit_code == 1
    assert "core/pkg/run.sh: 1.0.0 -> no marker" in capsys.readouterr().err


def test_feature_commit_refuses_a_changed_marker_value_in_a_package_submodule(tmp_path, capsys):
    _feature_repo_with_files(
        tmp_path,
        {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/module.py": _PACKAGE_MODULE},
    )
    (tmp_path / "core/pkg/module.py").write_text(
        _PACKAGE_MODULE.replace('"1.0.0"', '"1.1.0"'), encoding="utf-8"
    )

    exit_code = _product_commit(tmp_path, "core/pkg/module.py")

    assert exit_code == 1
    assert "core/pkg/module.py: 1.0.0 -> 1.1.0" in capsys.readouterr().err


def test_feature_commit_refuses_a_changed_marker_value_in_a_packages_init(tmp_path, capsys):
    _feature_repo_with_files(tmp_path, {"core/pkg/__init__.py": _PACKAGE_INIT})
    (tmp_path / "core/pkg/__init__.py").write_text(
        _PACKAGE_INIT.replace('"1.0.0"', '"1.1.0"'), encoding="utf-8"
    )

    exit_code = _product_commit(tmp_path, "core/pkg/__init__.py")

    assert exit_code == 1
    assert "core/pkg/__init__.py: 1.0.0 -> 1.1.0" in capsys.readouterr().err


def test_feature_commit_refuses_a_marker_added_to_a_package_submodule_that_had_none(
    tmp_path, capsys
):
    markerless = _drop_marker_lines(_PACKAGE_MODULE, "__version__")
    _feature_repo_with_files(
        tmp_path, {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/module.py": markerless}
    )
    (tmp_path / "core/pkg/module.py").write_text(_PACKAGE_MODULE, encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/pkg/module.py")

    assert exit_code == 1
    assert "core/pkg/module.py: no marker -> 1.0.0" in capsys.readouterr().err


def test_feature_commit_refuses_a_rename_that_drops_the_marker(tmp_path, capsys):
    _feature_repo_with_files(
        tmp_path,
        {"core/pkg/__init__.py": _PACKAGE_INIT, "core/pkg/module.py": _PACKAGE_MODULE},
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "mv", "core/pkg/module.py", "core/pkg/renamed.py"],
        check=True,
    )
    (tmp_path / "core/pkg/renamed.py").write_text(
        _drop_marker_lines(_PACKAGE_MODULE, "__version__"), encoding="utf-8"
    )

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "product: rename the module",
        "--role", "Product",
        "--directional", "Michi: none — exercise the branch marker gate",
        "--surface", "Codex",
        "--staged", "core/pkg/module.py", "core/pkg/renamed.py",
        "--add", "core/pkg/renamed.py",
    ])

    assert exit_code == 1
    error = capsys.readouterr().err
    assert "core/pkg/module.py -> core/pkg/renamed.py: 1.0.0 -> no marker" in error


def test_main_commit_may_move_a_marker_directly(tmp_path):
    target = _feature_repo_with_versioned_file(tmp_path)
    subprocess.run(
        ["git", "-C", str(tmp_path), "checkout", "-q", "main"], check=True
    )
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")

    exit_code = _product_commit(tmp_path, "core/versioned.py")

    assert exit_code == 0


def test_merge_op_runs_git_no_ff_and_creates_merge_commit(tmp_path):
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
    # A real --no-ff merge commit: two parents.
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()
    assert len(parents) == 3  # self + two parents
    body = _commit_body(tmp_path)
    assert body.startswith(f"merge: feature → {main_branch} — bring in the feature")
    assert "-> feature: add a thing" in body
    assert "Merge-Authorized: PM — manual" in body
    assert "Role:" not in body
    assert "Shukuba:" not in body


# ── code-integrity additions (development-code-integrity, 2026-12-18) ───────
# Read off change_request.md and change_spec.md § Invariants, never off the implementation.

def test_a_plain_merge_shows_gits_own_merge_output_on_stdout(tmp_path, capfd):
    # "Git's own output still reaches the caller": what git prints for the merge the builder
    # runs reaches the builder's standard output, the stream git wrote it to.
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

    captured = capfd.readouterr()
    assert exit_code == 0
    assert "Merge made by" in captured.out
    assert "feature.txt" in captured.out


def test_the_builders_own_git_and_files_classes_are_gone():
    # The request: "the builder's own `Git` and `Files` classes are deleted". The spec keeps
    # `main`, `instance_repo_root` and `REASONING_EFFORT_LEVELS` importable from the builder.
    assert not hasattr(commit_builder, "Files")
    assert getattr(commit_builder, "Git", git_port.Git) is git_port.Git
    assert callable(commit_builder.main)
    assert callable(commit_builder.instance_repo_root)
    assert effort_levels.REASONING_EFFORT_LEVELS == ("low", "medium", "high", "xhigh", "max")


# ── the program file, run as the callers run it ─────────────────────────────

_CORE = Path(__file__).resolve().parents[3]
_RUNNER_AND_PROGRAM = program_path.builder_command(str(_CORE))
_COMMIT_ARGV = [
    "commit",
    "--subject", "developer: a commit through the program file",
    "--body", "The program file makes the commit main makes.",
    "--actor", "developer",
    "--add", "work.txt",
    "--directional", "Shukuba: commit-builder — progress: runs the program file",
    "--surface", "Claude Code",
    "--co-authored-by", CO_AUTHORED_BY,
]
_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")


def _repo_with_work(path: Path) -> Path:
    path.mkdir()
    _init_repo(path)
    (path / "work.txt").write_text("work\n")
    return path


@pytest.mark.parametrize("way", ("through-the-runner", "by-the-interpreter"))
def test_the_program_file_makes_the_commit_main_makes(tmp_path, capfd, way):
    by_main = _repo_with_work(tmp_path / "by-main")
    by_file = _repo_with_work(tmp_path / "by-file")
    runner, program_file = _RUNNER_AND_PROGRAM
    by_the_runner = way == "through-the-runner"
    command = [runner, program_file] if by_the_runner else [sys.executable, program_file]

    assert _main_in_instance(by_main, ["--repo", str(by_main), *_COMMIT_ARGV]) == 0
    main_stdout = capfd.readouterr().out
    ran = subprocess.run(
        [*command, "--repo", str(by_file), *_COMMIT_ARGV],
        cwd="/", capture_output=True, text=True,
    )

    assert ran.returncode == 0, ran.stderr
    assert _commit_body(by_file) == _commit_body(by_main)
    assert _SHA.sub("<sha>", ran.stdout) == _SHA.sub("<sha>", main_stdout)


def test_help_prints_the_new_description_and_the_old_usage_line():
    ran = subprocess.run(
        [sys.executable, _RUNNER_AND_PROGRAM[1], "--help"], cwd="/", capture_output=True, text=True,
    )

    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.startswith("usage: commit_builder.py")
    assert " ".join(ran.stdout.split()).count(
        "Assemble a canonical commit or merge message (commit trailers in canonical order per "
        "core/doctrine/governance/commit_format.md; the merge format is defined by "
        "core/tools/kensai/domain/commit_builder/message_format.py) and run the git op."
    ) == 1


def test_instance_repo_root_is_the_folder_that_holds_core():
    root = commit_builder.instance_repo_root()

    assert (root / "core").is_dir()
    assert root == Path(__file__).resolve().parents[4]
    assert Path(program_path.builder_program(str(root / "core"))).is_file()
