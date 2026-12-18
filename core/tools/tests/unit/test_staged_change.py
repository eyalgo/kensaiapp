"""Layer 1 — the reader of the files a commit touches, handed a checked mock of `Git`."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.code_quality.model import Population
from kensai.domain.size_guard import TouchedFile
from kensai.domain.staged_change import (
    ChangedSource, ConfigurationError, read_branch_change, read_branch_files, read_change,
    read_touched_files,
)
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/r")
MAIN = "refs/heads/main"
MAIN_ID, HEAD_ID, FORK_ID, MERGE_ID = "m" * 40, "h" * 40, "f" * 40, "g" * 40
INCOMING = "i" * 40
BRANCH_REFS = {MAIN: MAIN_ID, "HEAD": HEAD_ID}


def _lines(count: int, word: str = "x") -> bytes:
    return f"{word}\n".encode() * count


def _git(
    *,
    staged: Mapping[str, bytes],
    base: Mapping[str, bytes] | None = None,
    refs: Mapping[str, str] = BRANCH_REFS,
    merge_base: str | None = FORK_ID,
    modes: Mapping[str, str] | None = None,
    last: Mapping[str, bytes] | None = None,
    commits: Mapping[str, Mapping[str, bytes]] | None = None,
) -> Git:
    """A git whose index holds `staged` and whose base commit holds `base`.

    The last commit holds `last`, or what the base holds when it is not given. `commits` gives
    what any other commit holds, by its id.
    A blob's object id is its content, so two paths with equal bytes share one, as in git.
    """
    git = create_autospec(Git, spec_set=True, instance=True)
    base = base or {}
    trees = {**({HEAD_ID: last} if last is not None else {}), **(commits or {})}
    blobs = {
        content.hex(): content
        for files in (staged, base, *trees.values()) for content in files.values()
    }

    def rev_parse(_repo, revision):
        if revision not in refs:
            raise GitError(128, f"unknown revision {revision}")
        return refs[revision]

    def entries(files, mode_of):
        return {
            path: TreeEntry(mode_of.get(path, "100644"), content.hex())
            for path, content in files.items()
        }

    git.rev_parse.side_effect = rev_parse
    git.merge_base.return_value = merge_base
    git.staged_entries.return_value = entries(staged, modes or {})
    git.tree_entries.side_effect = lambda _repo, revision, **_: entries(
        trees.get(revision, base), {})
    git.blob_bytes.side_effect = lambda _repo, object_id: blobs[object_id]
    return git


def _read(git: Git, merge_heads: tuple[str, ...] = ()) -> list[TouchedFile]:
    return read_touched_files(REPO, git=git, merge_heads=merge_heads)


def _production(path: str, language: str = "Python", *, base_lines: int, lines: int):
    return TouchedFile(path, language, Population.PRODUCTION, base_lines, lines)


def _test_file(path: str, language: str = "Python", *, base_lines: int, lines: int):
    return TouchedFile(path, language, Population.TEST, base_lines, lines)


def _base_asked(git) -> str:
    return git.tree_entries.call_args.args[1]


def test_a_branch_commit_is_measured_against_the_merge_base_with_main():
    git = _git(staged={"a.py": _lines(3)}, base={"a.py": _lines(2)})

    assert _read(git) == [_production("a.py", "Python", base_lines=2, lines=3)]
    assert git.merge_base.mock_calls == [call(REPO, MAIN, "HEAD")]
    assert _base_asked(git) == FORK_ID


def test_a_merge_in_progress_adds_its_other_parent_to_the_merge_base():
    git = _git(staged={}, refs={**BRANCH_REFS, "MERGE_HEAD": MERGE_ID})

    _read(git)

    assert git.merge_base.mock_calls == [call(REPO, MAIN, "HEAD", "MERGE_HEAD")]


def test_a_merged_head_git_has_not_recorded_yet_is_added_to_the_merge_base():
    git = _git(staged={})

    _read(git, merge_heads=(INCOMING,))

    assert git.merge_base.mock_calls == [call(REPO, MAIN, "HEAD", INCOMING)]


def test_a_commit_on_main_is_measured_against_the_last_commit():
    git = _git(staged={}, refs={MAIN: HEAD_ID, "HEAD": HEAD_ID}, merge_base=HEAD_ID)

    _read(git)

    assert _base_asked(git) == HEAD_ID


def test_with_no_main_the_last_commit_is_the_base():
    git = _git(staged={}, refs={"HEAD": HEAD_ID})

    _read(git)

    assert _base_asked(git) == HEAD_ID
    assert git.merge_base.mock_calls == []


def test_a_branch_sharing_no_history_with_main_is_measured_against_the_last_commit():
    git = _git(staged={}, merge_base=None)

    _read(git)

    assert _base_asked(git) == HEAD_ID


def test_on_an_unborn_branch_every_file_counts_zero_at_the_base():
    git = _git(staged={"a.py": _lines(3)}, refs={MAIN: MAIN_ID})

    assert _read(git) == [_production("a.py", "Python", base_lines=0, lines=3)]
    assert git.tree_entries.mock_calls == []


def test_a_file_whose_object_id_is_unchanged_is_not_touched():
    git = _git(staged={"a.py": _lines(3)}, base={"a.py": _lines(3)}, modes={"a.py": "100755"})

    assert _read(git) == []


def test_a_deleted_file_counts_zero_in_the_commit():
    git = _git(staged={}, base={"a.py": _lines(3)})

    assert _read(git) == [_production("a.py", "Python", base_lines=3, lines=0)]


def test_a_byte_for_byte_move_is_not_touched():
    git = _git(staged={"new/a.py": _lines(500)}, base={"a.py": _lines(500)})

    assert _read(git) == []


def test_one_deleted_file_is_the_source_of_only_one_move():
    git = _git(staged={"b.py": _lines(5), "c.py": _lines(5)}, base={"a.py": _lines(5)})

    assert _read(git) == [_production("c.py", "Python", base_lines=0, lines=5)]


def test_a_copy_that_leaves_the_old_path_counts_as_created():
    git = _git(staged={"a.py": _lines(5), "b.py": _lines(5)}, base={"a.py": _lines(5)})

    assert _read(git) == [_production("b.py", "Python", base_lines=0, lines=5)]


def test_a_move_with_edits_counts_as_created_at_its_new_path():
    git = _git(staged={"b.py": _lines(6)}, base={"a.py": _lines(5)})

    assert _read(git) == [
        _production("a.py", "Python", base_lines=5, lines=0),
        _production("b.py", "Python", base_lines=0, lines=6),
    ]


def _config(**changes) -> bytes:
    document = {
        "language_roots": {"Python": ["."]},
        "exclusions": ["generated/*"],
        "production_patterns": ["*", "!checks/*"],
        "test_patterns": ["checks/*"],
        "tools_manifest": "tools.json",
        **changes,
    }
    return json.dumps(document).encode()


def test_the_configurations_test_patterns_and_exclusions_decide():
    git = _git(staged={
        "code-quality.json": _config(),
        "generated/a.py": _lines(1),
        "checks/b.py": _lines(2),
        "tests/c.py": _lines(3),
    })

    assert _read(git) == [
        _test_file("checks/b.py", base_lines=0, lines=2),
        _production("tests/c.py", base_lines=0, lines=3),
    ]


def test_an_excluded_file_is_not_returned():
    git = _git(staged={"code-quality.json": _config(), "generated/a.py": _lines(900)})

    assert _read(git) == []


def test_without_a_configuration_the_conventional_test_files_are_tests():
    git = _git(staged={
        "core/tools/tests/unit/test_x.py": _lines(1),
        "src/x.test.ts": _lines(1),
        "src/x.ts": _lines(2),
    })

    assert _read(git) == [
        _test_file("core/tools/tests/unit/test_x.py", base_lines=0, lines=1),
        _test_file("src/x.test.ts", "TypeScript", base_lines=0, lines=1),
        _production("src/x.ts", "TypeScript", base_lines=0, lines=2),
    ]


@pytest.mark.parametrize(
    "content",
    [
        b"{not json",
        b"\xff\xfe",
        b"[]",
        b"{}",
        _config(exclusions="*"),
        _config(test_patterns=[1]),
        _config(size_budget="loud"),
        _config(production_patterns=["*"], test_patterns=["*"]),
    ],
    ids=["not-json", "not-utf8", "not-an-object", "no-keys", "patterns-not-a-list",
         "pattern-not-text", "unknown-setting", "ambiguous-classification"],
)
def test_an_unreadable_configuration_raises_naming_it(content):
    git = _git(staged={"code-quality.json": content, "a.py": _lines(1)})

    with pytest.raises(ConfigurationError) as raised:
        _read(git)

    assert raised.value.path == "code-quality.json"
    assert raised.value.reason
    assert "code-quality.json" in str(raised.value)


def test_an_unreadable_configuration_is_not_read_when_nothing_needs_classifying():
    git = _git(staged={"code-quality.json": b"{not json", "README.md": _lines(1)})

    assert _read(git) == []


def test_a_file_of_no_registered_language_is_not_returned():
    git = _git(staged={"README.md": _lines(900), "core/githooks/pre-commit": _lines(900)})

    assert _read(git) == []


def test_a_submodule_named_like_a_source_is_not_returned():
    git = _git(staged={"vendor.py": b"commit"}, modes={"vendor.py": "160000"})

    assert _read(git) == []


def test_lines_are_counted_as_the_budget_counts_them():
    git = _git(staged={"a.sh": b"one\n\n# three"}, base={"a.sh": b""})

    assert _read(git) == [_production("a.sh", "Shell", base_lines=0, lines=3)]


def test_the_reader_returns_touched_test_files_with_their_population():
    git = _git(
        staged={"tests/test_a.py": _lines(801), "a.py": _lines(3)},
        base={"tests/test_a.py": _lines(800), "a.py": _lines(2)},
    )

    assert _read(git) == [
        _production("a.py", base_lines=2, lines=3),
        _test_file("tests/test_a.py", base_lines=800, lines=801),
    ]


def _change(git: Git):
    return read_change(REPO, git=git, merge_heads=())


def test_the_staged_change_lists_both_sides_paths():
    change = _change(_git(
        staged={"kept.py": _lines(1), "new.py": _lines(2), "README.md": _lines(1)},
        base={"kept.py": _lines(1), "gone.py": _lines(3)},
    ))

    assert change.base_paths == {"kept.py", "gone.py"}
    assert change.paths == {"kept.py", "new.py"}
    assert change.sources == (
        ChangedSource("gone.py", "Python", Population.PRODUCTION),
        ChangedSource("new.py", "Python", Population.PRODUCTION),
    )


def test_a_staged_changes_texts_are_read_only_when_asked():
    git = _git(staged={"a.py": b"after\n"}, base={"a.py": b"before\n", "gone.py": b"x\n"})

    change = _change(git)

    assert git.blob_bytes.mock_calls == []
    assert change.text("a.py") == "after\n"
    assert change.base_text("a.py") == "before\n"
    assert change.text("gone.py") is None
    assert change.base_text("never.py") is None
    assert len(git.blob_bytes.mock_calls) == 2


def test_a_file_the_commit_does_not_touch_is_classified_as_a_touched_one_is():
    change = _change(_git(
        staged={"code-quality.json": _config(), "checks/a.py": _lines(1), "b.py": _lines(2)},
        base={"checks/a.py": _lines(1)},
    ))

    assert change.classify("checks/a.py") == ChangedSource(
        "checks/a.py", "Python", Population.TEST)
    assert change.classify("generated/a.py") is None
    assert change.classify("README.md") is None


def test_a_file_an_earlier_branch_commit_grew_is_not_the_commits_own():
    grown = {"big.py": _lines(500), "a.py": _lines(1)}
    git = _git(
        staged={**grown, "a.py": _lines(2)}, base={"big.py": _lines(450), "a.py": _lines(1)},
        last=grown,
    )

    assert _read(git) == [_production("a.py", base_lines=1, lines=2)]


def test_a_file_the_commit_changes_is_measured_against_the_branchs_base():
    git = _git(
        staged={"a.py": _lines(7)}, base={"a.py": _lines(2)}, last={"a.py": _lines(5)},
    )

    assert _read(git) == [_production("a.py", base_lines=2, lines=7)]


def test_a_file_the_commit_returns_to_its_base_content_is_not_returned():
    git = _git(staged={"a.py": _lines(2)}, base={"a.py": _lines(2)}, last={"a.py": _lines(5)})

    assert _read(git) == []


def test_on_main_a_merge_returns_every_file_the_branch_changed():
    on_main = {"a.py": _lines(1), "b.py": _lines(1)}
    git = _git(
        staged={"a.py": _lines(2), "b.py": _lines(3)}, base=on_main,
        refs={MAIN: HEAD_ID, "HEAD": HEAD_ID, "MERGE_HEAD": MERGE_ID}, merge_base=HEAD_ID,
    )

    assert _read(git) == [
        _production("a.py", base_lines=1, lines=2),
        _production("b.py", base_lines=1, lines=3),
    ]


def test_a_merge_of_main_into_a_branch_returns_only_files_both_sides_changed():
    # The base is `main`'s tip: the branch changed `ours.py` and `both.py`, `main` the other two.
    main_tip = {"ours.py": _lines(1), "theirs.py": _lines(4), "both.py": _lines(4)}
    branch_tip = {"ours.py": _lines(2), "theirs.py": _lines(1), "both.py": _lines(2)}
    git = _git(
        staged={"ours.py": _lines(2), "theirs.py": _lines(4), "both.py": _lines(5)},
        base=main_tip, last=branch_tip,
        refs={**BRANCH_REFS, "MERGE_HEAD": MERGE_ID}, merge_base=MAIN_ID,
    )

    assert _read(git) == [_production("both.py", base_lines=4, lines=5)]


def test_the_commit_concluding_a_two_step_merge_is_read_as_any_commit():
    git = _git(
        staged={"kept.py": _lines(9), "resolved.py": _lines(6), "back.py": _lines(1)},
        base={"kept.py": _lines(1), "resolved.py": _lines(1), "back.py": _lines(1)},
        last={"kept.py": _lines(9), "resolved.py": _lines(3), "back.py": _lines(2)},
        refs={**BRANCH_REFS, "MERGE_HEAD": MERGE_ID},
    )

    assert _read(git) == [_production("resolved.py", base_lines=1, lines=6)]


def test_on_an_unborn_branch_every_staged_file_is_the_commits_own():
    git = _git(staged={"a.py": _lines(3), "b.py": _lines(4)}, refs={})

    assert _read(git) == [
        _production("a.py", base_lines=0, lines=3),
        _production("b.py", base_lines=0, lines=4),
    ]


def test_a_byte_for_byte_move_is_still_not_returned():
    before = {"a.py": _lines(500)}
    git = _git(staged={"new/a.py": _lines(500)}, base=before, last=before)

    assert _read(git) == []


def test_the_staged_change_exposes_the_last_commits_paths_and_texts():
    change = _change(_git(
        staged={"a.py": b"now\n"}, base={"a.py": b"base\n"},
        last={"a.py": b"last\n", "added.py": b"added\n", "README.md": b"x\n"},
    ))

    assert change.last_paths == {"a.py", "added.py"}
    assert change.last_text("a.py") == "last\n"
    assert change.last_text("never.py") is None
    assert change.base_text("a.py") == "base\n"


TIP_ID = "t" * 40
BRANCH = "my-change"
BRANCH_TIP_REFS = {MAIN: MAIN_ID, f"refs/heads/{BRANCH}": TIP_ID}


def _branch_git(*, tip: Mapping[str, bytes], base: Mapping[str, bytes], **changes) -> Git:
    """A git whose branch tip holds `tip` and whose merge base with `main` holds `base`."""
    return _git(staged={}, base=base, commits={TIP_ID: tip},
                **{"refs": BRANCH_TIP_REFS, **changes})


def test_the_branch_reading_returns_every_file_the_branch_changed_from_its_merge_base():
    git = _branch_git(
        tip={"grown.py": _lines(5), "same.py": _lines(2), "tests/test_a.py": _lines(3)},
        base={"grown.py": _lines(4), "same.py": _lines(2)},
    )

    assert read_branch_files(REPO, git=git, branch=BRANCH) == [
        _production("grown.py", base_lines=4, lines=5),
        _test_file("tests/test_a.py", base_lines=0, lines=3),
    ]
    assert git.merge_base.mock_calls == [call(REPO, MAIN, TIP_ID)]
    assert git.staged_entries.mock_calls == []


def test_the_branch_reading_takes_the_merge_base_as_the_last_commit():
    change = read_branch_change(
        REPO, git=_branch_git(tip={"a.py": b"tip\n"}, base={"a.py": b"base\n"}), branch=BRANCH)

    assert change.last_text("a.py") == change.base_text("a.py") == "base\n"
    assert change.text("a.py") == "tip\n"


def test_the_branch_reading_pairs_byte_for_byte_moves():
    git = _branch_git(tip={"new/a.py": _lines(500)}, base={"a.py": _lines(500)})

    assert read_branch_files(REPO, git=git, branch=BRANCH) == []


def test_the_branch_reading_of_a_repository_with_no_main_raises():
    git = _branch_git(tip={}, base={}, refs={f"refs/heads/{BRANCH}": TIP_ID})

    with pytest.raises(GitError):
        read_branch_files(REPO, git=git, branch=BRANCH)


def test_the_branch_reading_of_a_missing_branch_raises():
    git = _branch_git(tip={}, base={}, refs={MAIN: MAIN_ID})

    with pytest.raises(GitError):
        read_branch_files(REPO, git=git, branch=BRANCH)


def test_the_branch_reading_of_a_branch_sharing_no_history_with_main_raises():
    git = _branch_git(tip={"a.py": _lines(1)}, base={}, merge_base=None)

    with pytest.raises(GitError, match="shares no history with main"):
        read_branch_files(REPO, git=git, branch=BRANCH)
