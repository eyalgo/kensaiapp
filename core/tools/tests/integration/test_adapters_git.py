"""Layer-2 tests of the command-line git adapter, through the real `SubprocessRunner`.

Some start only a stub git program the test writes under its own `tmp_path`, with an empty
environment. The `git_path` cases, the merge-base cases and the index cases run the real git over a
repository made under `tmp_path`.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports.git import FileChange, GitError, IndexEntry, TreeEntry
from kensai.ports.process_runner import Completed


# --- the adapter against a stub git program the test writes ------------------------------------


def adapter_over_stub_git(directory: Path, script: str) -> CommandLineGit:
    """The adapter over the real runner, its program a stub git running `script` in `directory`."""
    stub = directory / "git"
    stub.write_text(f"#!{sys.executable}\n{script}")
    stub.chmod(0o755)
    return CommandLineGit(runner=SubprocessRunner(), program=stub, env={})


def test_head_runs_only_a_stub_git_program_written_under_tmp_path(tmp_path):
    adapter = adapter_over_stub_git(tmp_path, "print('fedcba98')\n")

    assert adapter.head(tmp_path) == "fedcba98"


def test_blob_bytes_returns_non_utf8_content_through_the_real_runner(tmp_path):
    adapter = adapter_over_stub_git(
        tmp_path, "import sys\nsys.stdout.buffer.write(bytes([0xff, 0xfe, 0x00]))\n"
    )

    assert adapter.blob_bytes(tmp_path, "abc") == b"\xff\xfe\x00"


# --- layer 2: a folder of `.` handed to a stub git -----------------------------------------------

# One path at the top level, one in a folder outside every module root, one under `core/tools/`.
ENTRIES_ACROSS_THE_REPOSITORY = {
    "core/tools/tool.py": TreeEntry("100644", "aaa"),
    "docs/note.md": TreeEntry("100644", "bbb"),
    "top.txt": TreeEntry("100644", "ccc"),
}

# The stub records its arguments, and prints its listing only when `.` is one of them.
LISTING_STUB = """\
import json
import sys
from pathlib import Path

partial = Path({record!r} + ".partial")
partial.write_text(json.dumps(sys.argv[1:]))
partial.rename({record!r})
if "." in sys.argv[1:]:
    sys.stdout.write({listing!r})
"""


def adapter_over_listing_stub(directory: Path, listing: str) -> tuple[CommandLineGit, Path]:
    """The adapter over a stub git holding `listing`, and the file it records its arguments in."""
    record = directory / "arguments.json"
    script = LISTING_STUB.format(record=str(record), listing=listing)
    return adapter_over_stub_git(directory, script), record


def test_staged_entries_under_dot_lists_every_path(tmp_path):
    # As `git ls-files --stage -z` writes it: mode, object id and stage, then the path.
    listing = (
        "100644 aaa 0\tcore/tools/tool.py\0"
        "100644 bbb 0\tdocs/note.md\0"
        "100644 ccc 0\ttop.txt\0"
    )
    adapter, record = adapter_over_listing_stub(tmp_path, listing)

    entries = adapter.staged_entries(tmp_path, under=(".",))

    assert entries == ENTRIES_ACROSS_THE_REPOSITORY
    assert json.loads(record.read_text()) == ["ls-files", "--stage", "-z", "--", "."]


def test_tree_entries_under_dot_lists_every_blob(tmp_path):
    # As `git ls-tree -r -z` writes it: mode, kind and object id, then the path.
    listing = (
        "100644 blob aaa\tcore/tools/tool.py\0"
        "100644 blob bbb\tdocs/note.md\0"
        "100644 blob ccc\ttop.txt\0"
    )
    adapter, record = adapter_over_listing_stub(tmp_path, listing)

    entries = adapter.tree_entries(tmp_path, "HEAD", under=(".",))

    assert entries == ENTRIES_ACROSS_THE_REPOSITORY
    assert json.loads(record.read_text()) == ["ls-tree", "-r", "-z", "HEAD", "--", "."]


# --- layer 2: the real git over a repository under tmp_path --------------------------------------


def real_git(home: Path) -> CommandLineGit:
    """The adapter over the machine's git program, with an environment that reads no user setup."""
    env = {"HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
    return CommandLineGit(runner=SubprocessRunner(), program=Path(shutil.which("git")), env=env)


def new_repository(path: Path) -> Path:
    """A repository at `path` holding one empty commit."""
    path.mkdir()
    runner = SubprocessRunner()
    env = {"HOME": str(path.parent), "GIT_CONFIG_NOSYSTEM": "1"}
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for arguments in (["init", "-q"], [*identity, "commit", "-q", "--allow-empty", "-m", "base"]):
        completed = runner.run([shutil.which("git"), *arguments], cwd=path, env=env, input="")
        assert completed.exit_code == 0, completed.stderr
    return path


def test_git_path_in_a_real_repository_is_under_its_git_directory(tmp_path):
    repo = new_repository(tmp_path / "repo")

    path = real_git(tmp_path).git_path(repo, "MERGE_HEAD")

    assert path == repo / ".git" / "MERGE_HEAD"
    assert not path.exists()


def test_git_path_in_a_linked_worktree_names_that_worktrees_git_directory(tmp_path):
    repo = new_repository(tmp_path / "repo")
    git = real_git(tmp_path)
    linked = tmp_path / "linked"
    git.worktree_add(repo, linked, branch="side", start="HEAD")

    path = git.git_path(linked, "MERGE_HEAD")

    assert path.resolve() == (repo / ".git" / "worktrees" / "linked" / "MERGE_HEAD").resolve()


# --- layer 2: the merge base, over real git in a scratch repository ------------------------------


def git_environment(home: Path) -> dict[str, str]:
    """An environment under which git reads no configuration but the repository's own."""
    return {
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "a",
        "GIT_AUTHOR_EMAIL": "a@example.invalid",
        "GIT_COMMITTER_NAME": "a",
        "GIT_COMMITTER_EMAIL": "a@example.invalid",
    }


class ScratchRepo:
    """A repository on `main` under `tmp_path`, committing empty commits."""

    def __init__(self, directory: Path) -> None:
        program = shutil.which("git")
        assert program is not None
        self._program = program
        self._env = git_environment(directory)
        self.git = CommandLineGit(runner=SubprocessRunner(), program=Path(program), env=self._env)
        self.path = directory / "repo"
        self.path.mkdir()
        self.run("init", "--quiet", "--initial-branch=main")

    def run(self, *arguments: str) -> None:
        argv = [self._program, *arguments]
        completed = SubprocessRunner().run(argv, cwd=self.path, env=self._env, input="")
        assert completed.exit_code == 0, completed.stderr

    def commit(self, message: str) -> str:
        self.run("commit", "--quiet", "--allow-empty", "-m", message)
        return self.git.head(self.path)


def test_merge_base_of_two_branches_is_their_fork_point(tmp_path):
    repo = ScratchRepo(tmp_path)
    fork = repo.commit("fork")
    repo.run("checkout", "--quiet", "-b", "side")
    repo.commit("side")
    repo.run("checkout", "--quiet", "main")
    repo.commit("main advances")

    assert repo.git.merge_base(repo.path, "main", "side") == fork


def test_merge_base_against_a_merge_of_two_is_the_base_of_the_merge(tmp_path):
    repo = ScratchRepo(tmp_path)
    fork = repo.commit("fork")
    repo.run("checkout", "--quiet", "-b", "side")
    repo.commit("side")
    repo.run("checkout", "--quiet", "main")
    main_tip = repo.commit("main advances")
    repo.run("checkout", "--quiet", "side")

    assert repo.git.merge_base(repo.path, "main", "HEAD") == fork
    assert repo.git.merge_base(repo.path, "main", "HEAD", main_tip) == main_tip


def test_merge_base_of_unrelated_histories_is_none(tmp_path):
    repo = ScratchRepo(tmp_path)
    repo.commit("on main")
    repo.run("checkout", "--quiet", "--orphan", "apart")
    repo.commit("shares nothing")

    assert repo.git.merge_base(repo.path, "main", "apart") is None


def test_merge_base_of_an_unknown_revision_raises_git_error(tmp_path):
    repo = ScratchRepo(tmp_path)
    repo.commit("on main")

    with pytest.raises(GitError):
        repo.git.merge_base(repo.path, "main", "no-such-revision")


# --- layer 2: the index operations, over real git -------------------------------------------------


class WorkRepo(ScratchRepo):
    """A scratch repository whose files the test writes, with one first commit."""

    def __init__(self, directory: Path) -> None:
        super().__init__(directory)
        self.write("base.txt", "base\n")
        self.run("add", "base.txt")
        self.commit("base")

    def write(self, name: str, content: str) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def stage(self, name: str, content: str) -> None:
        self.write(name, content)
        self.run("add", "--", name)

    def output(self, *arguments: str) -> str:
        argv = [self._program, *arguments]
        completed = SubprocessRunner().run(argv, cwd=self.path, env=self._env, input="")
        assert completed.exit_code == 0, completed.stderr
        return completed.stdout

    def index(self) -> str:
        return self.output("ls-files", "--stage")

    def hook(self, name: str, script: str) -> None:
        path = self.path / ".git" / "hooks" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{script}")
        path.chmod(0o755)

    def conflict(self, name: str) -> None:
        """Leave `name` unmerged, at stages 1 to 3."""
        self.stage(name, "common\n")
        self.commit("common")
        self.run("checkout", "--quiet", "-b", "side")
        self.stage(name, "side\n")
        self.commit("side")
        self.run("checkout", "--quiet", "main")
        self.stage(name, "main\n")
        self.commit("main")
        argv = [self._program, "merge", "side"]
        merged = SubprocessRunner().run(argv, cwd=self.path, env=self._env, input="")
        assert merged.exit_code != 0


def paths_of(entries):
    return [entry.path for entry in entries]


def test_index_entries_lists_the_whole_index_from_a_subfolder(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("sub/inner.txt", "inner\n")

    entries = repo.git.index_entries(repo.path / "sub", index_file=None)

    assert paths_of(entries) == ["base.txt", "sub/inner.txt"]
    blob = repo.output("rev-parse", ":base.txt").strip()
    assert entries[0] == IndexEntry("base.txt", "100644", blob, 0)


def test_index_entries_reports_every_stage_of_a_conflict(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.conflict("both.txt")

    entries = repo.git.index_entries(repo.path, index_file=None)

    assert [entry.stage for entry in entries if entry.path == "both.txt"] == [1, 2, 3]


def test_set_index_entries_removes_every_stage_then_writes(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.conflict("both.txt")
    blob = repo.output("rev-parse", ":base.txt").strip()
    inside = IndexEntry("base.txt/inside.txt", "100755", blob, 0)

    repo.git.set_index_entries(
        repo.path / ".git" / "..", [inside], removed=["both.txt", "base.txt"], index_file=None
    )

    assert repo.git.index_entries(repo.path, index_file=None) == [inside]


def test_set_index_entries_writes_the_stages_of_a_conflict_back(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.conflict("both.txt")
    before = repo.git.index_entries(repo.path, index_file=None)
    repo.run("add", "both.txt")

    repo.git.set_index_entries(
        repo.path,
        [entry for entry in before if entry.path == "both.txt"],
        removed=["both.txt"],
        index_file=None,
    )

    assert repo.git.index_entries(repo.path, index_file=None) == before


def test_set_index_entries_from_a_subfolder_takes_paths_from_the_top_level(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("sub/inner.txt", "inner\n")
    blob = repo.output("rev-parse", ":base.txt").strip()

    repo.git.set_index_entries(
        repo.path / "sub",
        [IndexEntry("top.txt", "100644", blob, 0)],
        removed=["base.txt"],
        index_file=None,
    )

    assert paths_of(repo.git.index_entries(repo.path, index_file=None)) == [
        "sub/inner.txt",
        "top.txt",
    ]


def test_set_index_entries_treats_a_dash_name_as_a_path(tmp_path):
    repo = WorkRepo(tmp_path)
    blob = repo.output("rev-parse", ":base.txt").strip()
    dash = IndexEntry("-A", "100644", blob, 0)

    repo.git.set_index_entries(repo.path, [dash], removed=[], index_file=None)
    assert paths_of(repo.git.index_entries(repo.path, index_file=None)) == ["-A", "base.txt"]

    repo.git.set_index_entries(repo.path, [], removed=["-A"], index_file=None)
    assert paths_of(repo.git.index_entries(repo.path, index_file=None)) == ["base.txt"]


@pytest.mark.parametrize(
    "name",
    [
        b"latin-\xff.txt".decode("utf-8", errors="surrogateescape"),
        'quo"te\\and\ttab\nand-newline.txt',
        "見本.md",
    ],
)
def test_a_non_utf8_path_lists_and_writes_back(tmp_path, name):
    repo = WorkRepo(tmp_path)
    blob = repo.output("rev-parse", ":base.txt").strip()
    entry = IndexEntry(name, "100644", blob, 0)

    repo.git.set_index_entries(repo.path, [entry], removed=[], index_file=None)
    listed = repo.git.index_entries(repo.path, index_file=None)

    assert entry in listed
    repo.git.set_index_entries(repo.path, listed, removed=[name], index_file=None)
    assert repo.git.index_entries(repo.path, index_file=None) == listed
    assert name in repo.git.staged_paths(repo.path)


def test_set_index_entries_refused_by_git_raises_git_error(tmp_path):
    repo = WorkRepo(tmp_path)
    (repo.path / ".git" / "index.lock").write_text("")

    with pytest.raises(GitError):
        repo.git.set_index_entries(repo.path, [], removed=["base.txt"], index_file=None)


def test_an_index_file_call_leaves_the_real_index_unchanged(tmp_path):
    repo = WorkRepo(tmp_path)
    before = repo.index()
    private = tmp_path / "private-index"
    blob = repo.output("rev-parse", ":base.txt").strip()
    other = IndexEntry("other.txt", "100644", blob, 0)

    repo.git.fill_index(repo.path, "HEAD", index_file=private)
    repo.git.set_index_entries(repo.path, [other], removed=["base.txt"], index_file=private)

    assert repo.git.index_entries(repo.path, index_file=private) == [other]
    assert repo.index() == before
    assert paths_of(repo.git.index_entries(repo.path, index_file=None)) == ["base.txt"]


def test_fill_index_with_a_revision_and_with_none(tmp_path):
    repo = WorkRepo(tmp_path)
    first = repo.git.head(repo.path)
    repo.stage("later.txt", "later\n")
    repo.commit("later")
    repo.stage("staged.txt", "staged\n")
    private = tmp_path / "private-index"

    repo.git.fill_index(repo.path, first, index_file=private)
    assert paths_of(repo.git.index_entries(repo.path, index_file=private)) == ["base.txt"]

    repo.git.fill_index(repo.path, None, index_file=private)
    assert repo.git.index_entries(repo.path, index_file=private) == []


def test_fill_index_with_an_unknown_revision_raises_git_error(tmp_path):
    repo = WorkRepo(tmp_path)

    with pytest.raises(GitError):
        repo.git.fill_index(repo.path, "no-such-revision", index_file=tmp_path / "private-index")


def test_staged_paths_gives_a_non_ascii_name_raw_and_a_rename_as_two_paths(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("見本.md", "sample\n")
    repo.run("mv", "base.txt", "moved.txt")

    staged = repo.git.staged_paths(repo.path)

    assert sorted(staged) == ["base.txt", "moved.txt", "見本.md"]


def test_repo_prefix_at_the_top_and_in_a_subfolder(tmp_path):
    repo = WorkRepo(tmp_path)
    (repo.path / "products" / "demo").mkdir(parents=True)

    assert repo.git.repo_prefix(repo.path) == ""
    assert repo.git.repo_prefix(repo.path / "products" / "demo") == "products/demo/"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (".", {"sub/own.txt", "sub/other.txt"}),
        ("./own.txt", {"sub/own.txt"}),
        ("{absolute}", {"sub/own.txt"}),
        ("*.txt", {"sub/own.txt", "sub/other.txt"}),
        ("../sub", {"sub/own.txt", "sub/other.txt"}),
        ("-A", set()),
        ("no-such.txt", set()),
    ],
)
def test_matching_paths_reads_values_as_add_does(tmp_path, value, expected):
    repo = WorkRepo(tmp_path)
    repo.stage("sub/own.txt", "own\n")
    repo.stage("sub/other.txt", "other\n")
    value = value.format(absolute=(repo.path / "sub" / "own.txt").resolve())

    assert repo.git.matching_paths(repo.path / "sub", [value]) == expected


@pytest.mark.parametrize("operation", ["stage_additions", "stage_removals"])
def test_stage_additions_of_dash_a_stages_nothing_and_fails(tmp_path, operation):
    repo = WorkRepo(tmp_path)
    repo.write("base.txt", "changed\n")
    repo.write("new.txt", "new\n")
    before = repo.index()

    completed = getattr(repo.git, operation)(repo.path, ["-A"])

    assert completed.exit_code != 0
    assert "-A" in completed.stderr
    assert repo.index() == before


def test_stage_additions_and_removals_change_the_index(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.write("-own.txt", "own\n")

    added = repo.git.stage_additions(repo.path, ["-own.txt"])
    removed = repo.git.stage_removals(repo.path, ["base.txt"])

    assert (added.exit_code, removed.exit_code) == (0, 0)
    assert removed.stdout == "rm 'base.txt'\n"
    assert paths_of(repo.git.index_entries(repo.path, index_file=None)) == ["-own.txt"]


def test_staging_nothing_starts_no_process(tmp_path):
    adapter = adapter_over_stub_git(tmp_path, "raise SystemExit('git was run')\n")

    assert adapter.stage_additions(tmp_path, []) == Completed(0, "", "")
    assert adapter.stage_removals(tmp_path, []) == Completed(0, "", "")
    assert adapter.matching_paths(tmp_path, []) == set()
    adapter.set_index_entries(tmp_path, [], removed=[], index_file=None)


def test_commit_index_commits_from_the_given_index_and_runs_the_hooks(tmp_path):
    repo = WorkRepo(tmp_path)
    private = tmp_path / "private-index"
    repo.git.fill_index(repo.path, "HEAD", index_file=private)
    repo.stage("own.txt", "own\n")
    own = [e for e in repo.git.index_entries(repo.path, index_file=None) if e.path == "own.txt"]
    repo.git.set_index_entries(repo.path, own, removed=[], index_file=private)
    repo.stage("other.txt", "other\n")
    seen = tmp_path / "seen"
    repo.hook("pre-commit", f"git diff --cached --name-only > '{seen}'\n")
    repo.hook("commit-msg", f"cp \"$1\" '{tmp_path / 'message'}'\n")
    before = repo.index()

    completed = repo.git.commit_index(
        repo.path, "subject\n\nbody  \n# kept\n", index_file=private, allow_empty=False, only=()
    )

    assert completed.exit_code == 0, completed.stderr
    assert seen.read_text() == "own.txt\n"
    assert (tmp_path / "message").exists()
    assert repo.output("show", "--name-only", "--format=", "HEAD") == "own.txt\n"
    # The cleanup `git commit -m` gives: trailing space stripped, a `#` line kept.
    assert repo.output("log", "-1", "--format=%B") == "subject\n\nbody\n# kept\n\n"
    assert repo.index() == before


def test_commit_index_only_and_allow_empty(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("own.txt", "own\n")
    repo.stage("other.txt", "other\n")

    only = repo.git.commit_index(
        repo.path, "only", index_file=None, allow_empty=False, only=["own.txt"]
    )

    assert only.exit_code == 0, only.stderr
    assert repo.output("show", "--name-only", "--format=", "HEAD") == "own.txt\n"
    assert repo.git.staged_paths(repo.path) == ["other.txt"]

    private = tmp_path / "private-index"
    repo.git.fill_index(repo.path, "HEAD", index_file=private)
    refused = repo.git.commit_index(
        repo.path, "empty", index_file=private, allow_empty=False, only=()
    )
    empty = repo.git.commit_index(repo.path, "empty", index_file=private, allow_empty=True, only=())

    assert refused.exit_code != 0
    assert empty.exit_code == 0, empty.stderr
    assert repo.output("show", "--name-only", "--format=", "HEAD") == ""


def test_commit_index_returns_a_hook_refusal_without_raising(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("own.txt", "own\n")
    repo.hook("pre-commit", "echo 'refused by the hook' >&2\nexit 1\n")
    head = repo.git.head(repo.path)

    completed = repo.git.commit_index(
        repo.path, "subject", index_file=None, allow_empty=False, only=()
    )

    assert completed.exit_code != 0
    assert "refused by the hook" in completed.stderr
    assert repo.git.head(repo.path) == head


@pytest.mark.parametrize("linked", [False, True])
def test_private_index_gives_two_paths_and_discard_leaves_neither(tmp_path, linked):
    repo = WorkRepo(tmp_path)
    folder = repo.path
    git_directory = repo.path / ".git"
    if linked:
        folder = tmp_path / "linked"
        repo.git.worktree_add(repo.path, folder, branch="side", start="HEAD")
        git_directory = git_directory / "worktrees" / "linked"
    entries_before = sorted(path.name for path in git_directory.iterdir())

    first = repo.git.private_index(folder)
    second = repo.git.private_index(folder)

    assert first != second
    for index_file in (first, second):
        assert index_file.is_absolute()
        assert git_directory.resolve() in index_file.resolve().parents
        assert not index_file.exists()
        repo.git.fill_index(folder, "HEAD", index_file=index_file)
    repo.git.discard_index(first)
    repo.git.discard_index(second)
    assert sorted(path.name for path in git_directory.iterdir()) == entries_before


# --- layer 2: the last commit that touched a path, over real git ---------------------------------


def commit_file(repo: WorkRepo, name: str, content: str) -> str:
    """Commit `content` at `name` and return the id of the commit that holds it."""
    repo.stage(name, content)
    return repo.commit(f"touch {name}")


def test_last_commit_touching_names_the_last_commit_that_touched_a_file(tmp_path):
    repo = WorkRepo(tmp_path)
    commit_file(repo, "kept.txt", "one\n")
    second = commit_file(repo, "kept.txt", "two\n")
    commit_file(repo, "other.txt", "elsewhere\n")

    answer = repo.git.last_commit_touching(repo.path, "kept.txt", revision="HEAD")

    assert answer == second


def test_last_commit_touching_names_a_folder_given_with_a_slash_at_its_end(tmp_path):
    repo = WorkRepo(tmp_path)
    commit_file(repo, "leaf", "a file, not a folder\n")
    commit_file(repo, "folder/one.txt", "one\n")
    last_in_folder = commit_file(repo, "folder/two.txt", "two\n")
    commit_file(repo, "other.txt", "elsewhere\n")

    assert repo.git.last_commit_touching(repo.path, "folder/", revision="HEAD") == last_in_folder
    # A `/` at the end names a folder only, so the file `leaf` is not what the answer reads.
    assert repo.git.last_commit_touching(repo.path, "leaf/", revision="HEAD") is None


def test_last_commit_touching_does_not_see_a_commit_beyond_the_revision(tmp_path):
    repo = WorkRepo(tmp_path)
    earlier = commit_file(repo, "kept.txt", "one\n")
    commit_file(repo, "kept.txt", "two\n")

    answer = repo.git.last_commit_touching(repo.path, "kept.txt", revision=earlier)

    assert answer == earlier


def test_last_commit_touching_gives_none_for_a_path_no_commit_touched(tmp_path):
    repo = WorkRepo(tmp_path)

    assert repo.git.last_commit_touching(repo.path, "never-there.txt", revision="HEAD") is None


def test_last_commit_touching_raises_git_error_for_an_unknown_revision(tmp_path):
    repo = WorkRepo(tmp_path)

    with pytest.raises(GitError):
        repo.git.last_commit_touching(repo.path, "base.txt", revision="no-such-revision")


# --- layer 2: the paths that differ from a revision, over real git --------------------------------


def test_changed_paths_counts_a_staged_edit_and_an_unstaged_one(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("staged.txt", "new\n")
    repo.write("base.txt", "edited but not staged\n")

    assert repo.git.changed_paths(repo.path, "HEAD") == ["base.txt", "staged.txt"]


def test_changed_paths_names_a_deleted_file(tmp_path):
    repo = WorkRepo(tmp_path)
    (repo.path / "base.txt").unlink()

    assert repo.git.changed_paths(repo.path, "HEAD") == ["base.txt"]


def test_changed_paths_gives_a_rename_as_its_two_halves(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.run("mv", "base.txt", "moved.txt")

    assert repo.git.changed_paths(repo.path, "HEAD") == ["base.txt", "moved.txt"]


def test_changed_paths_gives_a_non_ascii_name_raw(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.stage("見本.md", "sample\n")

    assert repo.git.changed_paths(repo.path, "HEAD") == ["見本.md"]


def test_changed_paths_leaves_an_untracked_file_out(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.write("loose.txt", "never added\n")

    assert repo.git.changed_paths(repo.path, "HEAD") == []


def test_changed_paths_gives_paths_from_the_top_when_asked_in_a_subfolder(tmp_path):
    repo = WorkRepo(tmp_path)
    (repo.path / "products" / "demo").mkdir(parents=True)
    repo.write("base.txt", "edited\n")

    assert repo.git.changed_paths(repo.path / "products" / "demo", "HEAD") == ["base.txt"]


def test_changed_paths_raises_git_error_for_an_unknown_revision(tmp_path):
    repo = WorkRepo(tmp_path)

    with pytest.raises(GitError):
        repo.git.changed_paths(repo.path, "no-such-revision")


def test_changed_paths_raises_git_error_for_a_name_that_is_both_a_ref_and_a_file(tmp_path):
    repo = WorkRepo(tmp_path)
    repo.run("branch", "both")
    repo.write("both", "a file of the same name\n")

    with pytest.raises(GitError):
        repo.git.changed_paths(repo.path, "both")


# --- layer 2: what each commit changed against another, over real git ------------------------------


def test_changes_against_gives_each_commit_its_own_files(tmp_path):
    repo = WorkRepo(tmp_path)
    base = commit_file(repo, "moved.txt", "one\ntwo\nthree\n")
    made = commit_file(repo, "見本.md", "sample\n")
    repo.run("mv", "moved.txt", "folder.txt")
    renamed = repo.commit("rename it")

    assert repo.git.changes_against(repo.path, {made: base, renamed: made}) == {
        made: [FileChange("見本.md", is_new=True, added=1, removed=0)],
        renamed: [FileChange("folder.txt", is_new=False, added=0, removed=0)],
    }


def test_changes_against_gives_a_commit_compared_with_itself_no_files(tmp_path):
    repo = WorkRepo(tmp_path)
    made = commit_file(repo, "made.txt", "one\n")

    assert repo.git.changes_against(repo.path, {made: made}) == {made: []}


def test_changes_against_raises_git_error_for_a_parent_git_does_not_hold(tmp_path):
    repo = WorkRepo(tmp_path)
    made = commit_file(repo, "made.txt", "one\n")

    with pytest.raises(GitError):
        repo.git.changes_against(repo.path, {made: "1" * 40})
