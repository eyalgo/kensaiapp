"""Layer 5 — the three git hook shims under `core/githooks/`: `commit-msg`, `pre-commit` and
`pre-merge-commit`.

They are run as git runs them: a scratch repository with no `pyproject.toml` whose
`core.hooksPath` is this host's `core/githooks`, and a `python3` that only exits 1 first on
`PATH`. A shim that reached the machine's `python3` — by name or through a checker's shebang —
would run the stub and be refused with the stub's silence instead of the checker's own message.
The merge cases run this checkout's `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`
`merge` through those shims, or git's own `git merge --no-ff` where a case reads what a refused
merge leaves behind, and the advance cases run its `commit_builder.py advance`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import pytest

from kensai.domain.phase_ledger import handed_line
from kensai.domain.unmoved_modules import QUEUE_PATH, Part, part_of

GITHOOKS = Path(__file__).resolve().parents[3] / "githooks"
BUILDER = (Path(__file__).resolve().parents[2]
           / "kensai/entrypoints/commit_builder/commit_builder.py")
SHIMS = ("commit-msg", "pre-commit", "pre-merge-commit")

TRAILERS = "Role: Developer\nSurface: Claude Code"


def _stub_python3_dir(tmp_path: Path) -> Path:
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    stub = stub_dir / "python3"
    stub.write_text("#!/bin/sh\nexit 1\n")
    stub.chmod(0o755)
    return stub_dir


def _git(
    repo: Path, stub_dir: Path, *args: str, env_overrides: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
        **(env_overrides or {}),
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, capture_output=True, text=True
    )


def _scratch_repo(tmp_path: Path) -> tuple[Path, Path]:
    """A repo with no pyproject.toml, hooked to this host's shims, and the stub dir."""
    stub_dir = _stub_python3_dir(tmp_path)
    repo = tmp_path / "scratch"
    repo.mkdir()
    for args in (
        ("init", "-q"),
        ("config", "user.email", "t@example.com"),
        ("config", "user.name", "t"),
        ("config", "core.hooksPath", str(GITHOOKS)),
    ):
        assert _git(repo, stub_dir, *args).returncode == 0
    return repo, stub_dir


def _commit_count(repo: Path, stub_dir: Path) -> int:
    result = _git(repo, stub_dir, "rev-list", "--all", "--count")
    return int(result.stdout.strip()) if result.returncode == 0 else 0


def test_no_shim_names_python3_or_runs_a_checker_by_its_path() -> None:
    for name in SHIMS:
        body = (GITHOOKS / name).read_text(encoding="utf-8")
        checker_lines = [
            line
            for line in body.splitlines()
            if not line.startswith("#") and re.search(r"\.py\b", line)
        ]

        assert "python3" not in body, name
        assert checker_lines, name
        for line in checker_lines:
            assert line.removeprefix("exec ").startswith('"$core/tools/locked_python.sh"'), line


def test_a_well_formed_commit_lands_in_a_repo_with_no_pyproject(tmp_path: Path) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    (repo / "note.txt").write_text("hello\n")
    assert _git(repo, stub_dir, "add", "note.txt").returncode == 0

    result = _git(repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}")

    assert result.returncode == 0, result.stderr
    assert _commit_count(repo, stub_dir) == 1


def test_the_commit_msg_hook_refuses_a_developer_commit_without_its_prompt(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    ledger = tmp_path / "run.phases.jsonl"
    ledger.write_text(handed_line("review", datetime.now(timezone.utc)), encoding="utf-8")
    env = {"KENSAIAPP_PHASE_LEDGER": str(ledger)}
    (repo / "note.txt").write_text("hello\n")
    assert _git(repo, stub_dir, "add", "note.txt").returncode == 0
    message = f"developer: task 3 lowercase-names — red\n\n{TRAILERS}"

    refused = _git(repo, stub_dir, "commit", "-m", message, env_overrides=env)

    assert refused.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert (
        "phase_prompt: refused commit — a task commit needs the build prompt, "
        "which this run was never handed"
    ) in refused.stderr

    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(handed_line("build", datetime.now(timezone.utc)))
    landed = _git(repo, stub_dir, "commit", "-m", message, env_overrides=env)

    assert landed.returncode == 0, landed.stderr
    assert _commit_count(repo, stub_dir) == 1


def test_a_commit_without_trailers_is_refused_by_the_checkers_own_message(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    (repo / "note.txt").write_text("hello\n")
    assert _git(repo, stub_dir, "add", "note.txt").returncode == 0

    result = _git(repo, stub_dir, "commit", "-m", "subject only")

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert "commit-msg: missing required trailer(s): Role:, Surface:" in result.stderr


def test_a_written_forward_violation_is_refused_by_its_checkers_own_message(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    violation = repo / "core" / "doctrine" / "x.md"
    violation.parent.mkdir(parents=True)
    violation.write_text("Status: stub\n")
    assert _git(repo, stub_dir, "add", "core/doctrine/x.md").returncode == 0

    result = _git(repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}")

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert "core/doctrine/x.md:1: Status: stub" in result.stderr
    assert re.search(r"Write it forward", result.stderr)


def test_a_test_reading_the_machine_is_refused_by_its_checkers_own_message(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    test_file = repo / "tests" / "test_a.py"
    test_file.parent.mkdir()
    test_file.write_text("root = Path.home()\n")  # test-isolation: allowed — fixture text for the hook
    assert _git(repo, stub_dir, "add", "tests/test_a.py").returncode == 0

    result = _git(repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}")

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert "tests/test_a.py:1: [home-lookup] root = Path.home()" in result.stderr  # test-isolation: allowed — fixture text for the hook
    assert "Fix these lines on this branch" in result.stderr


def _machine_of_its_own(tmp_path: Path) -> tuple[dict[str, str], str]:
    """The hook's environment naming a home folder and a login this test made up, and the home."""
    made_up_home = tmp_path / "made-up-home"
    made_up_home.mkdir()
    overrides = {"HOME": str(made_up_home), "LOGNAME": "pat-the-tester", "USER": "pat-the-tester"}
    return overrides, str(made_up_home)


def test_a_record_naming_the_home_is_refused_by_its_checkers_own_message(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    machine, made_up_home = _machine_of_its_own(tmp_path)
    record = repo / "system" / "projects" / "tracker17" / "journey" / "x.md"
    record.parent.mkdir(parents=True)
    record.write_text(f"cache at {made_up_home}/.cache\n")
    assert _git(repo, stub_dir, "add", "-A").returncode == 0

    result = _git(
        repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}", env_overrides=machine
    )

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert "system/projects/tracker17/journey/x.md:1: [home-path] cache at" in result.stderr
    assert "`<home>/…`" in result.stderr


def test_a_record_naming_the_login_the_hook_runs_as_is_refused(tmp_path: Path) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    machine, _ = _machine_of_its_own(tmp_path)
    record = repo / "system" / "projects" / "tracker17" / "journey" / "y.md"
    record.parent.mkdir(parents=True)
    record.write_text(f"ran as {machine['LOGNAME']} on port 8017\n")
    assert _git(repo, stub_dir, "add", "-A").returncode == 0

    result = _git(
        repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}", env_overrides=machine
    )

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert (
        "system/projects/tracker17/journey/y.md:1: [login] ran as pat-the-tester"
        in result.stderr
    )


def test_one_commit_hears_all_three_pre_commit_refusals(tmp_path: Path) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    machine, made_up_home = _machine_of_its_own(tmp_path)
    doctrine = repo / "core" / "doctrine" / "x.md"
    doctrine.parent.mkdir(parents=True)
    doctrine.write_text("Status: stub\n")
    test_file = repo / "tests" / "test_a.py"
    test_file.parent.mkdir()
    test_file.write_text("root = Path.home()\n")  # test-isolation: allowed — fixture text
    record = repo / "docs" / "note.md"
    record.parent.mkdir()
    record.write_text(f"see {made_up_home}/x\n")
    assert _git(repo, stub_dir, "add", "-A").returncode == 0

    result = _git(
        repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}", env_overrides=machine
    )

    assert result.returncode != 0
    assert "core/doctrine/x.md:1: Status: stub" in result.stderr
    assert "tests/test_a.py:1: [home-lookup]" in result.stderr
    assert "docs/note.md:1: [home-path]" in result.stderr


def test_a_commit_staging_a_patching_test_and_a_stub_status_doctrine_file_hears_both_refusals(
    tmp_path: Path,
) -> None:
    repo, stub_dir = _scratch_repo(tmp_path)
    (repo / "core" / "tools" / "testing").mkdir(parents=True)
    doctrine = repo / "core" / "doctrine" / "x.md"
    doctrine.parent.mkdir(parents=True)
    doctrine.write_text("Status: stub\n")
    test_file = repo / "core" / "tools" / "test_p.py"
    test_file.write_text('mock.patch("x")\n')
    assert _git(repo, stub_dir, "add", "-A").returncode == 0

    result = _git(repo, stub_dir, "commit", "-m", f"subject\n\n{TRAILERS}")

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert 'core/tools/test_p.py:1: [patch] mock.patch("x")' in result.stderr
    assert "core/doctrine/x.md:1: Status: stub" in result.stderr


def test_without_uv_a_commit_is_refused_with_the_install_message(tmp_path: Path) -> None:
    """CP-878 — where uv is not on `PATH`, a git hook runs no Python at all: the commit is
    refused, with the runner's message naming the checker that did not run, and the stub
    `python3` first on `PATH` is never reached."""
    git = shutil.which("git")
    assert git is not None
    if shutil.which("uv", path="/usr/bin:/bin"):
        pytest.skip("uv is installed in /usr/bin or /bin, so it cannot be hidden from PATH")
    repo, stub_dir = _scratch_repo(tmp_path)
    marker = tmp_path / "stub-ran"
    (stub_dir / "python3").write_text(f'#!/bin/sh\necho ran > "{marker}"\nexit 1\n')
    (repo / "note.txt").write_text("hello\n")
    assert _git(repo, stub_dir, "add", "note.txt").returncode == 0
    env = {**os.environ, "PATH": f"{stub_dir}{os.pathsep}/usr/bin{os.pathsep}/bin"}

    result = subprocess.run(
        [git, "commit", "-m", f"subject\n\n{TRAILERS}"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert (
        "kensaiapp: uv was not found on PATH, so written_forward.py did not run." in result.stderr
    )
    assert "Guide: https://docs.astral.sh/uv/getting-started/installation/" in result.stderr
    assert not marker.exists()


# ── merges of a repository that holds a queue of unmoved modules ───────────

LISTED = "core/tools/foo.py"
MOVED = "core/tools/kensai/domain/foo.py"
LAUNCHER = "core/launchers/walk/launcher.sh"
MODULE_TEXT = "".join(f"STEP_{number} = {number}\n" for number in range(20))
OLD_PATH_LINE = 'TOOL="$CORE_DIR/tools/foo.py"\n'
NEW_PATH_LINE = 'TOOL="$CORE_DIR/tools/kensai/domain/foo.py"\n'
LAUNCHER_TEXT = (
    "#!/usr/bin/env bash\n"
    "# the walk launcher\n"
    "#\n"
    "# Version: 1.2.3 — the walk\n"
    "# Version: 1.0.0\n"
    "set -euo pipefail\n"
    f"{OLD_PATH_LINE}"
)
SECOND = "core/tools/bar.py"
SECOND_MOVED = "core/tools/kensai/domain/bar.py"
SECOND_TEXT = "".join(f"HOP_{number} = {number}\n" for number in range(20))
SECOND_PATH_LINE = 'OTHER="$CORE_DIR/tools/bar.py"\n'


def _queue_text(listed: tuple[str, ...]) -> str:
    """A well-formed queue listing `listed`, each under its own part, with true counts."""
    lines = ["# The queue", "", f"**Total:** {len(listed)}"]
    for part in Part:
        entries = sorted(path for path in listed if part_of(path) is part)
        lines += ["", f"## Part {part.value} — name", "", f"**Count:** {len(entries)}", ""]
        lines += [f"- `{path}`" for path in entries]
    return "\n".join(lines) + "\n"


def _write(repo: Path, path: str, text: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _run(repo: Path, stub_dir: Path, *args: str) -> str:
    result = _git(repo, stub_dir, *args)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _commit_all(
    repo: Path, stub_dir: Path, *, hooks: bool = True
) -> subprocess.CompletedProcess[str]:
    _run(repo, stub_dir, "add", "-A")
    flags = () if hooks else ("--no-verify",)
    return _git(repo, stub_dir, "commit", *flags, "-m", f"subject\n\n{TRAILERS}")


def _instance_repo(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    """A hooked scratch instance whose `main` holds `files`, with a `work` branch checked out."""
    repo, stub_dir = _scratch_repo(tmp_path)
    _run(repo, stub_dir, "symbolic-ref", "HEAD", "refs/heads/main")
    for path, text in {"kensaiapp.md": "# scratch\n", **files}.items():
        _write(repo, path, text)
    landed = _commit_all(repo, stub_dir)
    assert landed.returncode == 0, landed.stderr
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    return repo, stub_dir


def _queued_repo(tmp_path: Path) -> tuple[Path, Path]:
    """An instance listing one module and the launcher that names it on one path line."""
    files = {
        QUEUE_PATH: _queue_text((LISTED, LAUNCHER)),
        LISTED: MODULE_TEXT,
        LAUNCHER: LAUNCHER_TEXT,
    }
    return _instance_repo(tmp_path, files)


def _two_module_repo(tmp_path: Path) -> tuple[Path, Path]:
    """An instance listing two modules and the launcher that names each on a line of its own."""
    files = {
        QUEUE_PATH: _queue_text((LISTED, SECOND, LAUNCHER)),
        LISTED: MODULE_TEXT,
        SECOND: SECOND_TEXT,
        LAUNCHER: LAUNCHER_TEXT + SECOND_PATH_LINE,
    }
    return _instance_repo(tmp_path, files)


def _move_the_module(
    repo: Path,
    module: str = LISTED,
    moved: str = MOVED,
    still_listed: tuple[str, ...] = (LAUNCHER,),
) -> None:
    """A listed module moved under `kensai/`, its launcher repointed and the queue lowered."""
    (repo / moved).parent.mkdir(parents=True, exist_ok=True)
    (repo / module).rename(repo / moved)
    launcher = (repo / LAUNCHER).read_text(encoding="utf-8")
    old_spelling, new_spelling = module.removeprefix("core/"), moved.removeprefix("core/")
    _write(repo, LAUNCHER, launcher.replace(old_spelling, new_spelling))
    _write(repo, QUEUE_PATH, _queue_text(still_listed))


def _builder(repo: Path, stub_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """This checkout's commit builder run on `repo`, with the stub `python3` first on `PATH`."""
    command = [sys.executable, str(BUILDER), "--repo", str(repo), *args]
    env = {**os.environ, "PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True)


def _merge(
    repo: Path, stub_dir: Path, *bumps: str, branch: str = "work"
) -> subprocess.CompletedProcess[str]:
    """`branch` merged into `main` by this checkout's commit builder, as a delivery merges it."""
    _run(repo, stub_dir, "checkout", "-q", "main")
    command = [
        "merge",
        "--branch", branch,
        "--target-branch", "main",
        "--description", "land the work",
        "--actor", "pm",
        "--merge-context", "a test",
        "--surface", "Claude Code",
        "--user-invisible", "a scratch repository",
    ]
    if bumps:
        command += ["--bump", *bumps]
    return _builder(repo, stub_dir, *command)


def _advance(repo: Path, stub_dir: Path, source: str) -> subprocess.CompletedProcess[str]:
    """The branch checked out takes `source`'s commit through `commit_builder.py advance`."""
    return _builder(
        repo, stub_dir,
        "advance",
        "--from", source,
        "--actor", "developer",
        "--surface", "Claude Code",
    )


def _land_on_main(
    repo: Path, stub_dir: Path, branch: str, change: Callable[[Path], None]
) -> None:
    """`change` committed on a new `branch` from `main`, and landed with a bump of the launcher."""
    _run(repo, stub_dir, "checkout", "-q", "-b", branch, "main")
    change(repo)
    committed = _commit_all(repo, stub_dir)
    assert committed.returncode == 0, committed.stderr
    landed = _merge(repo, stub_dir, f"{LAUNCHER}=patch", branch=branch)
    assert landed.returncode == 0, landed.stderr


def _commit_a_note_on_work(repo: Path, stub_dir: Path) -> None:
    """A commit of `work`'s own, made with hooks on; `work` is the branch checked out."""
    _write(repo, "notes.txt", "a note\n")
    committed = _commit_all(repo, stub_dir)
    assert committed.returncode == 0, committed.stderr


def _entry(repo: Path, stub_dir: Path, branch: str, path: str) -> str:
    """The mode, the object id and the path `branch` holds, as `git ls-tree` prints them."""
    return _run(repo, stub_dir, "ls-tree", branch, "--", path)


def _tip(repo: Path, stub_dir: Path, branch: str = "main") -> str:
    return _run(repo, stub_dir, "rev-parse", branch).strip()


def test_a_one_step_merge_of_a_move_with_its_launcher_repointed_passes(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _move_the_module(repo)
    committed = _commit_all(repo, stub_dir)
    assert committed.returncode == 0, committed.stderr
    before = _tip(repo, stub_dir)

    result = _merge(repo, stub_dir)

    assert result.returncode == 0, result.stderr
    assert _tip(repo, stub_dir) != before


@pytest.mark.parametrize("bumps", [(), (f"{LAUNCHER}=patch",)], ids=["one-step", "bump"])
def test_a_repository_with_no_queue_merges_with_and_without_a_bump(tmp_path, bumps):
    repo, stub_dir = _instance_repo(tmp_path, {LAUNCHER: LAUNCHER_TEXT, LISTED: MODULE_TEXT})
    _write(repo, LISTED, MODULE_TEXT + "EXTRA = 1\n")
    _write(repo, "core/tools/new_tool.py", "NEW = 1\n")
    committed = _commit_all(repo, stub_dir)
    assert committed.returncode == 0, committed.stderr

    result = _merge(repo, stub_dir, *bumps)

    assert result.returncode == 0, result.stderr
    assert "queue" not in result.stderr


def test_a_one_step_merge_skips_the_other_pre_commit_checkers(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _write(repo, "core/doctrine/x.md", "Status: stub\n")
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0

    result = _merge(repo, stub_dir)

    assert result.returncode == 0, result.stderr
    assert "Status: stub" not in result.stderr


def test_a_landing_merge_that_bumps_a_repointed_launcher_lands(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _move_the_module(repo)
    committed = _commit_all(repo, stub_dir)
    assert committed.returncode == 0, committed.stderr
    before = _tip(repo, stub_dir)

    result = _merge(repo, stub_dir, f"{LAUNCHER}=patch")

    assert result.returncode == 0, result.stderr
    assert _run(repo, stub_dir, "rev-parse", "main^1").strip() == before
    held = _run(repo, stub_dir, "ls-tree", "-r", "--name-only", "main").splitlines()
    assert MOVED in held and LISTED not in held
    assert _run(repo, stub_dir, "show", f"main:{QUEUE_PATH}") == _queue_text((LAUNCHER,))
    launcher = _run(repo, stub_dir, "show", f"main:{LAUNCHER}").splitlines(keepends=True)
    added = [line for line in launcher if line.startswith("# Version: 1.2.4")]
    assert len(added) == 1
    launcher.remove(added[0])
    assert "".join(launcher) == LAUNCHER_TEXT.replace(OLD_PATH_LINE, NEW_PATH_LINE)


@pytest.mark.parametrize(
    ("destination", "appended"),
    [
        ("core/tools/test_foo_renamed.py", "EXTRA = 1\n"),
        ("core/tools/foo", "EXTRA = 1\n"),
        ("core/tools/foo.txt", "EXTRA = 1\n"),
        ("core/build_foo.py", ""),
    ],
    ids=["a-test-name", "no-extension", "another-extension", "unedited-off-the-roots"],
)
def test_a_module_renamed_off_the_queue_is_refused_with_hooks_on(
    tmp_path, destination, appended
):
    repo, stub_dir = _queued_repo(tmp_path)
    (repo / LISTED).unlink()
    _write(repo, destination, MODULE_TEXT + appended)
    _write(repo, QUEUE_PATH, _queue_text((LAUNCHER,)))

    _assert_the_commit_is_refused_taking_off(repo, stub_dir, LISTED)


def _take_off_line(path: str) -> str:
    return (
        f"{path}: this commit takes a listed module off the queue without moving it under "
        "core/tools/kensai/ or core/tools/testing/."
    )


def _assert_the_commit_is_refused_taking_off(repo: Path, stub_dir: Path, path: str) -> None:
    """Everything in `repo` committed with hooks on is refused with the take-off line of `path`."""
    before = _tip(repo, stub_dir, "work")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "work") == before
    assert _take_off_line(path) in result.stderr.splitlines()


@pytest.mark.parametrize(
    "destination",
    ["core/tools/test_foo_renamed.py", "core/tools/foo", "core/tools/foo.md"],
    ids=["a-test-name", "no-extension", "another-extension"],
)
def test_a_module_renamed_over_a_held_file_is_refused_with_hooks_on(tmp_path, destination):
    repo, stub_dir = _queued_repo(tmp_path)
    _write(repo, destination, "other text\n")
    held = _commit_all(repo, stub_dir)
    assert held.returncode == 0, held.stderr
    (repo / LISTED).unlink()
    _write(repo, destination, MODULE_TEXT + "EXTRA = 1\n")
    _write(repo, QUEUE_PATH, _queue_text((LAUNCHER,)))

    _assert_the_commit_is_refused_taking_off(repo, stub_dir, LISTED)


def test_a_listed_path_off_the_roots_renamed_off_the_queue_is_refused_with_hooks_on(tmp_path):
    stray = "docs/stray.md"
    stray_text = "stray one\nstray two\nstray three\n"
    repo, stub_dir = _queued_repo(tmp_path)
    _write(repo, stray, stray_text)
    _write(repo, QUEUE_PATH, _queue_text((LISTED, LAUNCHER, stray)))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    (repo / stray).unlink()
    _write(repo, "docs/stray_copy.md", stray_text)
    _write(repo, QUEUE_PATH, _queue_text((LISTED, LAUNCHER)))

    _assert_the_commit_is_refused_taking_off(repo, stub_dir, stray)


# ── advances of a branch from `main` in a repository that holds a queue ─────


def test_an_advance_past_two_landings_on_one_launcher_passes(tmp_path):
    repo, stub_dir = _two_module_repo(tmp_path)
    _commit_a_note_on_work(repo, stub_dir)
    _land_on_main(
        repo, stub_dir, "land-one",
        lambda tree: _move_the_module(tree, still_listed=(SECOND, LAUNCHER)),
    )
    _land_on_main(
        repo, stub_dir, "land-two",
        lambda tree: _move_the_module(tree, SECOND, SECOND_MOVED),
    )
    _run(repo, stub_dir, "checkout", "-q", "work")

    result = _advance(repo, stub_dir, "main")

    assert result.returncode == 0, result.stderr
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir)
    held = _entry(repo, stub_dir, "work", LAUNCHER)
    assert held == _entry(repo, stub_dir, "main", LAUNCHER)
    lines = _run(repo, stub_dir, "show", f"work:{LAUNCHER}").splitlines()
    assert "# Version: 1.2.4 — land the work" in lines
    assert "# Version: 1.2.5 — land the work" in lines


def _edited_past_the_hooks_on_main(tmp_path: Path) -> tuple[Path, Path]:
    """`main` holding a launcher edited with hooks off, after `work` was forked and committed to."""
    repo, stub_dir = _queued_repo(tmp_path)
    _commit_a_note_on_work(repo, stub_dir)
    _run(repo, stub_dir, "checkout", "-q", "main")
    _write(repo, LAUNCHER, LAUNCHER_TEXT + "# a hooks-off note\n")
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    _run(repo, stub_dir, "checkout", "-q", "work")
    return repo, stub_dir


def test_an_advance_past_a_hooks_off_edit_on_main_passes(tmp_path):
    repo, stub_dir = _edited_past_the_hooks_on_main(tmp_path)

    result = _advance(repo, stub_dir, "main")

    assert result.returncode == 0, result.stderr
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir)
    held = _entry(repo, stub_dir, "work", LAUNCHER)
    assert held == _entry(repo, stub_dir, "main", LAUNCHER)


def test_an_advance_from_another_name_for_mains_commit_passes(tmp_path):
    repo, stub_dir = _edited_past_the_hooks_on_main(tmp_path)
    _run(repo, stub_dir, "branch", "other", "main")

    result = _advance(repo, stub_dir, "other")

    assert result.returncode == 0, result.stderr
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir)


def test_an_edit_in_place_of_a_listed_module_commits_and_lands(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "work")
    _write(repo, LISTED, MODULE_TEXT + "EXTRA = 1\n")
    _write(repo, LAUNCHER, LAUNCHER_TEXT + "# a note\n")

    committed = _commit_all(repo, stub_dir)

    assert committed.returncode == 0, committed.stdout + committed.stderr
    landed = _merge(repo, stub_dir)
    assert landed.returncode == 0, landed.stdout + landed.stderr


def test_a_hand_one_step_merge_of_main_bringing_a_move_and_its_version_line_passes(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _land_on_main(repo, stub_dir, "land", _move_the_module)
    _run(repo, stub_dir, "checkout", "-q", "work")
    before = _tip(repo, stub_dir, "work")
    message = "take main by hand\n\nMerge-Authorized: Developer\nSurface: Claude Code"

    result = _git(repo, stub_dir, "merge", "--no-ff", "-m", message, "main")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _tip(repo, stub_dir, "work^1") == before
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir, "main")


# ── a file of the server below core/tools/kensai/ ───────────────────────────

PLANTED = "core/tools/kensai/domain/journey/x.py"
PLANTED_LINE = f"{PLANTED}: sits in core/tools/kensai/domain/journey/"
SERVER_CLOSING = (
    "Each line above names a file below core/tools/kensai/ and one sign that it may be a file of "
    "the kensaiapp server. The kensaiapp server lives in core/mcp/, and no file of it may return "
    "to core/tools/kensai/. The check reads every file git holds below core/tools/kensai/, not "
    "only those a commit adds or changes. A file of the server belongs under core/mcp/. A file "
    "that is not the server's is renamed, moved or changed until no line above names it. A merge "
    "whose commit is refused is left in progress, and git merge --abort undoes it."
)
UNLISTED = "core/tools/new_tool.py"
UNLISTED_LINE = (
    f"{UNLISTED}: this module sits outside core/tools/kensai/ and core/tools/testing/, "
    "and the queue does not list it."
)
MERGE_MESSAGE = "land the work\n\nMerge-Authorized: Developer\nSurface: Claude Code"


def _commit_past_the_hooks_on_work(repo: Path, stub_dir: Path, *paths: str) -> None:
    """Each of `paths` committed with hooks off on `work`, which is checked out."""
    for path in paths:
        _write(repo, path, "NEW = 1\n")
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0


def _merge_by_git(repo: Path, stub_dir: Path, *flags: str) -> subprocess.CompletedProcess[str]:
    """`work` merged into `main` by git's own `git merge --no-ff`, as a hand makes it."""
    _run(repo, stub_dir, "checkout", "-q", "main")
    return _git(repo, stub_dir, "merge", "--no-ff", *flags, "-m", MERGE_MESSAGE, "work")


def _assert_the_merge_is_refused(
    repo: Path, stub_dir: Path, *lines: str
) -> subprocess.CompletedProcess[str]:
    """The one-step merge of `work` stops before its commit, writing each of `lines`."""
    before = _tip(repo, stub_dir)

    result = _merge_by_git(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir) == before
    assert _tip(repo, stub_dir, "MERGE_HEAD") == _tip(repo, stub_dir, "work")
    for line in lines:
        assert line in result.stderr.splitlines()
    return result


def test_a_plain_commit_of_a_planted_server_file_is_refused(tmp_path):
    repo, stub_dir = _scratch_repo(tmp_path)
    _write(repo, PLANTED, "NEW = 1\n")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _commit_count(repo, stub_dir) == 0
    assert PLANTED_LINE in result.stderr.splitlines()
    assert SERVER_CLOSING in result.stderr.splitlines()


def test_a_plain_commit_hears_the_queue_and_server_refusals_together(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _write(repo, UNLISTED, "NEW = 1\n")
    _write(repo, PLANTED, "NEW = 1\n")
    before = _tip(repo, stub_dir, "work")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "work") == before
    assert UNLISTED_LINE in result.stderr.splitlines()
    assert PLANTED_LINE in result.stderr.splitlines()


def test_the_commit_concluding_a_two_step_merge_of_a_server_file_is_refused(tmp_path):
    repo, stub_dir = _instance_repo(tmp_path, {})
    _commit_past_the_hooks_on_work(repo, stub_dir, PLANTED)
    staged = _merge_by_git(repo, stub_dir, "--no-commit")
    assert staged.returncode == 0, staged.stderr
    before = _tip(repo, stub_dir)

    result = _git(repo, stub_dir, "commit", "-m", MERGE_MESSAGE)

    assert result.returncode != 0
    assert _tip(repo, stub_dir) == before
    assert PLANTED_LINE in result.stderr.splitlines()


def test_a_one_step_merge_landing_a_server_file_is_refused(tmp_path):
    repo, stub_dir = _instance_repo(tmp_path, {})
    _commit_past_the_hooks_on_work(repo, stub_dir, PLANTED)

    _assert_the_merge_is_refused(repo, stub_dir, PLANTED_LINE, SERVER_CLOSING)


def test_a_one_step_merge_hears_both_refusals(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _commit_past_the_hooks_on_work(repo, stub_dir, UNLISTED, PLANTED)

    _assert_the_merge_is_refused(repo, stub_dir, UNLISTED_LINE, PLANTED_LINE)


def test_a_one_step_merge_breaking_the_queue_alone_is_refused(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _commit_past_the_hooks_on_work(repo, stub_dir, UNLISTED)

    result = _assert_the_merge_is_refused(repo, stub_dir, UNLISTED_LINE)

    assert SERVER_CLOSING not in result.stderr


# ── a big file a commit touches ends the commit smaller ─────────────────────

BIG = "src/big.py"
MOVED_BIG = "src/moved/big.py"


def _numbered(count: int, name: str = "LINE") -> str:
    """A Python source of `count` counted lines."""
    return "".join(f"{name}_{number} = {number}\n" for number in range(count))


def _size_line(path: str, base_lines: int, lines: int) -> str:
    return (
        f"{path}: this file has {base_lines} counted lines at the base and {lines} in this "
        "commit, over its budget of 400, and this commit does not shrink it."
    )


def _big_repo(tmp_path: Path, branch: str = "main") -> tuple[Path, Path]:
    """A hooked repository whose one commit, on `branch`, holds a 500-line source."""
    repo, stub_dir = _scratch_repo(tmp_path)
    _run(repo, stub_dir, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    _write(repo, BIG, _numbered(500))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    return repo, stub_dir


def _assert_committed(repo: Path, stub_dir: Path) -> None:
    result = _commit_all(repo, stub_dir)
    assert result.returncode == 0, result.stderr


def _assert_refused_for_size(repo: Path, stub_dir: Path, line: str) -> None:
    before = _tip(repo, stub_dir, "HEAD")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "HEAD") == before
    assert line in result.stderr.splitlines()


def test_a_commit_growing_a_big_file_is_refused_naming_it_and_both_sizes(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _write(repo, BIG, _numbered(501))

    _assert_refused_for_size(repo, stub_dir, _size_line(BIG, 500, 501))


def test_a_commit_shrinking_a_big_file_lands(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _write(repo, BIG, _numbered(499))

    _assert_committed(repo, stub_dir)


def test_a_commit_keeping_a_big_files_size_is_refused(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _write(repo, BIG, _numbered(499) + "CHANGED = 1\n")

    _assert_refused_for_size(repo, stub_dir, _size_line(BIG, 500, 500))


def test_a_byte_for_byte_move_of_a_big_file_lands(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    (repo / MOVED_BIG).parent.mkdir(parents=True)
    (repo / BIG).rename(repo / MOVED_BIG)

    _assert_committed(repo, stub_dir)


def test_a_one_step_merge_landing_a_grown_big_file_is_refused_and_left_in_progress(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _write(repo, BIG, _numbered(501))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0

    _assert_the_merge_is_refused(repo, stub_dir, _size_line(BIG, 500, 501))


def test_taking_mains_advance_lands_for_a_big_file_only_main_changed(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _commit_a_note_on_work(repo, stub_dir)
    _run(repo, stub_dir, "checkout", "-q", "main")
    _write(repo, BIG, _numbered(510))
    assert _commit_all(repo, stub_dir, hooks=False).returncode == 0
    _run(repo, stub_dir, "checkout", "-q", "work")
    message = "take main by hand\n\nMerge-Authorized: Developer\nSurface: Claude Code"

    result = _git(repo, stub_dir, "merge", "--no-ff", "-m", message, "main")

    assert result.returncode == 0, result.stdout + result.stderr
    assert _tip(repo, stub_dir, "work^2") == _tip(repo, stub_dir)


def test_a_branch_commit_is_measured_against_main_not_the_last_commit(tmp_path):
    repo, stub_dir = _big_repo(tmp_path)
    _run(repo, stub_dir, "checkout", "-q", "-b", "work")
    _write(repo, BIG, _numbered(490))
    _assert_committed(repo, stub_dir)
    _write(repo, BIG, _numbered(499))
    _assert_committed(repo, stub_dir)
    _write(repo, BIG, _numbered(499) + "BACK = 1\n")

    _assert_refused_for_size(repo, stub_dir, _size_line(BIG, 500, 500))


def test_a_repository_with_no_main_is_measured_against_the_last_commit(tmp_path):
    repo, stub_dir = _big_repo(tmp_path, branch="trunk")
    _write(repo, BIG, _numbered(490))
    _assert_committed(repo, stub_dir)
    _write(repo, BIG, _numbered(491))

    _assert_refused_for_size(repo, stub_dir, _size_line(BIG, 490, 491))


def test_one_commit_hears_the_size_guard_beside_the_other_refusals(tmp_path):
    repo, stub_dir = _queued_repo(tmp_path)
    _write(repo, UNLISTED, "NEW = 1\n")
    _write(repo, BIG, _numbered(401))
    before = _tip(repo, stub_dir, "work")

    result = _commit_all(repo, stub_dir)

    assert result.returncode != 0
    assert _tip(repo, stub_dir, "work") == before
    assert UNLISTED_LINE in result.stderr.splitlines()
    assert (
        f"{BIG}: this file has 0 counted lines at the base and 401 in this commit, so this "
        "commit takes it over its budget of 400."
    ) in result.stderr.splitlines()
