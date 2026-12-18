"""The sealed-size command as a PM run starts it, over real repositories under `tmp_path`."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

COMMAND = Path(__file__).resolve().parents[2] / "kensai/entrypoints/sealed_sizes.py"
REQUEST = "**Category:** refactor\n**Behaviour:** preserving\n**Lane:** full\n"


class Repository:
    """A real repository whose `main` takes each change by a seal's merge."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("base")

    def git(self, *arguments: str) -> str:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        return subprocess.run(
            ["git", "-C", str(self.path), *identity, *arguments],
            check=True, capture_output=True, text=True,
        ).stdout

    def commit(self, subject: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def write(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            path = self.path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def seal(self, key: str, files: dict[str, str]) -> None:
        self.git("checkout", "-q", "-b", key)
        self.write(files)
        self.commit(f"build {key}")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", key, "-m", f"merge: {key} → main — in words")

    def state(self) -> str:
        return self.git("status", "--porcelain") + self.git("rev-parse", "HEAD")


@pytest.fixture
def instance(tmp_path):
    made = Repository(tmp_path / "instance")
    made.write({"core/a.py": "one\n", "core/b.py": "one\n"})
    for project in ("demo", "fresh"):
        card = f"**Product path:** products/{project}\n"
        made.write({f"system/projects/{project}/project.md": card})
    made.commit("two projects")
    return made


def trail(project: str, key: str) -> dict[str, str]:
    return {f"system/projects/{project}/journey/tobiishi/trail/{key}/change_request.md": REQUEST}


def run(instance: Repository, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(COMMAND), "--instance-root", str(instance.path), *arguments],
        capture_output=True, text=True, cwd=instance.path.parent,
    )


def test_a_projects_changes_are_listed_and_nothing_is_written(instance):
    instance.seal("one", trail("demo", "one") | {"core/a.py": "two\n"})
    instance.seal("two", trail("demo", "two") | {"core/b.py": "two\n", "core/c.py": "new\n"})
    before = instance.state()

    done = run(instance, "--project", "demo")

    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.splitlines()[:3] == [
        "The biggest sealed changes of demo, most files first (2 of 2):",
        "- two: 2 files, 1 new; +2 -1 lines; refactor, preserving, full lane",
        "- one: 1 file, 0 new; +1 -1 lines; refactor, preserving, full lane",
    ]
    assert instance.state() == before


def test_the_limit_is_the_callers(instance):
    instance.seal("one", trail("demo", "one") | {"core/a.py": "two\n"})
    instance.seal("two", trail("demo", "two") | {"core/b.py": "two\n"})

    assert "(1 of 2)" in run(instance, "--project", "demo", "--limit", "1").stdout


def test_a_product_in_its_own_repository_is_counted_there(instance, tmp_path):
    product = Repository(tmp_path / "product")
    instance.write(
        {"system/projects/demo/project.md": f"**Product path:** {product.path}\n"})
    instance.commit("the product has a repository of its own")
    product.seal("one", {"a.py": "new\n", "b.py": "new\n"})
    instance.seal("one", trail("demo", "one"))

    assert "- one: 2 files, 2 new;" in run(instance, "--project", "demo").stdout


def test_a_project_that_sealed_nothing_is_handed_the_instances_changes(instance):
    instance.seal("one", trail("demo", "one") | {"core/a.py": "two\n"})

    lines = run(instance, "--project", "fresh").stdout.splitlines()

    assert lines[0] == (
        "fresh has no sealed change of its own to compare with, so these are the instance's.")
    assert lines[2].startswith("- demo, one: 1 file,")


def test_the_whole_instance_is_listed_when_the_call_asks_for_it(instance):
    instance.seal("one", trail("demo", "one") | {"core/a.py": "two\n"})
    instance.seal("two", trail("fresh", "two") | {"core/b.py": "two\n", "core/c.py": "new\n"})

    lines = run(instance, "--project", "demo", "--whole-instance").stdout.splitlines()

    assert "the whole instance, demo included" in lines[0]
    assert [line.split(":")[0] for line in lines[1:3]] == ["- fresh, two", "- demo, one"]


def test_a_history_that_cannot_be_read_is_said_and_the_command_still_succeeds(tmp_path, instance):
    instance.write(trail("demo", "one"))
    instance.git("branch", "-m", "main", "trunk")

    done = run(instance, "--project", "demo")

    assert done.returncode == 0
    assert "Not read: demo (git: fatal:" in done.stdout


@pytest.mark.parametrize(
    "arguments",
    [("--project", "nowhere"), ("--project", "demo", "--limit", "0"), ("--project", "../demo"), ()],
)
def test_a_call_that_cannot_be_answered_exits_two_with_the_reason(instance, arguments):
    done = run(instance, *arguments)

    assert (done.returncode, done.stdout) == (2, "")
    assert "error: " in done.stderr
