"""Layer-1 tests of `kensai.domain.commit_builder.own_paths_commit`."""

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.commit_builder.own_paths_commit import (
    CommitCall,
    CommitRefused,
    GitStepFailed,
    StagingNotPutBack,
    commit_own_paths,
    covers,
    only_refusal,
    staged_set_refusal,
)
from kensai.ports.git import Git, GitError, IndexEntry
from kensai.ports.process_runner import Completed

REPO = Path("/repo")
PRIVATE = Path("/repo/.git/private-1/index")
PRIVATE_TOO = Path("/repo/.git/private-2/index")
OK = Completed(exit_code=0, stdout="", stderr="")
REFUSED = Completed(exit_code=1, stdout="", stderr="refused\n")


def _entry(path, content="old", stage=0):
    return IndexEntry(path, "100644", content, stage)


class _Repository:
    """A checked mock of the port over a real index and a `HEAD` tree held in memory."""

    def __init__(self, *, before=(), after=None, head_tree=()):
        self.real = list(before)
        self.after = list(before if after is None else after)
        self.head_tree = list(head_tree)
        self.git = create_autospec(Git, spec_set=True, instance=True)
        self.git.head.return_value = "c1"
        self.git.repo_prefix.return_value = ""
        self.git.staged_paths.return_value = []
        self.git.matching_paths.return_value = set()
        self.git.index_entries.side_effect = self._index_entries
        self.git.stage_removals.side_effect = self._stage
        self.git.stage_additions.side_effect = self._stage
        self.git.commit_index.return_value = OK
        self.git.private_index.side_effect = [PRIVATE, PRIVATE_TOO]

    def _index_entries(self, repo, *, index_file):
        return list(self.real if index_file is None else self.head_tree)

    def _stage(self, repo, paths):
        self.real = list(self.after)
        return OK

    def writes_to_the_real_index(self):
        return [
            (list(args[1]), list(kwargs["removed"]))
            for _, args, kwargs in self.git.set_index_entries.mock_calls
            if kwargs["index_file"] is None
        ]


def _call(**fields):
    values = {
        "repo": REPO,
        "message": "subject",
        "add": (),
        "rm": (),
        "staged": (),
        "take_index": False,
        "only": False,
        "allow_empty": False,
    }
    return CommitCall(**{**values, **fields})


def _no_marker_refusal():
    return None


def _commit(repository, commit_call, marker_refusal=_no_marker_refusal):
    return commit_own_paths(commit_call, git=repository.git, marker_refusal=marker_refusal)


def _staging_own():
    return _Repository(before=[_entry("own.txt")], after=[_entry("own.txt", "new")])


OWN_PUT_BACK = [([_entry("own.txt")], ["own.txt"])]


def test_covers_equal_path_and_directory_prefix_only():
    # Normalising the slash must not turn a declaration into a wildcard: a
    # sibling whose name merely starts with the declared string stays
    # undeclared, exactly as it does without the slash.
    assert covers("docs/prop/", "docs/prop/x.md") is True
    assert covers("docs/prop/", "docs/proposals/x.md") is False
    assert covers("docs/prop", "docs/proposals/x.md") is False
    assert covers("a/b.md/", "a/b.md") is True


@pytest.mark.parametrize(
    "add",
    [pytest.param(["a.txt"], id="paths-declared"), pytest.param([], id="nothing-declared")],
)
def test_only_refusal_refuses_take_index(add):
    assert only_refusal(True, add, [], []) == (
        "commit_builder: refusing — --only keeps every undeclared staged entry out of the "
        "commit and --take-index takes the whole index in; pass one of them, not both"
    )


def test_only_refusal_refuses_a_call_that_declares_nothing():
    assert only_refusal(False, [], [], []) == (
        "commit_builder: refusing — --only commits the declared paths and nothing else, "
        "and none is declared; pass --add, --rm or --staged with the paths to commit"
    )


@pytest.mark.parametrize(
    "add, rm, staged",
    [
        pytest.param(["a.txt"], [], [], id="add"),
        pytest.param([], ["a.txt"], [], id="rm"),
        pytest.param([], [], ["a.txt"], id="staged"),
    ],
)
def test_only_refusal_passes_a_declared_call(add, rm, staged):
    assert only_refusal(False, add, rm, staged) is None


def test_staged_set_refusal_names_uncovered_paths():
    refusal = staged_set_refusal(["own.txt", "other.txt"], "", add=["own.txt"], rm=[],
                                 staged_declared=[])

    assert refusal == (
        "commit_builder: refusing to commit — staged content is not fully declared.\n"
        "Staged but not covered by --add/--rm/--staged:\n"
        "  other.txt\n"
        "Ways out: if you staged these deliberately outside the builder (e.g. a git mv), "
        "declare them with --staged; if you are an interactive session accepting the whole "
        "index, pass --take-index. If a path above is not yours, stop and look — another "
        "session may have staged it."
    )


def test_staged_set_refusal_names_an_unmatched_staged_declaration():
    refusal = staged_set_refusal([], "", add=[], rm=[], staged_declared=["gone.txt"])

    assert refusal == (
        "commit_builder: refusing to commit — staged content is not fully declared.\n"
        "--staged declaration(s) that match nothing in the staged set:\n"
        "  gone.txt\n"
        "The move a declaration names may not have happened, or the path is wrong."
    )


def test_staged_set_refusal_reads_declarations_through_the_prefix():
    staged = ["sub/a.txt", "sub/b.txt", "sub/c.txt"]

    assert staged_set_refusal(staged, "sub/", add=["a.txt"], rm=["b.txt"],
                              staged_declared=["c.txt"]) is None


def test_before_is_read_first_removals_precede_additions_guard_reads_last():
    repository = _Repository()

    _commit(repository, _call(add=("a.txt",), rm=("b.txt",)))

    names = [name for name, _, _ in repository.git.mock_calls]
    assert names[:2] == ["repo_prefix", "index_entries"]
    assert (
        names.index("index_entries")
        < names.index("stage_removals")
        < names.index("stage_additions")
        < names.index("staged_paths")
        < names.index("commit_index")
    )


def test_every_run_is_returned_in_order_on_success():
    repository = _Repository()
    removal, addition, commit = (Completed(0, text, "") for text in ("rm", "add", "commit"))
    repository.git.stage_removals.side_effect = [removal]
    repository.git.stage_additions.side_effect = [addition]
    repository.git.commit_index.return_value = commit

    assert _commit(repository, _call(add=("a.txt",), rm=("b.txt",))) == [removal, addition, commit]


def test_failed_removal_puts_back_and_raises_git_step_failed():
    repository = _staging_own()

    def refuse(repo, paths):
        repository.real = list(repository.after)
        return REFUSED

    repository.git.stage_removals.side_effect = refuse

    with pytest.raises(GitStepFailed) as failure:
        _commit(repository, _call(rm=("own.txt",), add=("a.txt",)))

    assert failure.value.runs == [REFUSED]
    assert repository.writes_to_the_real_index() == OWN_PUT_BACK
    repository.git.stage_additions.assert_not_called()
    repository.git.commit_index.assert_not_called()


def test_failed_addition_after_a_removal_restores_the_removed_path():
    repository = _Repository(before=[_entry("gone.txt")], after=[])
    repository.git.stage_additions.side_effect = [REFUSED]

    with pytest.raises(GitStepFailed) as failure:
        _commit(repository, _call(rm=("gone.txt",), add=("no-such.txt",)))

    assert failure.value.runs == [OK, REFUSED]
    assert repository.writes_to_the_real_index() == [([_entry("gone.txt")], ["gone.txt"])]


def test_guard_refusal_puts_back_and_raises_commit_refused():
    repository = _staging_own()
    repository.git.staged_paths.return_value = ["other.txt", "own.txt"]

    with pytest.raises(CommitRefused) as refusal:
        _commit(repository, _call(add=("own.txt",)))

    assert "  other.txt" in refusal.value.reason
    assert repository.writes_to_the_real_index() == OWN_PUT_BACK
    repository.git.commit_index.assert_not_called()


def test_marker_refusal_puts_back_and_raises_commit_refused():
    repository = _staging_own()

    with pytest.raises(CommitRefused) as refusal:
        _commit(repository, _call(add=("own.txt",)), marker_refusal=lambda: "marker moved")

    assert refusal.value.reason == "marker moved"
    assert repository.writes_to_the_real_index() == OWN_PUT_BACK
    repository.git.commit_index.assert_not_called()


def test_refused_commit_puts_back_and_raises_git_step_failed():
    repository = _staging_own()
    repository.git.commit_index.return_value = REFUSED

    with pytest.raises(GitStepFailed) as failure:
        _commit(repository, _call(add=("own.txt",)))

    assert failure.value.runs == [OK, REFUSED]
    assert repository.writes_to_the_real_index() == OWN_PUT_BACK


def test_a_port_call_that_raises_after_staging_puts_back_and_reraises():
    repository = _staging_own()
    broken = GitError(128, "broken\n")
    repository.git.staged_paths.side_effect = broken

    with pytest.raises(GitError) as raised:
        _commit(repository, _call(add=("own.txt",)))

    assert raised.value is broken
    assert repository.writes_to_the_real_index() == OWN_PUT_BACK


def test_put_back_writes_only_changed_own_paths():
    repository = _Repository(
        before=[_entry("d/same"), _entry("d/changed"), _entry("other"), _entry("moved")],
        after=[
            _entry("d/same"),
            _entry("d/changed", "new"),
            _entry("d/fresh", "new"),
            _entry("other", "new"),
            _entry("moved", "new"),
        ],
    )

    with pytest.raises(CommitRefused):
        _commit(repository, _call(add=("d",), staged=("moved",)), marker_refusal=lambda: "no")

    assert repository.writes_to_the_real_index() == [
        ([_entry("d/changed")], ["d/changed", "d/fresh"])
    ]


def test_put_back_restores_every_stage_of_a_conflict():
    conflict = [_entry("own.txt", "base", 1), _entry("own.txt", "ours", 2)]
    repository = _Repository(before=conflict, after=[_entry("own.txt", "resolved")])

    with pytest.raises(CommitRefused):
        _commit(repository, _call(add=("own.txt",)), marker_refusal=lambda: "no")

    assert repository.writes_to_the_real_index() == [(conflict, ["own.txt"])]


@pytest.mark.parametrize(
    "matched",
    [
        pytest.param([{"own.txt"}, set()], id="matched-before-staging-only"),
        pytest.param([set(), {"own.txt"}], id="matched-after-staging-only"),
    ],
)
def test_put_back_includes_paths_git_matched_that_covers_does_not(matched):
    repository = _staging_own()
    repository.git.matching_paths.side_effect = matched

    with pytest.raises(CommitRefused):
        _commit(repository, _call(add=(".",)), marker_refusal=lambda: "no")

    assert repository.writes_to_the_real_index() == OWN_PUT_BACK
    assert repository.git.matching_paths.mock_calls == [call(REPO, (".",))] * 2


def test_refused_put_back_raises_staging_not_put_back_from_the_failure():
    repository = _staging_own()
    repository.git.set_index_entries.side_effect = GitError(128, "index.lock exists\n")
    repository.git.commit_index.return_value = REFUSED

    with pytest.raises(StagingNotPutBack) as failure:
        _commit(repository, _call(add=("own.txt",), take_index=True))

    assert failure.value.paths == ("own.txt",)
    assert failure.value.stderr == "index.lock exists\n"
    assert failure.value.index_read is True
    assert isinstance(failure.value.__cause__, GitStepFailed)


def test_an_index_that_cannot_be_read_back_names_the_declared_paths():
    repository = _Repository()
    repository.git.index_entries.side_effect = [[], GitError(128, "unreadable\n")]

    with pytest.raises(StagingNotPutBack) as failure:
        _commit(
            repository,
            _call(add=("a.txt",), rm=("b.txt",), take_index=True),
            marker_refusal=lambda: "no",
        )

    assert failure.value.paths == ("b.txt", "a.txt")
    assert failure.value.index_read is False
    assert isinstance(failure.value.__cause__, CommitRefused)


@pytest.mark.parametrize(
    "repo, prefix, top",
    [
        pytest.param(Path("/top"), "", Path("/top"), id="repo-at-the-top"),
        pytest.param(
            Path("/top/products/demo"), "products/demo/", Path("/top"), id="repo-two-folders-down"
        ),
    ],
)
def test_a_refused_put_back_roots_its_paths_at_the_work_tree_top(repo, prefix, top):
    path = f"{prefix}own.txt"
    repository = _Repository(before=[_entry(path)], after=[_entry(path, "new")])
    repository.git.repo_prefix.return_value = prefix
    repository.git.set_index_entries.side_effect = GitError(128, "index.lock exists\n")

    with pytest.raises(StagingNotPutBack) as failure:
        _commit(
            repository,
            _call(repo=repo, add=("own.txt",), take_index=True),
            marker_refusal=lambda: "no",
        )

    assert failure.value.paths == (path,)
    assert failure.value.root == top
    assert failure.value.index_read is True


@pytest.mark.parametrize(
    "refused_read, effects",
    [
        pytest.param("index_entries", [[], GitError(128, "unreadable\n")], id="index-read"),
        pytest.param("matching_paths", [set(), GitError(128, "unreadable\n")], id="path-match"),
    ],
)
def test_an_index_that_cannot_be_read_back_roots_the_declared_paths_at_the_repo(
    refused_read, effects
):
    repo = Path("/top/sub")
    repository = _Repository()
    repository.git.repo_prefix.return_value = "sub/"
    getattr(repository.git, refused_read).side_effect = effects

    with pytest.raises(StagingNotPutBack) as failure:
        _commit(
            repository,
            _call(repo=repo, add=("docs", "a.txt"), rm=("b.txt",), take_index=True),
            marker_refusal=lambda: "no",
        )

    assert failure.value.paths == ("b.txt", "docs", "a.txt")
    assert failure.value.root == repo
    assert failure.value.index_read is False


def test_private_index_holds_head_plus_covered_real_entries():
    repository = _Repository(
        before=[_entry("sub/d/kept", "new"), _entry("sub/foreign", "new")],
        head_tree=[_entry("sub/d/kept"), _entry("sub/d/deleted"), _entry("sub/foreign")],
    )
    repository.git.repo_prefix.return_value = "sub/"

    _commit(repository, _call(add=("d",)))

    repository.git.fill_index.assert_called_once_with(REPO, "c1", index_file=PRIVATE)
    repository.git.set_index_entries.assert_called_once_with(
        REPO, [_entry("sub/d/kept", "new")], removed=["sub/d/deleted"], index_file=PRIVATE
    )
    repository.git.commit_index.assert_called_once_with(
        REPO, "subject", index_file=PRIVATE, allow_empty=False, only=()
    )


def test_private_index_starts_empty_when_the_branch_has_no_commit():
    repository = _Repository(before=[_entry("a.txt")])
    repository.git.head.side_effect = GitError(128, "unknown revision\n")

    _commit(repository, _call(add=("a.txt",)))

    repository.git.fill_index.assert_called_once_with(REPO, None, index_file=PRIVATE)
    repository.git.commit_index.assert_called_once()


@pytest.mark.parametrize("result", [OK, REFUSED], ids=["success", "failure"])
def test_private_index_is_discarded_on_success_and_on_failure(result):
    repository = _Repository()
    repository.git.commit_index.return_value = result

    if result is OK:
        _commit(repository, _call(add=("a.txt",)))
    else:
        with pytest.raises(GitStepFailed):
            _commit(repository, _call(add=("a.txt",)))

    repository.git.discard_index.assert_called_once_with(PRIVATE)


def test_head_that_moves_while_the_private_index_is_built_rebuilds_it():
    repository = _Repository()
    repository.git.head.side_effect = ["c1", "c2", "c2", "c2"]

    _commit(repository, _call(add=("a.txt",)))

    assert [c.args[1] for c in repository.git.fill_index.mock_calls] == ["c1", "c2"]
    assert repository.git.discard_index.mock_calls == [call(PRIVATE), call(PRIVATE_TOO)]
    repository.git.commit_index.assert_called_once_with(
        REPO, "subject", index_file=PRIVATE_TOO, allow_empty=False, only=()
    )
    names = [name for name, _, _ in repository.git.mock_calls]
    assert names[names.index("commit_index") - 1] == "head"


def test_take_index_commits_the_real_index_without_the_guard():
    repository = _Repository()

    _commit(repository, _call(add=("a.txt",), take_index=True, allow_empty=True))

    repository.git.staged_paths.assert_not_called()
    repository.git.private_index.assert_not_called()
    repository.git.commit_index.assert_called_once_with(
        REPO, "subject", index_file=None, allow_empty=True, only=()
    )


def test_only_commits_git_only_of_every_declared_path():
    repository = _Repository()

    _commit(repository, _call(add=("a",), rm=("r",), staged=("s",), only=True))

    repository.git.staged_paths.assert_not_called()
    repository.git.private_index.assert_not_called()
    repository.git.commit_index.assert_called_once_with(
        REPO, "subject", index_file=None, allow_empty=False, only=("r", "a", "s")
    )


def test_a_call_with_nothing_to_stage_stages_nothing():
    repository = _Repository()

    runs = _commit(repository, _call(allow_empty=True))

    repository.git.stage_removals.assert_not_called()
    repository.git.stage_additions.assert_not_called()
    assert runs == [OK]
    assert repository.writes_to_the_real_index() == []


def test_private_index_carries_a_conflict_so_git_refuses_it():
    conflict = [_entry("own.txt", "ours", 2), _entry("own.txt", "theirs", 3)]
    repository = _Repository(before=conflict, head_tree=[_entry("own.txt")])

    _commit(repository, _call(add=("own.txt",)))

    repository.git.set_index_entries.assert_called_once_with(
        REPO, conflict, removed=["own.txt"], index_file=PRIVATE
    )
