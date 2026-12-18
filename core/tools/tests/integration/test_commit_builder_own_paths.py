"""Tests of `commit_builder.py`: a commit lands only its own paths, and a failed call puts its
staging back.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver

from test_commit_builder_support import (
    BUILDER,
    _MARKER_FILES,
    _commit_argv,
    _commit_body,
    _git_out,
    _git_raw,
    _head,
    _init_repo,
    _marker_refusal_repo,
    _new_file,
    _only_argv,
    _real_collaborators,
    _staged_set,
)


# ── commit: only its own paths land, and a failed call puts its staging back ─

def _own_and_other_repo(tmp_path: Path) -> Path:
    """A repository holding a modified `own.txt` and an untracked `other.txt`, neither staged."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    (repo / "own.txt").write_text("v1\n")
    _git_raw(repo, "add", "own.txt")
    _git_raw(repo, "commit", "-q", "-m", "own")
    (repo / "own.txt").write_text("v2\n")
    (repo / "other.txt").write_text("theirs\n")
    return repo


def _hooks(repo: Path, **bodies: str) -> None:
    """Give `repo` the shell hooks named, `pre_commit` and `commit_msg`."""
    folder = repo.parent / "hooks"
    folder.mkdir()
    for name, body in bodies.items():
        hook = folder / name.replace("_", "-")
        hook.write_text(f"#!/bin/sh\n{body}\n")
        hook.chmod(0o755)
    _git_raw(repo, "config", "core.hooksPath", str(folder))


def _recording_hooks(repo: Path) -> tuple[Path, Path]:
    """Hooks that record the paths pre-commit saw staged and the message commit-msg was handed."""
    seen, message = repo.parent / "pre-commit-saw", repo.parent / "commit-msg-saw"
    _hooks(
        repo,
        pre_commit=f'git diff --cached --name-only > "{seen}"',
        commit_msg=f'cat "$1" > "{message}"',
    )
    return seen, message


class _OtherRunStages(GitMarkerObserver):
    """Another run, staging `other.txt` in a process of its own at the marker guard's first read:
    after the staged-set guard has read the index, and before the commit."""

    def __init__(self, repo: Path) -> None:
        super().__init__(git=commit_builder._index_git(), files=_MARKER_FILES)
        self._repo = repo
        self._staged = False

    def current_branch(self, repo: str) -> str | None:
        if not self._staged:
            self._act()
            self._staged = True
        return super().current_branch(repo)

    def _act(self) -> None:
        self._stage("other.txt")

    def _stage(self, path: str) -> None:
        env = {key: value for key, value in os.environ.items() if key != "GIT_INDEX_FILE"}
        subprocess.run(["git", "-C", str(self._repo), "add", path], env=env, check=True)


class _OtherRunRewritesOwn(_OtherRunStages):
    """Another run, at the same point, staging `own.txt` as `v3`, then editing it on to `v4`
    without staging that, so the shared index and the working tree hold different content."""

    def _act(self) -> None:
        (self._repo / "own.txt").write_text("v3\n")
        self._stage("own.txt")
        (self._repo / "own.txt").write_text("v4\n")


def _own_index_paths(repo: Path) -> list[str]:
    """The paths the repository's own index file holds, whatever index git's environment names."""
    env = {**os.environ, "GIT_INDEX_FILE": str(repo / ".git" / "index")}
    return subprocess.run(
        ["git", "-C", str(repo), "ls-files"], env=env, capture_output=True, text=True, check=True
    ).stdout.split()


def _index(repo: Path) -> str:
    return _git_out(repo, "ls-files", "--stage")


def _staged_object(repo: Path, path: str) -> str:
    """The object id the index holds for `path` at stage 0."""
    return _git_out(repo, "ls-files", "--stage", "--", path).split()[1]


def _changed_by_head(repo: Path) -> list[str]:
    return _git_out(repo, "show", "--name-only", "--format=", "HEAD").split()


def _assert_fails_leaving_the_index(repo: Path, argv: list[str]) -> None:
    index, head = _index(repo), _head(repo)

    assert commit_builder.main(argv) != 0

    assert _head(repo) == head
    assert _index(repo) == index


def test_a_path_staged_after_the_guard_read_stays_out_and_stays_staged(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    seen, message = _recording_hooks(repo)

    exit_code = commit_builder._main(
        _commit_argv(repo, "--add", "own.txt"),
        **_real_collaborators(marker_observer=_OtherRunStages(repo)),
    )

    assert exit_code == 0
    assert "other.txt" in _own_index_paths(repo)
    assert _changed_by_head(repo) == ["own.txt"]
    assert _staged_set(repo) == {"other.txt"}
    assert _staged_object(repo, "other.txt") == _git_out(repo, "hash-object", "other.txt").strip()
    assert seen.read_text().split() == ["own.txt"]
    assert "Role: Developer" in message.read_text()
    assert "Role: Developer" in _commit_body(repo)


def test_a_declared_path_takes_what_the_shared_index_holds_at_commit_time(tmp_path):
    repo = _own_and_other_repo(tmp_path)

    exit_code = commit_builder._main(
        _commit_argv(repo, "--add", "own.txt"),
        **_real_collaborators(marker_observer=_OtherRunRewritesOwn(repo)),
    )

    assert exit_code == 0
    assert _git_out(repo, "show", "HEAD:own.txt") == "v3\n"
    assert _staged_set(repo) == set()
    assert (repo / "own.txt").read_text() == "v4\n"


def test_allow_empty_with_no_path_lands_an_empty_commit(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    seen, message = _recording_hooks(repo)
    parent = _head(repo)

    exit_code = commit_builder._main(
        _commit_argv(repo, "--allow-empty"),
        **_real_collaborators(marker_observer=_OtherRunStages(repo)),
    )

    assert exit_code == 0
    assert "other.txt" in _own_index_paths(repo)
    assert _git_out(repo, "rev-parse", "HEAD^{tree}") == _git_out(
        repo, "rev-parse", f"{parent}^{{tree}}"
    )
    assert _staged_set(repo) == {"other.txt"}
    assert seen.read_text() == ""
    assert "Role: Developer" in message.read_text()
    assert "Role: Developer" in _commit_body(repo)


def test_only_leaves_an_earlier_staged_path_staged(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    _git_raw(repo, "add", "other.txt")

    assert commit_builder.main(_only_argv(repo, "--add", "own.txt")) == 0

    assert _changed_by_head(repo) == ["own.txt"]
    assert _staged_set(repo) == {"other.txt"}


def test_a_first_commit_on_a_branch_with_no_commit_lands(tmp_path):
    _git_raw(tmp_path, "init", "-q")
    _git_raw(tmp_path, "config", "user.name", "Test")
    _git_raw(tmp_path, "config", "user.email", "test@example.com")
    _git_raw(tmp_path, "config", "commit.gpgsign", "false")
    _new_file(tmp_path)

    assert commit_builder.main(_commit_argv(tmp_path, "--add", "work.txt")) == 0

    assert _changed_by_head(tmp_path) == ["work.txt"]
    assert _staged_set(tmp_path) == set()


def test_guard_refusal_leaves_the_index_as_found(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(repo, _commit_argv(repo, "--add", "own.txt"))


def test_marker_refusal_leaves_the_index_as_found(tmp_path):
    repo = _marker_refusal_repo(tmp_path)
    (repo / "other.txt").write_text("theirs\n")
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(
        repo, _commit_argv(repo, "--add", "core/tools/x.py", "--take-index")
    )


def test_pre_commit_refusal_leaves_the_index_as_found(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    _hooks(repo, pre_commit="exit 1")
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(repo, _commit_argv(repo, "--add", "own.txt", "--take-index"))


def test_failed_add_after_rm_restores_the_removed_entry(tmp_path):
    # Request case 3: the `--add` fails before the staged-set guard is reached, so another run's
    # path staged before the call gets the call as far as that failure, and stays staged.
    repo = _own_and_other_repo(tmp_path)
    (repo / "own.txt").write_text("v1\n")
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(
        repo, _commit_argv(repo, "--rm", "own.txt", "--add", "no-such.txt")
    )

    assert _staged_set(repo) == {"other.txt"}
    assert not (repo / "own.txt").exists()
    assert " D own.txt" in _git_out(repo, "status", "--porcelain").splitlines()


def test_commit_msg_refusal_under_only_unstages_the_declared_path(tmp_path):
    # `--only` waives the staged-set guard, so another run's path staged before the call reaches
    # the hook's refusal with it, and stays staged.
    repo = _own_and_other_repo(tmp_path)
    _hooks(repo, commit_msg="exit 1")
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(repo, _only_argv(repo, "--add", "own.txt"))

    assert _staged_set(repo) == {"other.txt"}


def test_a_staged_declaration_commits_its_staged_content_not_the_working_tree(tmp_path):
    # The private index takes a declared path's entry from the shared index, so a path declared
    # with `--staged` lands what its caller staged, as `git commit` of the shared index did.
    repo = _own_and_other_repo(tmp_path)
    (repo / "moved.txt").write_text("staged\n")
    _git_raw(repo, "add", "moved.txt")
    (repo / "moved.txt").write_text("edited after staging\n")

    assert commit_builder.main(_commit_argv(repo, "--staged", "moved.txt")) == 0

    assert _changed_by_head(repo) == ["moved.txt"]
    assert _git_out(repo, "show", "HEAD:moved.txt") == "staged\n"
    assert (repo / "moved.txt").read_text() == "edited after staging\n"


def test_a_refused_call_keeps_the_working_tree_content(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    _git_raw(repo, "add", "other.txt")

    _assert_fails_leaving_the_index(repo, _commit_argv(repo, "--add", "own.txt"))

    assert (repo / "own.txt").read_text() == "v2\n"


def test_a_hook_refusal_keeps_what_the_caller_staged(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    _hooks(repo, pre_commit="exit 1")
    (repo / "moved.txt").write_text("moved\n")
    _git_raw(repo, "add", "moved.txt")

    _assert_fails_leaving_the_index(
        repo, _commit_argv(repo, "--staged", "moved.txt", "--add", "own.txt")
    )

    assert _staged_set(repo) == {"moved.txt"}


def test_a_path_staged_before_the_call_is_still_refused_and_named(tmp_path, capsys):
    repo = _own_and_other_repo(tmp_path)
    _git_raw(repo, "add", "other.txt")
    head = _head(repo)

    assert commit_builder.main(_commit_argv(repo, "--add", "own.txt")) != 0

    assert "  other.txt" in capsys.readouterr().err.splitlines()
    assert _head(repo) == head
    assert "other.txt" in _staged_set(repo)


@pytest.mark.parametrize("spelling", [".", "./own.txt", "{repo}/own.txt", "*.txt"])
def test_a_refused_call_restores_staging_however_the_path_was_spelled(tmp_path, spelling):
    repo = _own_and_other_repo(tmp_path)

    _assert_fails_leaving_the_index(
        repo, _commit_argv(repo, "--add", spelling.format(repo=repo))
    )


def test_add_dash_a_stages_nothing(tmp_path):
    repo = _own_and_other_repo(tmp_path)

    _assert_fails_leaving_the_index(repo, _commit_argv(repo, "--add=-A"))

    assert _staged_set(repo) == set()


def test_add_of_a_file_named_with_a_dash_lands_it_alone(tmp_path):
    repo = _own_and_other_repo(tmp_path)
    (repo / "-own.txt").write_text("dashed\n")

    assert commit_builder.main(_commit_argv(repo, "--add=-own.txt")) == 0

    assert _changed_by_head(repo) == ["-own.txt"]
    assert _staged_set(repo) == set()


@pytest.mark.parametrize("folder", [".", "sub"])
def test_a_relative_repo_commits(tmp_path, monkeypatch, folder):
    repo = _own_and_other_repo(tmp_path)
    (repo / folder).mkdir(exist_ok=True)
    (repo / folder / "work.txt").write_text("work\n")
    monkeypatch.chdir(repo / folder)

    assert commit_builder.main(_commit_argv(Path("."), "--add", "work.txt")) == 0

    assert _changed_by_head(repo) == [os.path.normpath(f"{folder}/work.txt")]


def test_a_repo_outside_any_work_tree_fails_with_gits_message(tmp_path, capsys):
    exit_code = commit_builder.main(_commit_argv(tmp_path, "--allow-empty"))

    assert exit_code != 0
    err = capsys.readouterr().err
    assert "not a git repository" in err
    assert "Traceback" not in err


# ── a put-back git refuses: the message, and each of the two ways it offers ─

_NO_COMMIT = "commit_builder: no commit was made"
_LIMIT = "only once whatever stopped this call no longer stops it"
_DECLARED = [
    pytest.param(("gone.txt",), (), id="rm"),
    pytest.param((), ("own.txt",), id="add"),
    pytest.param(("gone.txt",), ("own.txt",), id="rm-and-add"),
]


def _own_and_gone_repo(tmp_path: Path) -> Path:
    """`_own_and_other_repo` with a committed `gone.txt` beside it."""
    repo = _own_and_other_repo(tmp_path)
    (repo / "gone.txt").write_text("v1\n")
    _git_raw(repo, "add", "gone.txt")
    _git_raw(repo, "commit", "-q", "-m", "gone")
    return repo


def _lock_the_index_from_a_hook(repo: Path) -> None:
    """A pre-commit hook that refuses the commit and leaves git unable to put anything back."""
    _hooks(repo, pre_commit=f'echo refused-by-hook >&2; : > "{repo}/.git/index.lock"; exit 1')


def _refused_put_back(repo: Path, argv: list[str], capsys) -> str:
    """Run a call whose put-back git refuses, then free the index; return its stderr."""
    _lock_the_index_from_a_hook(repo)
    assert commit_builder.main(argv) == 1
    (repo / ".git" / "index.lock").unlink()
    return capsys.readouterr().err


def _let_commits_through(repo: Path) -> Path:
    """Replace the refusing hook with one that records it ran; return the record."""
    ran = repo.parent / "hook-ran"
    (repo.parent / "hooks" / "pre-commit").write_text(f'#!/bin/sh\n: > "{ran}"\n')
    return ran


def _offered_commands(err: str, way: str) -> list[str]:
    """The commands the message prints for `way`, `leave-out` or `commit`. One command ends at
    the first printed line end where its shell quoting is closed."""
    opening, count = {
        "leave-out": ("To unstage the listed paths", 1),
        "commit": ("To commit the listed paths", 2),
    }[way]
    lines = iter(err.split("\n"))
    next(line for line in lines if line.startswith(opening))
    return [_next_command(lines) for _ in range(count)]


def _next_command(lines: Iterator[str]) -> str:
    command = next(lines)
    while True:
        try:
            shlex.split(command)
        except ValueError:
            command += "\n" + next(lines)
        else:
            return command


def _follow(err: str, way: str, folder: Path) -> None:
    """Run the commands of `way` through a shell, exactly as printed, from `folder`."""
    for command in _offered_commands(err, way):
        subprocess.run(["sh", "-c", command], cwd=folder, check=True, capture_output=True)


def _call_flags(rm: tuple[str, ...], add: tuple[str, ...]) -> list[str]:
    return [token for flag, paths in (("--rm", rm), ("--add", add)) for p in paths
            for token in (flag, p)]


def _status(repo: Path) -> set[str]:
    return set(_git_out(repo, "status", "--porcelain", "-z").split("\0")) - {""}


def test_a_put_back_git_refuses_names_the_paths_left_staged(tmp_path, capsys):
    repo = _own_and_gone_repo(tmp_path)
    _lock_the_index_from_a_hook(repo)
    head = _head(repo)
    argv = _commit_argv(repo, "--add", "own.txt", "--rm", "gone.txt")

    exit_code = commit_builder.main(argv)

    assert exit_code == 1
    assert _head(repo) == head
    err = capsys.readouterr().err
    message = err[err.index(_NO_COMMIT):]
    unstage = shlex.join([
        "git", "--literal-pathspecs", "-C", str(repo.resolve()), "reset", "-q", "--",
        "gone.txt", "own.txt",
    ])
    call = shlex.join([str(BUILDER.parents[3] / "locked_python.sh"), str(BUILDER), *argv])
    before_gits_text = (
        f"{_NO_COMMIT}, and this call could not put back its own staging. "
        "These paths still hold what this call staged:\n"
        "  gone.txt\n"
        "  own.txt\n"
        "git refused the put-back with: "
    )
    after_gits_text = (
        "\nTo unstage the listed paths, run this command. It changes no file in the working tree, "
        "so a file this call removed stays removed.\n"
        f"{unstage}\n"
        f"To commit the listed paths, run these two commands, which commit them {_LIMIT}. The "
        "first unstages them, and the second runs this call again, which meets the same guards "
        "and hooks as this call did.\n"
        f"{unstage}\n"
        f"{call}\n"
        "The second command stages the listed paths from the working tree, so leave those files "
        "as they are until it finishes.\n"
        "Once git can read and write this repository's index again, follow one of the two ways "
        "above before anything else commits in this repository.\n"
        "Until one is followed, a commit that takes the whole index of this repository takes the "
        "listed paths too.\n"
        "Run each command from the folder this call ran in.\n"
    )
    assert message.startswith(before_gits_text)
    assert message.endswith(after_gits_text)
    assert "index.lock" in message[len(before_gits_text) : -len(after_gits_text)]
    assert err.index("refused-by-hook") < err.index(_NO_COMMIT)
    (repo / ".git" / "index.lock").unlink()
    assert _staged_set(repo) == {"gone.txt", "own.txt"}


@pytest.mark.parametrize("rm, add", _DECLARED)
def test_the_leave_out_way_unstages_the_listed_paths(tmp_path, capsys, rm, add):
    repo = _own_and_gone_repo(tmp_path)
    head = _head(repo)
    err = _refused_put_back(repo, _commit_argv(repo, *_call_flags(rm, add)), capsys)
    assert _staged_set(repo) == {*rm, *add}

    _follow(err, "leave-out", tmp_path)

    assert _staged_set(repo) == set()
    assert _head(repo) == head
    assert (repo / "gone.txt").exists() == (not rm)
    assert (repo / "own.txt").read_text() == "v2\n"


@pytest.mark.parametrize("rm, add", _DECLARED)
def test_the_commit_way_commits_the_listed_paths(tmp_path, capsys, rm, add):
    repo = _own_and_gone_repo(tmp_path)
    err = _refused_put_back(repo, _commit_argv(repo, *_call_flags(rm, add)), capsys)
    hook_ran = _let_commits_through(repo)

    _follow(err, "commit", tmp_path)

    assert sorted(_changed_by_head(repo)) == sorted([*rm, *add])
    tracked = _git_out(repo, "ls-tree", "--name-only", "HEAD").split()
    assert ("gone.txt" in tracked) == (not rm)
    assert _git_out(repo, "show", "HEAD:own.txt") == ("v2\n" if add else "v1\n")
    assert "Role: Developer" in _commit_body(repo)
    assert hook_ran.exists()
    assert _staged_set(repo) == set()


@pytest.mark.parametrize("way", ["leave-out", "commit"])
def test_both_ways_work_on_a_branch_with_no_commit(tmp_path, capsys, way):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git_raw(repo, "init", "-q")
    _git_raw(repo, "config", "user.name", "Test")
    _git_raw(repo, "config", "user.email", "test@example.com")
    _git_raw(repo, "config", "commit.gpgsign", "false")
    _new_file(repo, "new.txt")
    err = _refused_put_back(repo, _commit_argv(repo, "--add", "new.txt"), capsys)
    _let_commits_through(repo)

    _follow(err, way, tmp_path)

    if way == "leave-out":
        assert _status(repo) == {"?? new.txt"}
    else:
        assert _git_out(repo, "rev-list", "--count", "HEAD").strip() == "1"
        assert _changed_by_head(repo) == ["new.txt"]
        assert _status(repo) == set()


@pytest.mark.parametrize("way", ["leave-out", "commit"])
def test_both_ways_pass_shell_characters_and_a_leading_dash_untouched(tmp_path, capsys, way):
    repo = _own_and_other_repo(tmp_path)
    awkward = "a b's $x.txt"
    _new_file(repo, awkward)
    _new_file(repo, "-y.txt")
    head = _head(repo)
    argv = _commit_argv(repo, "--add", awkward, "--add=-y.txt")
    err = _refused_put_back(repo, argv, capsys)
    _let_commits_through(repo)

    _follow(err, way, tmp_path)

    untouched = {" M own.txt", "?? other.txt"}
    if way == "leave-out":
        assert _head(repo) == head
        assert _status(repo) == untouched | {f"?? {awkward}", "?? -y.txt"}
    else:
        changed = _git_out(repo, "show", "--name-only", "-z", "--format=", "HEAD")
        assert set(changed.split("\0")) - {""} == {awkward, "-y.txt"}
        assert _status(repo) == untouched


@pytest.mark.parametrize("way", ["leave-out", "commit"])
def test_both_ways_work_when_repo_is_below_the_work_tree_top(tmp_path, capsys, monkeypatch, way):
    # The listed paths are relative to the work tree's top, while the call's own `--repo .` and
    # `--add` are relative to the folder it ran in.
    repo = _own_and_other_repo(tmp_path)
    below = repo / "sub"
    below.mkdir()
    _new_file(below)
    monkeypatch.chdir(below)
    head = _head(repo)
    err = _refused_put_back(repo, _commit_argv(Path("."), "--add", "work.txt"), capsys)
    assert "  sub/work.txt" in err.splitlines()
    _let_commits_through(repo)

    _follow(err, way, below)

    assert _staged_set(repo) == set()
    if way == "leave-out":
        assert _head(repo) == head
    else:
        assert _changed_by_head(repo) == ["sub/work.txt"]


@pytest.mark.parametrize(
    "flags, listed, said, unsaid",
    [
        pytest.param(
            ("--rm", "gone.txt", "--add", "own.txt"),
            ["  gone.txt", "  own.txt"],
            (
                "because it could not read this repository's index back",
                "They are the paths this call declared with --rm and --add:",
                "To unstage the listed paths",
                "To commit the listed paths",
            ),
            ("These paths still hold what this call staged",),
            id="declared-paths",
        ),
        pytest.param(
            ("--allow-empty",),
            [],
            ("this call could not read this repository's index back.",),
            ("still", "reset -q", "commit_builder.py", "These paths", "listed paths"),
            id="nothing-declared",
        ),
    ],
)
def test_an_unreadable_index_prints_the_message_for_it(tmp_path, capsys, flags, listed, said,
                                                       unsaid):
    repo = _own_and_gone_repo(tmp_path)
    _hooks(repo, pre_commit=f'echo garbage > "{repo}/.git/index"; exit 1')
    head = _head(repo)

    exit_code = commit_builder.main(_commit_argv(repo, *flags))

    assert exit_code == 1
    assert _head(repo) == head
    err = capsys.readouterr().err
    message = err[err.index(_NO_COMMIT):]
    assert "index file smaller than expected" in message
    assert [line for line in message.split("\n") if line.startswith("  ")] == listed
    for text in said:
        assert text in message
    for text in unsaid:
        assert text not in message


def test_the_commit_way_runs_a_command_that_spans_printed_lines(tmp_path, capsys):
    repo = _own_and_other_repo(tmp_path)
    head = _head(repo)
    body = "line one\nline two"
    err = _refused_put_back(repo, _commit_argv(repo, "--add", "own.txt", "--body", body), capsys)
    assert body in err[err.index(_NO_COMMIT):]
    for phrase in ("run this line", "run these two lines", "The second line", "Run each line"):
        assert phrase not in err
    hook_ran = _let_commits_through(repo)

    _follow(err, "commit", tmp_path)

    assert _git_out(repo, "rev-list", "--count", f"{head}..HEAD").strip() == "1"
    assert _changed_by_head(repo) == ["own.txt"]
    assert body in _commit_body(repo)
    assert "Role: Developer" in _commit_body(repo)
    assert hook_ran.exists()


def test_the_commit_way_does_not_commit_while_the_hook_still_refuses(tmp_path, capsys):
    repo = _own_and_gone_repo(tmp_path)
    locked_once = tmp_path / "locked-once"
    lock = f'[ -e "{locked_once}" ] || {{ : > "{locked_once}"; : > "{repo}/.git/index.lock"; }}'
    _hooks(repo, pre_commit=f"{lock}\nexit 1")
    head = _head(repo)
    argv = _commit_argv(repo, "--add", "own.txt", "--rm", "gone.txt")
    assert commit_builder.main(argv) == 1
    (repo / ".git" / "index.lock").unlink()
    err = capsys.readouterr().err
    assert _LIMIT in err

    unstage, rerun = (
        subprocess.run(["sh", "-c", command], cwd=tmp_path, capture_output=True)
        for command in _offered_commands(err, "commit")
    )

    assert unstage.returncode == 0
    assert rerun.returncode != 0
    assert _head(repo) == head


# ── a call ended by a signal while its commit is being made ─────────────────

def _start_builder_and_wait(pid_file: Path, argv: list[str]) -> int:
    """Run the builder as a process of its own, its pid in `pid_file`; return how it ended.

    The shell renames the pid into place, then becomes the builder. SIGINT gets its default action
    first, because a child inherits an ignored one and Python then raises no `KeyboardInterrupt`.
    """
    become_builder = 'echo $$ > "$1.tmp" && mv "$1.tmp" "$1"; shift; exec "$@"'
    process = subprocess.Popen(
        ["sh", "-c", become_builder, "sh", str(pid_file), sys.executable, str(BUILDER), *argv],
        # No pipe: the hook outlives the builder, and would hold one open.
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    # `wait` reaps the builder, which is what lets the hook see its pid gone.
    return process.wait()


@pytest.mark.parametrize(
    "sent, left",
    [
        pytest.param("TERM", {"D  gone.txt", "M  own.txt"}, id="SIGTERM"),
        pytest.param("INT", {" D gone.txt", " M own.txt"}, id="SIGINT"),
    ],
)
def test_a_signal_ends_the_call_and_only_an_interrupt_puts_back(tmp_path, sent, left):
    repo = _own_and_gone_repo(tmp_path)
    pid_file = tmp_path / "builder.pid"
    _hooks(
        repo,
        pre_commit=(
            f'pid=$(cat "{pid_file}"); kill -{sent} "$pid"\n'
            'while kill -0 "$pid" 2>/dev/null; do sleep 0.05; done\n'
            "exit 1"
        ),
    )
    head = _head(repo)
    argv = _commit_argv(repo, "--add", "own.txt", "--rm", "gone.txt")

    ended = _start_builder_and_wait(pid_file, argv)

    assert ended != 0
    assert _head(repo) == head
    assert _status(repo) == left | {"?? other.txt"}
