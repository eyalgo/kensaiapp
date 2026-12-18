"""The seed-item check as git runs it: commits and merges through this checkout's hooks."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3]
GITHOOKS = CORE / "githooks"

TRAILERS = "Role: Developer\nSurface: Claude Code"
MERGE_TRAILERS = "Merge-Authorized: the owner\nSurface: Claude Code"

SEED = "system/nemawashi/x.md"
BOLD = "- [ ] **name-the-journey** — one owner for the concepts"
UNREADABLE = "shukuba-open cannot read this item"
CLOSING_OPENS = "Each line above names a seed"


class Repo:
    """A scratch repository hooked to this checkout's shims."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def git(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
        )

    def run(self, *args: str) -> str:
        result = self.git(*args)
        assert result.returncode == 0, result.stderr
        return result.stdout

    def configure(self) -> None:
        self.run("config", "user.email", "t@example.com")
        self.run("config", "user.name", "t")
        self.run("config", "core.hooksPath", str(GITHOOKS))

    def write(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def move(self, source: str, target: str) -> None:
        (self.root / target).parent.mkdir(parents=True, exist_ok=True)
        self.run("mv", "--", source, target)

    def commit(self, *flags: str) -> subprocess.CompletedProcess[str]:
        self.run("add", "-A")
        return self.git("commit", *flags, "-m", f"subject\n\n{TRAILERS}")

    def land(self, path: str, text: str, *flags: str) -> None:
        self.write(path, text)
        result = self.commit(*flags)
        assert result.returncode == 0, result.stderr

    def tip(self) -> str:
        return self.run("rev-parse", "HEAD").strip()


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    """A hooked repository on `main`, with one commit."""
    root = tmp_path / "scratch"
    root.mkdir()
    made = Repo(root)
    made.run("init", "-q", "-b", "main")
    made.configure()
    made.land("README.md", "A scratch repository.\n")
    return made


def seed(*items: str) -> str:
    return "\n".join(["# Seed", "", "## Stations", *items, ""])


def assert_refused(repo: Repo, *expected: str) -> str:
    before = repo.tip()
    result = repo.commit()
    assert result.returncode == 1, result.stderr
    for text in expected:
        assert text in result.stderr
    assert repo.tip() == before
    return result.stderr


def assert_passes(repo: Repo) -> None:
    result = repo.commit()
    assert result.returncode == 0, result.stderr
    assert CLOSING_OPENS not in result.stderr


@pytest.mark.parametrize(
    ("item", "reason"),
    [
        pytest.param("- [X] done-one — clause", "the box is [X]", id="a"),
        pytest.param("- [ ]", "nothing follows the box", id="b"),
        pytest.param("- [x]done-one — clause", "no space or tab follows the box", id="c"),
        pytest.param("- [ ] — a clause with no name", "no name stands before the dash", id="d"),
        pytest.param("- [ ] next-one —", "no clause follows the dash", id="e"),
        pytest.param("* [ ] next-one — clause", "the box follows a marker other than", id="f"),
    ],
)
def test_a_malformed_added_item_is_refused(repo, item, reason):
    repo.write(SEED, seed(item))

    assert_refused(repo, f"{SEED}:4: ", reason)


@pytest.mark.parametrize(
    ("reworded", "reason"),
    [
        pytest.param("- [ ] a-station —", "no clause follows the dash", id="malformed"),
        pytest.param("- [ ] **a-station** — reaches X", UNREADABLE, id="unreadable"),
    ],
)
def test_a_reworded_item_that_is_malformed_or_unreadable_is_refused(repo, reworded, reason):
    repo.land(SEED, seed("- [ ] a-station — reaches X"))
    repo.write(SEED, seed(reworded))

    assert_refused(repo, f"{SEED}:4: ", reason)


@pytest.mark.parametrize(
    "item",
    ["- [ ] the-threats-file —\n  the clause on the next line", BOLD],
    ids=["dash-at-end", "bold-name"],
)
def test_a_dash_at_end_and_a_bold_name_item_are_each_refused(repo, item):
    repo.write(SEED, seed(item))

    assert_refused(repo, f"{SEED}:4: {UNREADABLE}")


def test_unticking_an_unreadable_item_is_refused(repo):
    repo.land(SEED, seed(BOLD.replace("[ ]", "[x]")), "--no-verify")
    repo.write(SEED, seed(BOLD))

    assert_refused(repo, f"{SEED}:4: {UNREADABLE}")


def test_a_same_name_copy_in_another_seedbed_is_refused(repo):
    repo.land(SEED, seed(BOLD), "--no-verify")
    copy = "system/projects/demo/journey/nemawashi/x.md"
    repo.write(copy, seed(BOLD))

    written = assert_refused(repo, f"{copy}:4: {UNREADABLE}")

    assert f"{SEED}:" not in written


@pytest.mark.parametrize(
    "template",
    [
        "templates/project-templates/setup_seed_template.md",
        "templates/project-templates/setup_seed_prd_and_finish_line_template.md",
        "templates/instance_setup_seed_template.md",
    ],
    ids=["project", "prd-and-finish-line", "instance"],
)
def test_a_seed_stamped_from_each_setup_template_passes(repo, template):
    text = (CORE / template).read_text(encoding="utf-8")
    repo.write(SEED, text.replace("<project>", "demo").replace("<instance>", "demo"))

    assert_passes(repo)


def test_a_tick_passes_and_each_move_passes(repo):
    other = "- [ ] **another-one** — more"
    repo.land(SEED, seed(BOLD, other), "--no-verify")
    repo.write(SEED, seed(BOLD.replace("[ ]", "[x]"), other))
    assert_passes(repo)

    at = SEED
    for target in (
        "system/nemawashi/trail/x.md",
        "system/nemawashi/drop/x.md",
        "system/nemawashi/unpicked/x.md",
        SEED,
    ):
        repo.move(at, target)
        assert_passes(repo)
        at = target


def test_an_archived_seed_and_a_template_edit_are_not_judged(repo):
    repo.write("system/archive/projects/demo/old/journey/nemawashi/a.md", seed(BOLD))
    repo.write("core/templates/instance_setup_seed_template.md", seed(BOLD))

    assert_passes(repo)


def test_a_seed_named_with_a_leading_dash_is_refused_by_name(repo):
    path = "system/nemawashi/-x.md"
    repo.write(path, seed("- [X] a-new-station — reaches X"))

    assert_refused(repo, f"{path}:4: the box is [X]", f"; {UNREADABLE}")


def test_an_escape_character_in_a_path_is_written_as_hex(repo):
    repo.write("system/nemawashi/a\x1bb.md", seed(BOLD))

    written = assert_refused(repo, f"system/nemawashi/a\\x1bb.md:4: {UNREADABLE}")

    assert "\x1b" not in written


def test_stderr_holds_each_line_and_the_closing_text_once(repo):
    repo.write(SEED, seed(BOLD, "- [ ] **another-one** — more"))

    written = assert_refused(repo)

    assert written.count(f"{SEED}:4: ") == 1
    assert written.count(f"{SEED}:5: ") == 1
    assert written.count(CLOSING_OPENS) == 1


def test_a_refused_commit_hears_this_check_and_another_checker(repo):
    repo.write(SEED, seed(BOLD))
    repo.write("core/doctrine/x.md", "Status: stub\n")

    assert_refused(repo, f"{SEED}:4: {UNREADABLE}", "core/doctrine/x.md")


def _branches_apart(repo: Repo, item: str) -> None:
    """`work` holds `item` in a seed, committed past the hooks, and `main` has moved on."""
    repo.run("checkout", "-q", "-b", "work")
    repo.land(SEED, seed(item), "--no-verify")
    repo.run("checkout", "-q", "main")
    repo.land("NOTES.md", "A note.\n")


def _merge(repo: Repo) -> subprocess.CompletedProcess[str]:
    return repo.git("merge", "--no-ff", "-m", f"merge: work\n\n{MERGE_TRAILERS}", "work")


def test_a_two_step_merge_passes_the_merged_branchs_items(repo):
    _branches_apart(repo, BOLD)
    repo.run("merge", "--no-ff", "--no-commit", "work")

    result = repo.git("commit", "-m", f"merge: work\n\n{MERGE_TRAILERS}")

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "item",
    [BOLD, "- [X] a-new-station — reaches X"],
    ids=["unreadable", "malformed"],
)
def test_a_one_step_merge_passes_the_merged_branchs_items(repo, item):
    _branches_apart(repo, item)

    result = _merge(repo)

    assert result.returncode == 0, result.stderr
    assert CLOSING_OPENS not in result.stderr


def test_a_merge_made_by_git_pull_passes_the_pulled_items(repo, tmp_path):
    clone = Repo(tmp_path / "clone")
    repo.run("clone", "-q", str(repo.root), str(clone.root))
    clone.configure()
    repo.land(SEED, seed(BOLD), "--no-verify")
    clone.land("NOTES.md", "A note.\n")
    editor = tmp_path / "editor.sh"
    editor.write_text(f"#!/bin/sh\nprintf 'merge: pulled\\n\\n{MERGE_TRAILERS}\\n' > \"$1\"\n")
    editor.chmod(0o755)

    result = clone.git(
        "pull", "--no-rebase", "--no-ff", "--edit", "origin", "main", GIT_EDITOR=str(editor)
    )

    assert result.returncode == 0, result.stderr
    assert len(clone.run("rev-list", "--parents", "-n", "1", "HEAD").split()) == 3


def test_a_one_step_merge_that_writes_a_refused_item_is_refused_and_left_in_progress(repo):
    """Each side rewords another line of one item, so the merge's item stands in neither."""
    lines = [BOLD, "      two", "      three", "      four", "      five"]
    repo.land(SEED, seed(*lines), "--no-verify")
    repo.run("checkout", "-q", "-b", "work")
    repo.land(SEED, seed(*lines[:-1], "      five reworded"), "--no-verify")
    repo.run("checkout", "-q", "main")
    repo.land(SEED, seed(lines[0], "      two reworded", *lines[2:]), "--no-verify")
    before = repo.tip()

    result = _merge(repo)

    assert result.returncode != 0
    assert f"{SEED}:4: {UNREADABLE}" in result.stderr
    assert repo.tip() == before
    assert (repo.root / ".git" / "MERGE_HEAD").exists()
