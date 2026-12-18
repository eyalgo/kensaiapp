"""Layer 1 — the moved-tests judgment, over a `StagedChange` built on a checked mock of `Git`.

Every refusal line is written out here in full, so a reworded one fails.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.moved_tests import judge
from kensai.domain.staged_change import StagedChange
from kensai.ports.git import Git, TreeEntry

OLD = "src/big.py"
NEW = "src/small.py"
OLD_TEST = "tests/test_big.py"
NEW_TEST = "tests/test_small.py"

BIG = "def moved():\n    pass\n\n\ndef stayed():\n    pass\n"
BIG_AFTER = "def stayed():\n    pass\n"
SMALL = "def moved():\n    pass\n"
BIG_TEST = "from big import moved, stayed\n\n\ndef test_a():\n    moved()\n    stayed()\n"
BIG_TEST_AFTER = "from big import stayed\n\n\ndef test_a():\n    stayed()\n"
SMALL_TEST = "from small import moved\n\n\ndef test_a():\n    moved()\n"


def _change(
    base: Mapping[str, str], staged: Mapping[str, str], *, last: Mapping[str, str] | None = None,
) -> StagedChange:
    """What a commit holding `staged` changes from a base holding `base`.

    `last` is what the commit before it holds; with none, that is the base.
    """
    held = (*base.values(), *staged.values(), *(last or {}).values())
    blobs = {text.encode().hex(): text.encode() for text in held}

    def entries(files):
        return {path: TreeEntry("100644", text.encode().hex()) for path, text in files.items()}

    git = create_autospec(Git, spec_set=True, instance=True)
    git.blob_bytes.side_effect = lambda _repo, object_id: blobs[object_id]
    return StagedChange(
        Path("/r"), git=git, base=entries(base), index=entries(staged),
        last=None if last is None else entries(last),
    )


def _split(
    *, old_test: str = BIG_TEST, old_test_after: str | None = BIG_TEST_AFTER,
    new_test: str | None = SMALL_TEST, old_after: str = BIG_AFTER,
) -> StagedChange:
    """`moved` leaves `src/big.py` for the new `src/small.py`."""
    staged = {OLD: old_after, NEW: SMALL}
    if old_test_after is not None:
        staged[OLD_TEST] = old_test_after
    if new_test is not None:
        staged[NEW_TEST] = new_test
    return _change({OLD: BIG, OLD_TEST: old_test}, staged)


MOVE = "src/big.py: this commit moves {moved} out of this file into src/small.py. "
TO_NEW = (
    "Those tests move, every assertion unchanged, into the test file named test_small.py or "
    "test_src_small.py."
)
TO_NONE = (
    "Those tests move, every assertion unchanged, into a test file named test_small.py or "
    "test_src_small.py, which this commit neither creates nor changes."
)
# Where `BIG_TEST` names `moved`: inside its one test, then on its import line.
IN_BIG_TEST = "test_a, line 1"


def _stayed(
    still: str = "moved", *, moved: str = "moved", old_test: str = OLD_TEST,
    tests: str = IN_BIG_TEST, then: str = TO_NEW,
) -> str:
    return MOVE.format(moved=moved) + f"{old_test} still names {still} in {tests}. {then}"


def _nowhere() -> str:
    return (
        MOVE.format(moved="moved")
        + f"tests/test_big.py named moved at the base in {IN_BIG_TEST}. {TO_NONE}"
    )


def _stayed_and_nowhere() -> str:
    return _stayed(then=TO_NONE)


def test_a_piece_moved_with_its_tests_passes():
    assert judge(_split()) == []


def test_tests_left_in_the_old_test_file_are_refused_naming_all_five():
    assert judge(_split(old_test_after=BIG_TEST)) == [_stayed()]


def test_a_moved_piece_with_no_mirror_test_of_its_new_file_is_refused():
    assert judge(_split(new_test=None)) == [_nowhere()]


def test_tests_left_behind_with_no_test_file_of_the_new_file_say_both():
    assert judge(_split(old_test_after=BIG_TEST, new_test=None)) == [_stayed_and_nowhere()]


def test_a_new_files_test_file_the_commit_leaves_unchanged_does_not_count():
    change = _change(
        {OLD: BIG, OLD_TEST: BIG_TEST, NEW_TEST: SMALL_TEST},
        {OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST_AFTER, NEW_TEST: SMALL_TEST},
    )

    assert judge(change) == [_nowhere()]


def test_a_test_file_moved_byte_for_byte_to_the_new_files_name_counts_as_created():
    change = _change(
        {OLD: BIG, OLD_TEST: SMALL_TEST}, {OLD: BIG_AFTER, NEW: SMALL, NEW_TEST: SMALL_TEST},
    )

    assert judge(change) == []


def test_a_re_export_left_in_the_old_file_changes_nothing():
    change = _split(old_after=f"from small import moved\n\n{BIG_AFTER}", old_test_after=BIG_TEST)

    assert judge(change) == [_stayed()]


def test_a_piece_its_old_test_file_never_named_is_not_judged():
    change = _split(old_test=BIG_TEST_AFTER, old_test_after=BIG_TEST_AFTER, new_test=None)

    assert judge(change) == []


def test_a_piece_with_no_old_test_file_is_not_judged():
    assert judge(_change({OLD: BIG}, {OLD: BIG_AFTER, NEW: SMALL})) == []


def test_an_old_test_file_deleted_while_its_tests_move_into_the_new_one_passes():
    # CP-2678: refused only while the old test file still names the piece. Not byte for byte.
    change = _change(
        {OLD: BIG, OLD_TEST: BIG_TEST}, {OLD: BIG_AFTER, NEW: SMALL, NEW_TEST: SMALL_TEST},
    )

    assert judge(change) == []


def test_a_name_a_new_file_of_another_language_defines_is_not_a_move():
    # CP-2675: the new file is "a production file of the same language".
    change = _change(
        {OLD: BIG, OLD_TEST: BIG_TEST},
        {OLD: BIG_AFTER, "src/small.js": "function moved() {}\n", OLD_TEST: BIG_TEST},
    )

    assert judge(change) == []


def test_a_file_named_like_a_test_that_the_configuration_calls_production_is_not_judged():
    # CP-2676: the old file's test file "is a test file by CP-2672 as well".
    config = (
        '{"language_roots": {}, "exclusions": [], '
        '"production_patterns": ["*", "!checks/*"], "test_patterns": ["checks/*"], '
        '"tools_manifest": "tools.json"}'
    )
    change = _change(
        {"code-quality.json": config, OLD: BIG, OLD_TEST: BIG_TEST},
        {"code-quality.json": config, OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST},
    )

    assert judge(change) == []


@pytest.mark.parametrize(
    "reach",
    [
        "import big as b\n\nb.moved()\n",
        "import pkg.sub.big as b\n\nb.moved()\n",
        "from pkg import big as b\n\nb.moved()\n",
        "from pkg import (\n    other,\n    big as b,\n)\n\nb.moved()\n",
        "import big\n\nbig.moved()\n",
        'PATCHED = "pkg.big.moved"\n',
        "CALLED = [*moved]\nSPREAD = [...moved]\n",
    ],
    ids=["import-as", "dotted-import-as", "from-import-as", "parenthesised", "module-name",
         "dotted-string", "spread"],
)
def test_a_name_reached_through_the_old_modules_alias_counts(reach):
    [line] = judge(_split(old_test=reach, old_test_after=reach))

    assert line.startswith(MOVE.format(moved="moved") + f"{OLD_TEST} still names moved in line ")
    assert line.endswith(f". {TO_NEW}")


@pytest.mark.parametrize(
    "other",
    [
        "import subprocess\n\nsubprocess.moved()\n",
        "from big import stayed as b\n\nb.moved()\n",
        "import bigger as b\n\nb.moved()\n",
        "thing::moved\n",
        "removed = moved_again = 1\n",
    ],
    ids=["another-module", "alias-of-a-name", "alias-of-another", "path", "longer-word"],
)
def test_an_attribute_of_another_name_does_not_count(other):
    assert judge(_split(old_test=other, old_test_after=other, new_test=None)) == []


@pytest.mark.parametrize(
    ("base", "staged"),
    [
        ({OLD: BIG, OLD_TEST: BIG_TEST}, {NEW: SMALL, OLD_TEST: BIG_TEST}),
        (
            {OLD: BIG, NEW: "X = 1\n", OLD_TEST: BIG_TEST},
            {OLD: BIG_AFTER, NEW: f"X = 1\n{SMALL}", OLD_TEST: BIG_TEST},
        ),
    ],
    ids=["old-file-deleted", "moved-into-an-existing-file"],
)
def test_a_deleted_old_file_or_a_move_into_an_existing_file_is_not_judged(base, staged):
    assert judge(_change(base, staged)) == []


def test_an_excluded_old_file_is_not_judged():
    config = (
        '{"language_roots": {}, "exclusions": ["src/big.py"], '
        '"production_patterns": ["*", "!tests/*"], "test_patterns": ["tests/*"], '
        '"tools_manifest": "tools.json"}'
    )
    change = _change(
        {"code-quality.json": config, OLD: BIG, OLD_TEST: BIG_TEST},
        {"code-quality.json": config, OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST},
    )

    assert judge(change) == []


def test_a_taken_name_prefers_the_test_folder_stem_file():
    old, new = "kensai/adapters/git.py", "kensai/adapters/blobs.py"
    own, others = "tests/test_adapters_git.py", "tests/test_git.py"
    base = {old: BIG, own: BIG_TEST, others: BIG_TEST}

    moved = judge(_change(base, {
        old: BIG_AFTER, new: SMALL, own: BIG_TEST_AFTER, others: BIG_TEST,
        "tests/test_blobs.py": SMALL_TEST,
    }))
    left = judge(_change(base, {
        old: BIG_AFTER, new: SMALL, own: BIG_TEST, others: BIG_TEST,
        "tests/test_blobs.py": SMALL_TEST,
    }))

    assert moved == []
    assert left == [
        "kensai/adapters/git.py: this commit moves moved out of this file into "
        "kensai/adapters/blobs.py. tests/test_adapters_git.py still names moved in test_a, "
        "line 1. Those tests move, every assertion unchanged, into the test file named "
        "test_blobs.py or test_adapters_blobs.py."
    ]


def test_every_old_test_file_that_still_names_a_piece_is_named():
    second = "other/tests/test_big.py"
    change = _change(
        {OLD: BIG, OLD_TEST: BIG_TEST, second: BIG_TEST},
        {OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST, second: BIG_TEST, NEW_TEST: SMALL_TEST},
    )

    assert judge(change) == [
        MOVE.format(moved="moved")
        + f"{second} still names moved in {IN_BIG_TEST}. "
        + f"{OLD_TEST} still names moved in {IN_BIG_TEST}. {TO_NEW}"
    ]


def test_the_moved_names_come_in_source_order_and_only_those_still_named_are_left_behind():
    before = "def zeta():\n    pass\n\n\ndef alpha():\n    pass\n\n\ndef untested():\n    pass\n"
    change = _change(
        {OLD: before, OLD_TEST: "zeta()\nalpha()\n"},
        {OLD: "", NEW: before, OLD_TEST: "alpha()\n", NEW_TEST: "zeta()\n"},
    )

    assert judge(change) == [_stayed("alpha", moved="zeta, alpha", tests="line 1")]


def test_two_moves_give_one_line_each_sorted_by_old_file_then_new_file():
    before = "def one():\n    pass\n\n\ndef two():\n    pass\n"
    change = _change(
        {"z.py": SMALL, "tests/test_z.py": "moved\n", "a.py": before,
         "tests/test_a.py": "one\ntwo\n"},
        {"z.py": "", "y.py": SMALL, "tests/test_z.py": "moved\n", "a.py": "",
         "c.py": "def two():\n    pass\n", "b.py": "def one():\n    pass\n",
         "tests/test_a.py": "one\ntwo\n"},
    )

    assert [line.split(" out of this file into ")[1].split()[0] for line in judge(change)] == [
        "b.py.", "c.py.", "y.py.",
    ]
    assert [line.split(":")[0] for line in judge(change)] == ["a.py", "a.py", "z.py"]


@pytest.mark.parametrize(
    "reach",
    [
        "import { moved } from '../src/big'\n",
        "import * as b from '../src/big.js'\nb.moved()\n",
    ],
    ids=["named-import", "namespace-import"],
)
def test_a_typescript_split_is_judged_by_its_test_ts_file(reach):
    old, new, own = "src/big.ts", "src/small.ts", "tests/big.test.ts"
    base = {old: "export function moved() {}\n", own: reach}
    staged = {old: "export { moved } from './small'\n", new: "export function moved() {}\n"}

    left = judge(_change(base, {**staged, own: reach}))
    done = judge(_change(base, {**staged, "tests/small.test.ts": reach}))

    [line] = left
    assert line.startswith(
        "src/big.ts: this commit moves moved out of this file into src/small.ts. "
        "tests/big.test.ts still names moved in line ")
    assert line.endswith(
        ". Those tests move, every assertion unchanged, into a test file named small.test.ts or "
        "small.test.tsx, which this commit neither creates nor changes.")
    assert done == []


def test_a_rust_split_names_the_new_modules_test_path():
    old, new, own = "src/big.rs", "src/small.rs", "src/big/tests.rs"
    change = _change(
        {old: "fn moved() {}\n", own: "use super::*;\nmoved();\n"},
        {old: "", new: "fn moved() {}\n", own: "use super::*;\nmoved();\n"},
    )

    assert judge(change) == [
        "src/big.rs: this commit moves moved out of this file into src/small.rs. "
        "src/big/tests.rs still names moved in line 2. Those tests move, every assertion "
        "unchanged, into a test file named src/small/tests.rs, which this commit neither "
        "creates nor changes."
    ]


def test_a_shell_split_is_never_judged():
    change = _change(
        {"big.sh": "moved() { :; }\n", "tests/test_big.py": "moved\n"},
        {"big.sh": "", "small.sh": "moved() { :; }\n", "tests/test_big.py": "moved\n"},
    )

    assert judge(change) == []


@pytest.mark.parametrize(
    ("old", "new", "old_test", "before", "after", "piece", "test_text"),
    [
        (
            "src/parse/__init__.py", "src/parse/small.py", "tests/test_parse___init__.py",
            BIG, BIG_AFTER, SMALL, "import parse\n\n\ndef test_a():\n    parse.moved()\n",
        ),
        (
            "src/parse/index.js", "src/parse/small.js", "tests/index.test.js",
            "function moved() {}\nfunction stayed() {}\n", "function stayed() {}\n",
            "function moved() {}\n", "test('a', () => parse.moved());\n",
        ),
        (
            "src/parse/mod.rs", "src/parse/small.rs", "src/parse/tests.rs",
            "fn moved() {}\nfn stayed() {}\n", "fn stayed() {}\n",
            "fn moved() {}\n", "#[test]\nfn a() {\n    parse::moved();\n}\n",
        ),
    ],
    ids=["__init__.py", "index.js", "mod.rs"],
)
def test_a_module_standing_for_its_folder_is_reached_by_the_folders_name(
    old, new, old_test, before, after, piece, test_text
):
    change = _change(
        {old: before, old_test: test_text}, {old: after, new: piece, old_test: test_text})

    [line] = judge(change)
    assert line.startswith(f"{old}: this commit moves moved out of this file into {new}. ")
    assert f"{old_test} still names moved" in line


def test_a_rust_use_as_alias_of_the_old_module_counts():
    test_text = "use crate::old as o;\n\n#[test]\nfn a() {\n    o::moved();\n}\n"
    change = _change(
        {"src/old.rs": "fn moved() {}\nfn stayed() {}\n", "src/old/tests.rs": test_text},
        {"src/old.rs": "fn stayed() {}\n", "src/small.rs": "fn moved() {}\n",
         "src/old/tests.rs": test_text},
    )

    [line] = judge(change)
    assert line.startswith(
        "src/old.rs: this commit moves moved out of this file into src/small.rs. ")
    assert "src/old/tests.rs still names moved" in line


def test_a_commit_that_moves_nothing_passes_beside_an_earlier_move_that_left_its_tests():
    earlier = {OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST}
    change = _change(
        {OLD: BIG, OLD_TEST: BIG_TEST}, {**earlier, "other.py": "X = 1\n"}, last=earlier)

    assert judge(change) == []


def test_a_commit_moving_a_piece_and_leaving_its_tests_is_refused():
    base = {OLD: BIG, OLD_TEST: BIG_TEST}
    change = _change(base, {OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST}, last=base)

    assert judge(change) == [_stayed_and_nowhere()]


def test_a_piece_removed_in_this_commit_into_a_file_an_earlier_commit_made_is_its_move():
    base = {OLD: BIG, OLD_TEST: BIG_TEST}
    change = _change(
        base, {OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST}, last={**base, NEW: SMALL})

    assert judge(change) == [_stayed_and_nowhere()]


def test_on_main_a_merge_is_judged_on_every_piece_the_branch_moved():
    base = {
        OLD: BIG, OLD_TEST: BIG_TEST,
        "src/wide.py": "def other():\n    pass\n", "tests/test_wide.py": "other()\n",
    }
    merged = {
        OLD: BIG_AFTER, NEW: SMALL, OLD_TEST: BIG_TEST,
        "src/wide.py": "", "src/thin.py": "def other():\n    pass\n",
        "tests/test_wide.py": "other()\n",
    }

    lines = judge(_change(base, merged, last=base))

    assert [line.split(" out of this file")[0] for line in lines] == [
        "src/big.py: this commit moves moved", "src/wide.py: this commit moves other",
    ]


@pytest.mark.parametrize(
    ("old", "new", "old_test", "test_text", "tests"),
    [
        (
            OLD, NEW, OLD_TEST,
            "def test_first():\n    moved()\n\n\ndef test_unrelated():\n    pass\n\n\n"
            "class TestBig:\n    @mark(moved)\n    def test_in_a_class(\n        self,\n"
            "    ):\n        text = \"\"\"\nflush left\n\"\"\"\n        moved()\n",
            "test_first, test_in_a_class",
        ),
        (
            "src/big.rs", "src/small.rs", "src/big/tests.rs",
            "#[test]\nfn first() {\n    let brace = '{';\n    moved::<'static>(\"}\");\n}\n\n"
            "#[tokio::test]\n#[ignore]\nasync fn second() {\n    // }\n    moved();\n}\n",
            "first, second",
        ),
        (
            "src/big.js", "src/small.js", "tests/big.test.js",
            "describe('big', () => {\n  test('moves a thing', () => {\n    moved(')');\n  });\n"
            "  it.only(\"moves {again}\", async () => {\n    await moved();\n  });\n}); \n",
            "moves a thing, moves {again}",
        ),
        (
            "Sources/Big.swift", "Sources/Small.swift", "Tests/BigTests.swift",
            "final class BigTests: XCTestCase {\n    func testMoved() {\n        moved()\n"
            "    }\n\n    func testAgain() throws {\n        try moved()\n    }\n}\n",
            "testMoved, testAgain",
        ),
    ],
    ids=["python", "rust", "javascript", "swift"],
)
def test_the_refusal_names_each_test_that_names_the_moved_piece(
    old, new, old_test, test_text, tests
):
    before, after, piece = {
        ".py": (BIG, BIG_AFTER, SMALL),
        ".rs": ("fn moved() {}\n", "", "fn moved() {}\n"),
        ".js": ("function moved() {}\n", "", "function moved() {}\n"),
        ".swift": ("func moved() {}\n", "", "func moved() {}\n"),
    }[Path(old).suffix]
    change = _change(
        {old: before, old_test: test_text}, {old: after, new: piece, old_test: test_text})

    [line] = judge(change)

    assert f"{old_test} still names moved in {tests}. Those tests move" in line


def test_a_mention_outside_any_test_is_named_by_its_line():
    test_text = (
        "from big import moved\n\n\ndef helper():\n    moved()\n\n\n"
        "def test_a():\n    moved()\n"
    )

    assert judge(_split(old_test=test_text, old_test_after=test_text)) == [
        _stayed(tests="test_a, line 1, line 5")
    ]


def test_a_test_file_that_does_not_parse_names_every_mention_by_its_line():
    test_text = "def test_a(:\n    moved()\n"

    assert judge(_split(old_test=test_text, old_test_after=test_text)) == [
        _stayed(tests="line 2")
    ]


def test_the_refusal_names_the_test_file_the_tests_move_into():
    [with_one] = judge(_split(old_test_after=BIG_TEST))
    [without] = judge(_split(old_test_after=BIG_TEST, new_test=None))

    assert with_one.endswith(f". {TO_NEW}")
    assert without.endswith(f". {TO_NONE}")
