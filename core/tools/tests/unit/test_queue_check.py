"""Layer 1 — the judgment over the commit being made and the last commit, and its reader.

On a two-step merge of `main`'s commit, what `main` holds is judged beside the last commit.
`judge` is handed two trees as values, and the reader is handed a checked mock of `Git`.
Every refusal line is written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.queue_check import Tree, check_staged, judge, read_staged_commit
from kensai.domain.unmoved_modules import MODULE_ROOTS, Part, is_module, part_of
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/r")
QUEUE = "core/tools/unmoved_modules.md"

SATELLITES = "core/tools/check_satellites.py"
AGENT_RUN = "core/tools/agent_run.py"
DETACH = "core/tools/detach_watcher.sh"
FOO = "core/tools/foo.py"
TOOL_LAUNCHER = "core/tools/launch-audit.sh"
WALK = "core/launchers/walk/launcher.sh"
HOOK = ".claude/hooks/context_cap.py"

NEW_AGENT_RUN = "core/tools/kensai/entrypoints/agent_run.py"
NEW_DETACH = "core/tools/testing/detach_watcher.sh"

OLD_RUN_LINE = 'AGENT_RUN="$CORE_DIR/tools/agent_run.py"\n'
NEW_RUN_LINE = 'AGENT_RUN="$CORE_DIR/tools/kensai/entrypoints/agent_run.py"\n'
OLD_DETACH_LINE = 'DETACH_LIB="$CORE_DIR/tools/detach_watcher.sh"\n'
NEW_DETACH_LINE = 'DETACH_LIB="$CORE_DIR/tools/testing/detach_watcher.sh"\n'
OLD_COMMENT = "# tools/agent_run.py starts the walk's agent\n"
NEW_COMMENT = "# tools/kensai/entrypoints/agent_run.py starts the walk's agent\n"
LAUNCHER = f"#!/usr/bin/env bash\n{OLD_COMMENT}{OLD_RUN_LINE}{OLD_DETACH_LINE}"
REPOINTED = LAUNCHER.replace(OLD_RUN_LINE, NEW_RUN_LINE)

BASE_FILES = {
    SATELLITES: "print('satellites')\n",
    AGENT_RUN: "run()\n",
    DETACH: "detach\n",
    FOO: "foo()\n",
    TOOL_LAUNCHER: "audit\n",
    WALK: LAUNCHER,
    HOOK: "cap()\n",
}

MISSING_QUEUE = (
    f"{QUEUE}: the last commit holds the queue of unmoved modules, and this commit removes it. "
    "Restore it at this path."
)


def unlisted(path: str) -> str:
    return (
        f"{path}: this module sits outside core/tools/kensai/ and core/tools/testing/, "
        "and the queue does not list it."
    )


def no_module(path: str) -> str:
    return f"{path}: the queue lists this path, and this commit holds no module there."


def rose(last: int, judged: int) -> str:
    return (
        f"{QUEUE}: the number of entries rises from {last} at the last commit to {judged} "
        "in this commit. The queue only shrinks."
    )


def joined(path: str) -> str:
    return (
        f"{path}: the queue lists this path, and the last commit's queue does not. "
        "No module joins the queue."
    )


def renamed_off(path: str) -> str:
    return (
        f"{path}: this commit takes a listed module off the queue without moving it under "
        "core/tools/kensai/ or core/tools/testing/."
    )


def queue_text(listed: Sequence[str]) -> str:
    """A well-formed queue listing `listed`, each under its own part, with true counts."""
    lines = ["# The queue", "", f"**Total:** {len(listed)}"]
    for part in Part:
        entries = sorted(path for path in listed if part_of(path) is part)
        lines += ["", f"## Part {part.value} — name", "", f"**Count:** {len(entries)}", ""]
        lines += [f"- `{path}`" for path in entries]
    return "\n".join(lines) + "\n"


def tree(
    files: Mapping[str, str],
    *,
    listed: Sequence[str] | None = None,
    queue: str | None = None,
    holds_queue: bool = True,
    executable: Sequence[str] = (),
) -> Tree:
    """One side holding `files`; unless told otherwise its queue lists every module among them."""
    contents = dict(files)
    if holds_queue:
        if queue is None:
            queue = queue_text(
                [path for path in files if is_module(path)] if listed is None else listed
            )
        contents[QUEUE] = queue
    entries = {
        path: TreeEntry("100755" if path in executable else "100644", f"id of {content}")
        for path, content in contents.items()
    }
    return Tree(entries, contents)


def moved(files: Mapping[str, str], old: str, new: str) -> dict[str, str]:
    result = dict(files)
    result[new] = result.pop(old)
    return result


def repointed_move(launcher: str, *, files: Mapping[str, str] = BASE_FILES) -> dict[str, str]:
    """`agent_run.py` moved under `kensai/`, and the walk launcher left reading `launcher`."""
    return {**moved(files, AGENT_RUN, NEW_AGENT_RUN), WALK: launcher}


LAST = tree(BASE_FILES)


def test_a_clean_tree_passes():
    """reached-when 2."""
    assert judge(tree(BASE_FILES), LAST) == []


def test_a_tree_holds_nothing_that_can_be_reassigned():
    with pytest.raises(dataclasses.FrozenInstanceError):
        LAST.entries = {}


@pytest.mark.parametrize(
    "added",
    [
        ["core/tools/new_tool.py"],
        ["core/launchers/walk/extra.sh"],
        [".claude/hooks/new_hook.py"],
        [".claude/hooks/new_hook.py", "core/tools/new_tool.py"],
    ],
)
def test_a_new_module_off_the_queue_is_refused_by_path(added):
    """reached-when 3."""
    judged = tree({**BASE_FILES, **dict.fromkeys(added, "new\n")}, queue=queue_text(BASE_FILES))

    assert judge(judged, LAST) == [unlisted(path) for path in added]


@pytest.mark.parametrize(
    "path",
    ["core/tools/test_new.py", "core/tools/kensai/adapters/x.py", "core/tools/notes.txt"],
)
def test_a_file_that_is_no_module_is_not_judged(path):
    assert judge(tree({**BASE_FILES, path: "new\n"}), LAST) == []


@pytest.mark.parametrize(
    ("files", "entry"),
    [
        ({}, "core/tools/gone.py"),
        ({"core/tools/test_x.py": "test\n"}, "core/tools/test_x.py"),
    ],
    ids=["absent", "test-file"],
)
def test_an_entry_the_tree_does_not_hold_is_refused(files, entry):
    side = tree({**BASE_FILES, **files}, listed=[*BASE_FILES, entry])

    assert judge(side, side) == [no_module(entry)]


@pytest.mark.parametrize(
    ("replacement", "finding"),
    [
        (
            (f"- `{FOO}`\n", f"- `{FOO}`\n- `{FOO}`\n"),
            f"{FOO}: the queue lists this path more than once.",
        ),
        (
            ("## Part 3 — name\n\n**Count:** 2", "## Part 3 — name\n\n**Count:** 3"),
            f"{QUEUE}: part 3 states a count of 3, and the number of its entries is 2.",
        ),
    ],
    ids=["listed-twice", "count-one-higher"],
)
def test_a_structural_finding_reaches_the_output(replacement, finding):
    queue = queue_text(BASE_FILES).replace(*replacement)
    side = tree(BASE_FILES, queue=queue)

    assert finding in judge(side, side)


def test_a_raised_total_prints_both_numbers_and_names_the_new_entry():
    """reached-when 5."""
    new = "core/tools/new_tool.py"

    lines = judge(tree({**BASE_FILES, new: "new\n"}), LAST)

    assert lines == [rose(7, 8), joined(new)]


def test_the_total_compared_is_the_number_of_entries():
    queue = queue_text(BASE_FILES).replace(f"- `{FOO}`\n", f"- `{FOO}`\n- `{FOO}`\n")

    assert rose(7, 8) in judge(tree(BASE_FILES, queue=queue), LAST)


@pytest.mark.parametrize(
    "last",
    [tree({**BASE_FILES, FOO: "before\n"}, holds_queue=False), None],
    ids=["last-holds-no-queue", "unborn-branch"],
)
def test_the_first_landing_passes(last):
    assert judge(tree(BASE_FILES), last) == []


def test_a_first_landing_is_still_held_to_the_tree():
    judged = tree(BASE_FILES, listed=[path for path in BASE_FILES if path != FOO])

    assert judge(judged, None) == [unlisted(FOO)]


def test_a_deleted_queue_prints_the_missing_queue_line_alone():
    judged = tree({**BASE_FILES, "core/tools/new_tool.py": "new\n"}, holds_queue=False)

    assert judge(judged, LAST) == [MISSING_QUEUE]


def test_a_renamed_module_with_its_entry_renamed_is_refused():
    renamed = moved(BASE_FILES, FOO, "core/tools/bar.py")

    assert judge(tree(renamed), LAST) == [joined("core/tools/bar.py")]


def test_a_copy_that_leaves_the_listed_module_unchanged_passes():
    copied = {**BASE_FILES, "core/tools/kensai/domain/foo.py": BASE_FILES[FOO]}

    assert judge(tree(copied), LAST) == []


CALLER = 'import agent_run\n\nagent_run.run()\n'
CALLER_FILES = {**BASE_FILES, SATELLITES: CALLER}
CALLER_LAST = tree(CALLER_FILES)


@pytest.mark.parametrize(
    ("path", "after", "executable"),
    [
        (WALK, REPOINTED, []),
        (WALK, REPOINTED + "echo unrelated\n# Version: 9.9.9\n", []),
        (WALK, "rewritten whole\n", [WALK]),
        (SATELLITES, "from kensai.entrypoints import agent_run\n\nagent_run.run()\n", []),
        (SATELLITES, '__version__ = "2.0.0"\nanything at all\n', []),
    ],
    ids=[
        "a-launcher-repointed",
        "a-launcher-edited-beyond-the-path",
        "a-launcher-rewritten-and-its-mode",
        "a-python-import-repointed",
        "a-python-caller-rewritten",
    ],
)
def test_a_caller_of_a_moved_module_may_change(path, after, executable):
    """reached-when 6 — moving a module frees every listed module that names it."""
    files = {**moved(CALLER_FILES, AGENT_RUN, NEW_AGENT_RUN), path: after}

    assert judge(tree(files, executable=executable), CALLER_LAST) == []


def test_a_caller_of_a_deleted_module_may_change():
    files = {path: text for path, text in CALLER_FILES.items() if path != AGENT_RUN}
    files[SATELLITES] = "print('no agent run')\n"

    assert judge(tree(files), CALLER_LAST) == []


def test_a_caller_of_each_of_two_moved_modules_may_change():
    after = REPOINTED.replace(OLD_DETACH_LINE, NEW_DETACH_LINE)
    files = moved(repointed_move(after), DETACH, NEW_DETACH)

    assert judge(tree(files), LAST) == []


@pytest.mark.parametrize(
    "text",
    [
        "import agent_run\n",
        "from agent_run import run\n",
        'RUN = "core/tools/agent_run.py"\n',
        "agent_run.run()\n",
    ],
    ids=["import", "from-import", "path", "attribute"],
)
def test_each_way_of_naming_the_module_makes_a_caller(text):
    before = {**BASE_FILES, FOO: text}
    files = {**moved(before, AGENT_RUN, NEW_AGENT_RUN), FOO: "edited\n"}

    assert judge(tree(files), tree(before)) == []


def test_a_package_is_named_by_its_folder():
    package = "core/tools/auditrun/__init__.py"
    before = {**BASE_FILES, package: "rounds = 1\n", FOO: "import auditrun\n"}
    files = {
        **moved(before, package, "core/tools/kensai/auditrun/__init__.py"),
        FOO: "from kensai import auditrun\n",
    }

    assert judge(tree(files), tree(before)) == []


@pytest.mark.parametrize(
    "files",
    [
        moved(BASE_FILES, FOO, "core/tools/kensai/domain/foo.py"),
        moved(BASE_FILES, FOO, "core/tools/testing/foo.py"),
        {path: content for path, content in BASE_FILES.items() if path != FOO},
    ],
    ids=["moved-under-kensai", "moved-under-testing", "deleted"],
)
def test_a_move_or_a_deletion_with_its_entry_removed_passes(files):
    """reached-when 7."""
    assert judge(tree(files), LAST) == []


def test_no_queue_on_either_side_passes():
    judged = tree({"core/tools/x.py": "new\n"}, holds_queue=False)
    last = tree({"core/tools/x.py": "old\n"}, holds_queue=False)

    assert judge(judged, last) == []
    assert judge(judged, None) == []


def test_several_faults_each_print_a_line_in_rule_order():
    files = {
        **BASE_FILES,
        HOOK: "edited\n",
        FOO: "edited\n",
        "core/tools/zed.py": "new\n",
        "core/launchers/walk/extra.sh": "new\n",
        "core/tools/added.py": "new\n",
    }
    files["core/tools/detach_watcher.txt"] = files.pop(DETACH)
    gone = "core/tools/gone.py"
    still_listed = [path for path in BASE_FILES if path != DETACH]
    queue = queue_text([*still_listed, "core/tools/added.py", gone, gone])

    lines = judge(tree(files, queue=queue), LAST)

    assert lines == [
        f"{gone}: the queue lists this path more than once.",
        unlisted("core/launchers/walk/extra.sh"),
        unlisted("core/tools/zed.py"),
        no_module(gone),
        rose(7, 9),
        joined("core/tools/added.py"),
        joined(gone),
        renamed_off(DETACH),
    ]


NOTE = "# a hooks-off note\n"
NOTED_LAUNCHER = LAUNCHER + NOTE
NOTED_FILES = {**BASE_FILES, WALK: NOTED_LAUNCHER}


def test_a_rename_off_the_queue_is_refused_beside_an_edit_in_place():
    files = replaced(NOTED_FILES, FOO, {"core/tools/foo.txt": BASE_FILES[FOO]})

    assert judge(tree(files), LAST) == [renamed_off(FOO)]


@pytest.mark.parametrize("executable", [False, True], ids=["content", "content-and-mode"])
def test_a_listed_module_edited_in_place_passes(executable):
    files = {**BASE_FILES, HOOK: "edited\n", FOO: "edited\n", WALK: LAUNCHER + NOTE}

    judged = tree(files, executable=[WALK] if executable else [])

    assert judge(judged, LAST) == []


WALK_STOP = "core/tools/walk_stop.py"
WALK_STOP_LINES = [f"STEP_{number} = {number}\n" for number in range(20)]
WALK_STOP_TEXT = "".join(WALK_STOP_LINES)
WALK_STOP_FILES = {**BASE_FILES, WALK_STOP: WALK_STOP_TEXT}

FOUR_LINES = "a\nb\nc\nd\n"
REPEATING = "a\na\na\nb\nc\n"
MOSTLY_BLANK = "a\nb\nc\n" + "\n" * 10
HALF_BLANK = "a\nb\nc\nd\n" + "\n" * 6


def replaced(files: Mapping[str, str], gone: str, added: Mapping[str, str]) -> dict[str, str]:
    """`files` without `gone`, holding the files of `added`."""
    return {**{path: text for path, text in files.items() if path != gone}, **added}


def judged_after_removing(module_text: str, added: Mapping[str, str]) -> list[str]:
    """The judgment of a commit that drops a module reading `module_text` and holds `added`."""
    before = {**BASE_FILES, WALK_STOP: module_text}
    return judge(tree(replaced(before, WALK_STOP, added)), tree(before))


@pytest.mark.parametrize(
    "destination",
    [
        "core/tools/test_walk_stop_renamed.py",
        "core/tools/walk_stop",
        "core/tools/walk_stop.txt",
    ],
    ids=["a-test-name", "no-extension", "another-extension"],
)
def test_a_rename_off_the_queue_with_an_edit_is_refused(destination):
    added = {destination: WALK_STOP_TEXT + "EXTRA = 1\n"}

    assert judged_after_removing(WALK_STOP_TEXT, added) == [renamed_off(WALK_STOP)]


@pytest.mark.parametrize(
    "destination",
    [
        "core/build_walk_stop.py",
        "core/launchers/walk_stop.txt",
        ".claude/hooks/test_walk_stop.py",
        "core/tools/conftest.py",
    ],
    ids=["outside-the-roots", "no-shell-launcher", "a-hook-test", "conftest"],
)
def test_an_unedited_rename_off_the_queue_is_refused(destination):
    judged = tree(moved(WALK_STOP_FILES, WALK_STOP, destination))

    assert judge(judged, tree(WALK_STOP_FILES)) == [renamed_off(WALK_STOP)]


@pytest.mark.parametrize(
    ("module_text", "carrier"),
    [
        (WALK_STOP_TEXT, "".join(WALK_STOP_LINES[:11]) + "other\n"),
        (FOUR_LINES, "a\r\nb\r\nc\r\n"),
        (FOUR_LINES.replace("\n", "\r\n"), "a\nb\nc\n"),
        (FOUR_LINES, "c\nx\nb\ny\na"),
        (REPEATING, "a\na\na\nz\n"),
        (MOSTLY_BLANK, "a\nb\n"),
    ],
    ids=[
        "more-than-half",
        "crlf-added",
        "crlf-dropped",
        "reordered-with-no-final-newline",
        "each-held-copy-counts",
        "the-modules-blank-lines",
    ],
)
def test_a_file_carries_a_module_by_more_than_half_its_lines(module_text, carrier):
    added = {"core/tools/walk_stop.txt": carrier}

    assert judged_after_removing(module_text, added) == [renamed_off(WALK_STOP)]


@pytest.mark.parametrize(
    ("module_text", "other"),
    [
        (WALK_STOP_TEXT, "".join(WALK_STOP_LINES[:10]) + "other\n"),
        (WALK_STOP_TEXT, "".join(WALK_STOP_LINES[:3])),
        (REPEATING, "a\nz\n"),
        (REPEATING, "a\nb\nb\nb\nb\n"),
        (HALF_BLANK, "a\n" + "\n" * 10),
        ("\n\n  \n", "unrelated\n\n"),
    ],
    ids=[
        "exactly-half",
        "fewer",
        "a-repeated-line-held-once",
        "no-more-copies-than-the-module-holds",
        "shared-blank-lines",
        "a-module-of-blank-lines",
    ],
)
def test_a_deletion_beside_a_file_sharing_at_most_half_passes(module_text, other):
    assert judged_after_removing(module_text, {"core/tools/notes.txt": other}) == []


def with_a_gitlink(side: Tree) -> Tree:
    """`side` also holding a gitlink, which names a commit, so no blob text goes with it."""
    gitlink = {"vendor/other": TreeEntry("160000", "id of a commit")}
    return dataclasses.replace(side, entries={**side.entries, **gitlink})


def test_a_deletion_beside_an_added_gitlink_passes():
    judged = with_a_gitlink(tree(replaced(WALK_STOP_FILES, WALK_STOP, {})))

    assert judge(judged, tree(WALK_STOP_FILES)) == []


def test_an_identical_blob_carries_an_empty_module():
    added = {"core/tools/empty.txt": ""}

    assert judged_after_removing("", added) == [renamed_off(WALK_STOP)]


def test_an_edited_move_under_the_layers_passes():
    added = {"core/tools/kensai/domain/walk_stop.py": WALK_STOP_TEXT + "EXTRA = 1\n"}

    assert judged_after_removing(WALK_STOP_TEXT, added) == []


SPLIT_CALLER_FILES = {**WALK_STOP_FILES, SATELLITES: "import walk_stop\n"}
SPLIT_CALLER = "from kensai.entrypoints import walk_stop\n"
DOMAIN_PIECE = "core/tools/kensai/domain/walk_stop.py"
ADAPTER_PIECE = "core/tools/kensai/adapters/walk_stop.py"
ENTRYPOINT_PIECE = "core/tools/kensai/entrypoints/walk_stop.py"
STRAY_PIECE = "core/tools/walk_stop_steps.py"
# Three pieces of the module's twenty lines, none holding more than half of them.
SPLIT_PIECES = {
    DOMAIN_PIECE: "".join(WALK_STOP_LINES[:7]),
    ADAPTER_PIECE: "".join(WALK_STOP_LINES[7:14]),
    ENTRYPOINT_PIECE: "".join(WALK_STOP_LINES[14:]),
}


def split_into(pieces: Mapping[str, str]) -> dict[str, str]:
    """The module gone, `pieces` added in its place, and its caller repointed."""
    return {**replaced(SPLIT_CALLER_FILES, WALK_STOP, pieces), SATELLITES: SPLIT_CALLER}


def test_a_split_of_a_listed_module_into_the_layers_passes():
    judged = tree(split_into(SPLIT_PIECES), listed=list(BASE_FILES))

    assert judge(judged, tree(SPLIT_CALLER_FILES)) == []


def test_a_split_piece_at_a_path_the_queue_command_prints_is_refused():
    pieces = {**SPLIT_PIECES, STRAY_PIECE: SPLIT_PIECES[ADAPTER_PIECE]}
    del pieces[ADAPTER_PIECE]
    judged = tree(split_into(pieces), listed=list(BASE_FILES))

    assert judge(judged, tree(SPLIT_CALLER_FILES)) == [unlisted(STRAY_PIECE)]


def test_a_split_that_leaves_the_module_at_its_listed_path_keeps_its_entry():
    files = {**WALK_STOP_FILES, **SPLIT_PIECES, WALK_STOP: SPLIT_PIECES[DOMAIN_PIECE]}

    assert judge(tree(files), tree(WALK_STOP_FILES)) == []


def test_a_move_beside_a_carrying_copy_off_the_layers_is_refused():
    added = {
        "core/tools/kensai/domain/walk_stop.py": WALK_STOP_TEXT,
        "core/tools/walk_stop.txt": WALK_STOP_TEXT,
    }

    assert judged_after_removing(WALK_STOP_TEXT, added) == [renamed_off(WALK_STOP)]


def test_a_copy_beside_the_unchanged_module_is_no_rename():
    copied = {**WALK_STOP_FILES, "core/tools/walk_stop.txt": WALK_STOP_TEXT}

    assert judge(tree(copied), tree(WALK_STOP_FILES)) == []


def judged_after_removing_beside(
    held: Mapping[str, str], changed: Mapping[str, str]
) -> list[str]:
    """The judgment of a commit that drops walk_stop where the last commit also holds the files
    of `held`, and the commit being made holds the files of `changed`."""
    before = {**WALK_STOP_FILES, **held}
    return judge(tree(replaced(before, WALK_STOP, changed)), tree(before))


@pytest.mark.parametrize(
    "destination",
    [
        "core/tools/test_walk_stop_renamed.py",
        "core/tools/walk_stop_notes",
        "core/tools/deliver_change.md",
    ],
    ids=["a-test-name", "no-extension", "another-extension"],
)
def test_a_rename_over_an_existing_file_with_an_edit_is_refused(destination):
    lines = judged_after_removing_beside(
        {destination: "other text\n"}, {destination: WALK_STOP_TEXT + "EXTRA = 1\n"}
    )

    assert lines == [renamed_off(WALK_STOP)]


@pytest.mark.parametrize(
    ("destination", "appended"),
    [("core/githooks/pre-commit", "EXTRA = 1\n"), ("core/tools/deliver_change.md", "")],
    ids=["outside-the-roots", "the-modules-own-blob"],
)
def test_a_rename_over_any_existing_file_is_refused(destination, appended):
    lines = judged_after_removing_beside(
        {destination: "other text\n"}, {destination: WALK_STOP_TEXT + appended}
    )

    assert lines == [renamed_off(WALK_STOP)]


def test_an_existing_file_rewritten_to_a_modules_text_is_refused():
    notes = "core/tools/notes.txt"

    lines = judged_after_removing_beside({notes: "a note\n"}, {notes: WALK_STOP_TEXT})

    assert lines == [renamed_off(WALK_STOP)]


@pytest.mark.parametrize(
    ("held", "now"),
    [("a note\n", "a note\nand another\n"), (WALK_STOP_TEXT, WALK_STOP_TEXT)],
    ids=["changed-without-carrying", "holding-its-content-unchanged"],
)
def test_a_deletion_beside_an_existing_file_that_took_nothing_passes(held, now):
    notes = "core/tools/deliver_change.md"

    assert judged_after_removing_beside({notes: held}, {notes: now}) == []


def test_a_mode_change_alone_carries_nothing():
    notes = "core/tools/deliver_change.md"
    before = {**WALK_STOP_FILES, notes: WALK_STOP_TEXT}
    judged = tree(replaced(before, WALK_STOP, {}), executable=[notes])

    assert judge(judged, tree(before)) == []


def test_an_existing_path_that_becomes_a_gitlink_is_not_read():
    notes = "core/tools/deliver_change.md"
    before = {**WALK_STOP_FILES, notes: "a note\n"}
    removed = tree(replaced(before, WALK_STOP, {notes: "unread\n"}))
    judged = Tree(
        {**removed.entries, notes: TreeEntry("160000", "id of a commit")},
        {path: text for path, text in removed.texts.items() if path != notes},
    )

    assert judge(judged, tree(before)) == []


@pytest.mark.parametrize(
    "destination",
    ["core/tools/kensai/domain/walk_stop_notes.md", "core/tools/testing/walk_stop_notes.md"],
    ids=["under-kensai", "under-testing"],
)
def test_a_rename_over_an_existing_file_under_the_layers_passes(destination):
    lines = judged_after_removing_beside(
        {destination: "other text\n"}, {destination: WALK_STOP_TEXT + "EXTRA = 1\n"}
    )

    assert lines == []


def test_a_listed_path_the_last_commit_never_held_is_no_rename():
    never_held = "core/tools/never_held.py"
    last = tree(BASE_FILES, listed=[*BASE_FILES, never_held])
    judged = tree({**BASE_FILES, "core/tools/notes.txt": "a note\n"})

    assert judge(judged, last) == []
    assert check_staged(REPO, git=git_holding(judged, last)) == []


def test_rename_lines_are_one_per_module_sorted_by_path():
    alpha = "core/tools/alpha.py"
    alpha_text = "".join(f"ALPHA_{number} = {number}\n" for number in range(5))
    before = {**WALK_STOP_FILES, alpha: alpha_text}
    added = {
        "core/0.txt": WALK_STOP_TEXT,
        "core/a.txt": alpha_text,
        "core/b.txt": alpha_text,
    }
    after = replaced(replaced(before, alpha, {}), WALK_STOP, added)

    assert judge(tree(after), tree(before)) == [renamed_off(alpha), renamed_off(WALK_STOP)]


def listed_under(side: Tree, under: Sequence[str]) -> dict[str, TreeEntry]:
    """What the port lists of `side` for the folders `under`, `.` naming the top level."""
    folders = tuple(f"{folder}/" for folder in under)
    return {
        path: entry
        for path, entry in side.entries.items()
        if "." in under or path.startswith(folders)
    }


HEAD_COMMIT = "abc"


def git_holding(judged: Tree, last: Tree) -> Git:
    """A checked mock of `Git` whose index is `judged` and whose `HEAD` tree is `last`.

    A tree of any other commit raises `GitError`.
    """
    trees = {HEAD_COMMIT: last}

    def tree_entries(repo: Path, revision: str, under: Sequence[str]) -> dict[str, TreeEntry]:
        if (side := trees.get(revision)) is None:
            raise GitError(128, "fatal: bad object\n")
        return listed_under(side, under)

    blobs = {
        side.entries[path].object_id: text
        for side in (judged, last)
        for path, text in side.texts.items()
    }
    git = create_autospec(Git, spec_set=True, instance=True)
    git.staged_entries.side_effect = lambda repo, under: listed_under(judged, under)
    git.head.return_value = HEAD_COMMIT
    git.tree_entries.side_effect = tree_entries
    git.blob_text.side_effect = lambda repo, object_id: blobs[object_id]
    return git


def test_the_reader_asks_the_index_then_head():
    git = git_holding(tree(BASE_FILES), LAST)

    read_staged_commit(REPO, git=git)

    assert git.mock_calls[:3] == [
        call.staged_entries(REPO, under=MODULE_ROOTS),
        call.head(REPO),
        call.tree_entries(REPO, "abc", under=MODULE_ROOTS),
    ]


def test_an_unborn_head_gives_no_last_tree():
    git = git_holding(tree(BASE_FILES), LAST)
    git.head.side_effect = GitError(128, "fatal: Needed a single revision\n")

    judged, last = read_staged_commit(REPO, git=git)

    assert last is None
    assert judged.entries == tree(BASE_FILES).entries
    assert judged.texts == {QUEUE: queue_text(BASE_FILES)}
    git.tree_entries.assert_not_called()


def test_with_nothing_listed_gone_the_reader_reads_only_the_queue():
    added = "core/launchers/new/launcher.sh"
    judged_files = {**BASE_FILES, WALK: REPOINTED, FOO: "edited\n", added: "new launcher\n"}
    git = git_holding(tree(judged_files), LAST)

    judged, last = read_staged_commit(REPO, git=git)

    assert judged.entries == tree(judged_files).entries
    assert judged.texts == {QUEUE: queue_text(list(judged_files))}
    assert last.entries == LAST.entries
    assert last.texts == {QUEUE: queue_text(list(BASE_FILES))}
    assert {name for name, _, _ in git.mock_calls} == {
        "staged_entries",
        "head",
        "tree_entries",
        "blob_text",
    }
    assert git.blob_text.call_count == 2


def test_with_no_queue_no_blob_is_read():
    judged = tree({**BASE_FILES, WALK: REPOINTED}, holds_queue=False)
    git = git_holding(judged, tree(BASE_FILES, holds_queue=False))

    assert check_staged(REPO, git=git) == []
    git.blob_text.assert_not_called()


WHOLE_REPOSITORY = (".",)

STRAY = "docs/stray.md"
STRAY_TEXT = "stray one\nstray two\nstray three\n"
STRAY_FILES = {**WALK_STOP_FILES, STRAY: STRAY_TEXT}
MOVED_WALK_STOP = "core/tools/testing/walk_stop.py"


def listing_stray(files: Mapping[str, str], *, executable: Sequence[str] = ()) -> Tree:
    """A side holding `files` whose queue lists its modules and `STRAY` where it holds it."""
    listed = [path for path in files if is_module(path) or path == STRAY]
    return tree(files, listed=listed, executable=executable)


@pytest.mark.parametrize(
    ("judged", "last", "folders"),
    [
        (
            tree(replaced(BASE_FILES, FOO, {"core/foo.txt": "foo()\n"})),
            LAST,
            WHOLE_REPOSITORY,
        ),
        (
            tree({**BASE_FILES, FOO: "edited\n", "core/foo.txt": "foo()\n"}),
            LAST,
            MODULE_ROOTS,
        ),
        (
            tree(replaced(BASE_FILES, FOO, {})),
            tree(BASE_FILES, holds_queue=False),
            MODULE_ROOTS,
        ),
        (
            listing_stray({**STRAY_FILES, "docs/note.md": "a note\n"}),
            listing_stray(STRAY_FILES),
            WHOLE_REPOSITORY,
        ),
    ],
    ids=[
        "a-listed-path-gone",
        "nothing-listed-gone",
        "last-holds-no-queue",
        "an-outside-path-listed-and-held",
    ],
)
def test_the_reader_widens_when_a_listed_path_is_gone_or_lies_outside_the_roots(
    judged, last, folders
):
    git = git_holding(judged, last)

    sides = read_staged_commit(REPO, git=git)

    widened = folders == WHOLE_REPOSITORY
    asked = [call.staged_entries(REPO, under=WHOLE_REPOSITORY)]
    asked.append(call.tree_entries(REPO, "abc", under=WHOLE_REPOSITORY))
    assert [made for made in git.mock_calls if made in asked] == (asked if widened else [])
    assert [side.entries for side in sides] == [
        listed_under(judged, folders),
        listed_under(last, folders),
    ]


def test_the_widened_reader_reads_gone_modules_and_candidates():
    candidate = "core/foo.txt"
    new_module = "core/tools/new_module.py"
    before = {**BASE_FILES, "README.md": "read me\n"}
    after = replaced(
        before,
        FOO,
        {
            candidate: "foo()\n",
            "core/tools/kensai/domain/foo.py": "foo()\n",
            new_module: "new\n",
            "README.md": "foo()\n",
        },
    )
    git = git_holding(with_a_gitlink(tree(after)), tree(before))

    judged, last = read_staged_commit(REPO, git=git)

    assert judged.texts == {
        QUEUE: tree(after).texts[QUEUE],
        candidate: "foo()\n",
        "README.md": "foo()\n",
    }
    assert last.texts == {QUEUE: queue_text(list(BASE_FILES)), FOO: "foo()\n"}
    assert judge(judged, last) == [joined(new_module), renamed_off(FOO)]


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("a note\n", []),
        ("stray one\nstray two\nand a note\n", ["docs/stray.md"]),
    ],
    ids=["no-carrier", "a-carrier"],
)
def test_the_widened_reader_reads_every_gone_listed_path_it_judges(note, expected):
    """A last queue that lists a path outside the module roots, made with hooks off: where the
    listing widens, that path deleted with its entry removed is judged like any listed path gone,
    on the text the reader read, and nothing raises (change_design.md § 3, the reader and the
    rename refusal; CP-2142's deletion)."""
    stray = "docs/stray.md"
    modules = [path for path in BASE_FILES if is_module(path)]
    last = tree({**BASE_FILES, stray: "stray one\nstray two\n"}, listed=[*modules, stray])
    after = {**moved(BASE_FILES, AGENT_RUN, NEW_AGENT_RUN), "docs/new_note.md": note}
    judged_tree = tree(after, listed=[path for path in modules if path != AGENT_RUN])
    git = git_holding(judged_tree, last)

    judged, read_last = read_staged_commit(REPO, git=git)

    assert read_last.texts[stray] == "stray one\nstray two\n"
    assert judge(judged, read_last) == [renamed_off(path) for path in expected]


def test_a_stray_listed_path_gets_one_refusal_whatever_else_the_commit_moves():
    last = listing_stray(STRAY_FILES)
    renamed = replaced(STRAY_FILES, STRAY, {"docs/stray_copy.md": STRAY_TEXT})
    beside_a_move = moved(renamed, WALK_STOP, MOVED_WALK_STOP)

    verdicts = [
        check_staged(REPO, git=git_holding(listing_stray(files), last))
        for files in (renamed, beside_a_move)
    ]

    assert verdicts == [[renamed_off(STRAY)], [renamed_off(STRAY)]]


@pytest.mark.parametrize(
    "files",
    [
        replaced(STRAY_FILES, STRAY, {}),
        moved(replaced(STRAY_FILES, STRAY, {}), WALK_STOP, MOVED_WALK_STOP),
    ],
    ids=["alone", "beside-a-move"],
)
def test_a_stray_listed_path_deleted_outright_leaves_the_queue(files):
    git = git_holding(listing_stray(files), listing_stray(STRAY_FILES))

    assert check_staged(REPO, git=git) == []


def test_a_stray_listed_path_the_last_commit_never_held_is_no_rename():
    never_held = "docs/never_held.md"
    modules = [path for path in BASE_FILES if is_module(path)]
    last = tree(BASE_FILES, listed=[*modules, never_held])
    judged = tree({**BASE_FILES, "docs/note.md": "a note\n"})

    assert renamed_off(never_held) not in check_staged(REPO, git=git_holding(judged, last))


def test_a_stray_listed_path_still_held_is_seen_on_both_sides_with_no_text_but_the_queue():
    judged_tree = listing_stray({**STRAY_FILES, "docs/note.md": "a note\n"})
    last_tree = listing_stray(STRAY_FILES)
    git = git_holding(judged_tree, last_tree)

    judged, last = read_staged_commit(REPO, git=git)

    assert call.staged_entries(REPO, under=WHOLE_REPOSITORY) in git.mock_calls
    assert call.tree_entries(REPO, "abc", under=WHOLE_REPOSITORY) in git.mock_calls
    assert [judged.entries, last.entries] == [
        listed_under(judged_tree, WHOLE_REPOSITORY),
        listed_under(last_tree, WHOLE_REPOSITORY),
    ]
    assert judged.texts.keys() == last.texts.keys() == {QUEUE}


def beside_the_move(files: Mapping[str, str]) -> dict[str, str]:
    """`files` with the listed module `walk_stop.py` moved under `testing/` as well."""
    return moved(files, WALK_STOP, MOVED_WALK_STOP)


ALONE_OR_BESIDE_A_MOVE = pytest.mark.parametrize(
    "also", [dict, beside_the_move], ids=["alone", "beside-a-move"]
)


STRAY_CHANGED = {**STRAY_FILES, STRAY: STRAY_TEXT + "stray four\n"}


@ALONE_OR_BESIDE_A_MOVE
def test_a_stray_listed_path_left_as_it_is_gets_no_touch(also):
    judged = listing_stray(also({**STRAY_FILES, "docs/note.md": "a note\n"}))

    git = git_holding(judged, listing_stray(STRAY_FILES))

    assert check_staged(REPO, git=git) == [no_module(STRAY)]


def test_a_stray_listed_path_changed_in_place_reads_no_text_but_the_queue():
    last_tree = listing_stray(STRAY_FILES)
    judged_tree = listing_stray(STRAY_CHANGED)
    git = git_holding(judged_tree, last_tree)

    judged, last = read_staged_commit(REPO, git=git)

    queues = {side.entries[QUEUE].object_id for side in (judged_tree, last_tree)}
    assert {made.args[1] for made in git.blob_text.mock_calls} == queues
    assert judged.texts.keys() == last.texts.keys() == {QUEUE}


def test_a_folder_named_like_a_root_lies_outside_the_roots():
    stray = "core/tools-notes/stray.md"
    modules = [path for path in BASE_FILES if is_module(path)]
    last = tree({**BASE_FILES, stray: STRAY_TEXT}, listed=[*modules, stray])
    judged = tree({**BASE_FILES, STRAY: STRAY_TEXT}, listed=modules)

    assert check_staged(REPO, git=git_holding(judged, last)) == [renamed_off(stray)]


def test_with_no_queue_nothing_outside_the_roots_is_listed():
    last = tree({**BASE_FILES, STRAY: STRAY_TEXT}, holds_queue=False)
    judged = tree({**BASE_FILES, "core/tools/x.py": "new\n"}, holds_queue=False)
    git = git_holding(judged, last)

    assert check_staged(REPO, git=git) == []
    git.blob_text.assert_not_called()
    listings = [
        kwargs["under"]
        for name, _, kwargs in git.mock_calls
        if name in ("staged_entries", "tree_entries")
    ]
    assert listings == [MODULE_ROOTS, MODULE_ROOTS]


@pytest.mark.parametrize("operation", ["staged_entries", "tree_entries", "blob_text"])
def test_a_git_error_after_head_reaches_the_caller(operation):
    """A listed module is gone, so each operation is called again on the widened read."""
    git = git_holding(tree(repointed_move(REPOINTED)), LAST)
    failure = GitError(128, "fatal: bad object\n")
    getattr(git, operation).side_effect = failure

    with pytest.raises(GitError) as raised:
        check_staged(REPO, git=git)

    assert raised.value is failure


def test_check_staged_returns_the_judgment_of_what_it_read():
    git = git_holding(tree({**repointed_move(REPOINTED), FOO: "edited\n"}), LAST)

    assert check_staged(REPO, git=git) == []


# The one listed module with a permitted destination outside the layer folders. Its listed path is
# composed from its root and its name, so no line here spells it whole.
DOCTOR = f"{MODULE_ROOTS[0]}/doctor.sh"
DOCTOR_DESTINATION = "onboarding/doctor.sh"
DOCTOR_TEXT = (
    "#!/usr/bin/env bash\n"
    "#   /bin/bash <old place> --help   the minimum versions\n"
    "DOCTOR_USAGE='doctor: usage: <old place> [--help]'\n"
    'DOCTOR_INVENTORY=("uv 0.4.16" "git 2.31.0")\n'
    "doctor_report() { :; }\n"
    'echo "$DOCTOR_USAGE"\n'
)
EDITED_DOCTOR_TEXT = DOCTOR_TEXT.replace("<old place>", DOCTOR_DESTINATION)
DOCTOR_FILES = {**BASE_FILES, DOCTOR: DOCTOR_TEXT}
DOCTOR_LAST = tree(DOCTOR_FILES)

EITHER_DOCTOR_TEXT = pytest.mark.parametrize(
    "text", [DOCTOR_TEXT, EDITED_DOCTOR_TEXT], ids=["unedited", "usage-lines-edited"]
)


def doctor_taken_elsewhere() -> str:
    return (
        f"{DOCTOR}: this commit takes a listed module off the queue. A file outside "
        "core/tools/kensai/ and core/tools/testing/ that is not onboarding/doctor.sh carries the "
        "module. The module may leave the queue by moving under one of those two folders, or by "
        "moving to onboarding/doctor.sh with no other file carrying it."
    )


@EITHER_DOCTOR_TEXT
def test_the_doctor_may_leave_for_its_permitted_destination(text):
    judged = tree({**BASE_FILES, DOCTOR_DESTINATION: text})

    assert judge(judged, DOCTOR_LAST) == []


def test_the_doctor_may_leave_over_a_file_already_at_its_destination():
    before = {**DOCTOR_FILES, DOCTOR_DESTINATION: "other text\n"}
    judged = tree({**BASE_FILES, DOCTOR_DESTINATION: DOCTOR_TEXT})

    assert judge(judged, tree(before)) == []


@EITHER_DOCTOR_TEXT
def test_the_reader_reads_the_doctor_at_its_permitted_destination(text):
    judged = tree({**BASE_FILES, DOCTOR_DESTINATION: text})
    git = git_holding(judged, DOCTOR_LAST)

    assert check_staged(REPO, git=git) == []

    destination = judged.entries[DOCTOR_DESTINATION].object_id
    assert call.staged_entries(REPO, under=WHOLE_REPOSITORY) in git.mock_calls
    assert call.blob_text(REPO, destination) in git.mock_calls


@pytest.mark.parametrize(
    "destination",
    ["Onboarding/doctor.sh", "onboarding/bin/doctor.sh", "core/doctor.sh"],
    ids=["another-letter-case", "deeper-under-onboarding", "outside-the-roots"],
)
def test_the_doctor_taken_anywhere_else_is_told_its_destination(destination):
    judged = tree(moved(DOCTOR_FILES, DOCTOR, destination))

    assert judge(judged, DOCTOR_LAST) == [doctor_taken_elsewhere()]


@pytest.mark.parametrize(
    "carriers",
    [
        [DOCTOR_DESTINATION, "core/doctor.sh"],
        ["onboarding/bin/doctor.sh", "core/doctor.sh"],
    ],
    ids=["beside-the-destination", "two-other-places"],
)
def test_a_doctor_with_a_carrier_not_permitted_is_refused_once(carriers):
    judged = tree({**BASE_FILES, **dict.fromkeys(carriers, DOCTOR_TEXT)})

    assert judge(judged, DOCTOR_LAST) == [doctor_taken_elsewhere()]


def test_a_copy_under_the_layers_beside_the_destination_is_no_second_carrier():
    copies = [DOCTOR_DESTINATION, "core/tools/testing/doctor.sh"]
    judged = tree({**BASE_FILES, **dict.fromkeys(copies, DOCTOR_TEXT)})

    assert judge(judged, DOCTOR_LAST) == []


@pytest.mark.parametrize(
    "destination",
    [DOCTOR_DESTINATION, "onboarding/detach_watcher.sh"],
    ids=["to-the-doctors-destination", "elsewhere-under-onboarding"],
)
def test_no_other_module_may_leave_for_onboarding(destination):
    judged = tree(moved(DOCTOR_FILES, DETACH, destination))

    assert judge(judged, DOCTOR_LAST) == [renamed_off(DETACH)]


def test_the_permitted_move_with_its_entry_kept_is_refused_for_the_entry_alone():
    judged = tree(
        {**BASE_FILES, DOCTOR_DESTINATION: DOCTOR_TEXT}, queue=queue_text(list(DOCTOR_FILES))
    )

    assert judge(judged, DOCTOR_LAST) == [no_module(DOCTOR)]


@pytest.mark.parametrize(
    "files",
    [BASE_FILES, {**BASE_FILES, "core/tools/kensai/doctor.sh": DOCTOR_TEXT}],
    ids=["deleted", "moved-under-kensai"],
)
def test_the_doctor_may_still_leave_by_the_two_general_ways(files):
    assert judge(tree(files), DOCTOR_LAST) == []


def test_the_doctors_line_sits_in_path_order_among_the_take_off_lines():
    files = moved(DOCTOR_FILES, DOCTOR, "onboarding/bin/doctor.sh")
    files = moved(files, AGENT_RUN, "core/agent_run.txt")
    files = moved(files, FOO, "core/foo.txt")

    assert judge(tree(files), DOCTOR_LAST) == [
        renamed_off(AGENT_RUN),
        doctor_taken_elsewhere(),
        renamed_off(FOO),
    ]


def test_the_doctors_destination_may_not_carry_another_module_off_with_it():
    files = {path: text for path, text in DOCTOR_FILES.items() if path not in (DOCTOR, DETACH)}
    files[DOCTOR_DESTINATION] = DOCTOR_TEXT + BASE_FILES[DETACH]

    assert judge(tree(files), DOCTOR_LAST) == [renamed_off(DETACH)]
