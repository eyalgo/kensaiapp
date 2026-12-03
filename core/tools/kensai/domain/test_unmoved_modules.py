"""Layer 1 — the queue of unmoved modules: the module set, the five parts and the queue's format.

Every refusal line is written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import dataclasses

import pytest

from kensai.domain.unmoved_modules import (
    MODULE_ROOTS,
    QUEUE_PATH,
    Part,
    is_module,
    parse_queue,
    part_of,
)

PART_TWO_FILES = tuple(
    f"core/tools/{name}"
    for name in (
        "agent_run.py",
        "build_idea.py",
        "codex_skill_run.py",
        "completion_shim.py",
        "detach_process_watcher.sh",
        "detach_watcher.sh",
        "detached_sequence.py",
        "gate_suite.py",
        "launcher_telemetry_test_support.py",
        "walk_stop.py",
        "watch_agent.py",
    )
)
TOOL_LAUNCHERS = tuple(
    f"core/tools/launch-{name}.sh" for name in ("apply-packet", "audit", "fix-author")
)

WELL_FORMED = """\
# The queue of unmoved modules

Prose that names `core/tools/prose.py` is ignored, and so is this - dash.

  - an indented dash line is prose

1. A numbered line is prose.

```
git ls-files 'core/tools/*.py' | grep -v -E '(^|/)(test_[^/]*|conftest\\.py)$'
```

**Total:** 5

## Part 1 — one

**Count:** 0

## Part 2 — two

**Count:** 1

- `core/tools/gate_suite.py`

## Part 3 — three

**Count:** 2

- `core/tools/chain.py`
- `core/tools/commit_builder.py`

## Part 4 — four

**Count:** 1

- `core/launchers/walk/launcher.sh`

## Part 5 — five

**Count:** 1

- `.claude/hooks/context_cap.py`
"""

WELL_FORMED_ENTRIES = (
    ("core/tools/gate_suite.py", Part(2)),
    ("core/tools/chain.py", Part(3)),
    ("core/tools/commit_builder.py", Part(3)),
    ("core/launchers/walk/launcher.sh", Part(4)),
    (".claude/hooks/context_cap.py", Part(5)),
)

Q = "core/tools/unmoved_modules.md"
NO_TOTAL = (
    f"{Q}: the queue has no total line, **Total:** and a number, above its first part heading."
)


def edited(*replacements: tuple[str, str]) -> str:
    """The well-formed text with each `(old, new)` applied once; `old` must be there."""
    text = WELL_FORMED
    for old, new in replacements:
        assert old in text, old
        text = text.replace(old, new, 1)
    return text


def line_number(text: str, line: str) -> int:
    return text.split("\n").index(line) + 1


def test_the_queue_path_and_the_module_roots():
    assert QUEUE_PATH == Q
    assert MODULE_ROOTS == ("core/tools", "core/launchers", ".claude/hooks")
    assert [part.value for part in Part] == [1, 2, 3, 4, 5]


@pytest.mark.parametrize(
    "path",
    [
        "core/tools/auditrun/rounds.py",
        "core/launchers/walk/launcher.sh",
        "core/launchers/path_test_support.py",
        "core/tools/launcher_telemetry_test_support.py",
        ".claude/hooks/_task_map.py",
        "core/tools/kensaiapp_journey/server.py",
        "core/tools/myconftest.py",
        "core/tools/latest_run.py",
        "core/tools/test_folder/helper.py",
        "core/launchers/kensai/x.py",
        "core/tools/a b\nc.sh",
    ],
)
def test_is_module_accepts_what_the_command_prints(path):
    assert is_module(path)


@pytest.mark.parametrize(
    "path",
    [
        "core/tools/test_new.py",
        "core/tools/conftest.py",
        "core/tools/kensai/adapters/x.py",
        "core/tools/testing/fakes/x.py",
        "core/tools/notes.txt",
        "Core/tools/x.py",
        "core/tools/x.PY",
        "core/tools/auditrun/test_rounds.py",
        "core/launchers/walk/conftest.py",
        "core/githooks/pre-commit",
        "core/githooks/x.sh",
        "skills/x.py",
        "core/tools.py",
        "core/toolsmith/x.py",
        "xclaude/hooks/x.py",
        "vendor/core/tools/x.py",
        "core/tools/x.py.orig",
    ],
)
def test_is_module_refuses_what_the_command_drops(path):
    assert not is_module(path)


@pytest.mark.parametrize(
    ("path", "part"),
    [
        *((path, 2) for path in PART_TWO_FILES),
        *((path, 4) for path in TOOL_LAUNCHERS),
        ("core/tools/auditrun/rounds.py", 3),
        ("core/tools/chain.py", 3),
        ("core/tools/pytest_guardrails.py", 3),
        ("core/tools/auditrun/gate_suite.py", 3),
        ("core/tools/launch-other.sh", 3),
        ("core/launchers/path_test_support.py", 4),
        ("core/launchers/walk/launcher.sh", 4),
        (".claude/hooks/_task_map.py", 5),
    ],
)
def test_part_of_each_path(path, part):
    assert part_of(path) is Part(part)


@pytest.mark.parametrize(
    "path", ["core/tools/test_x.py", "core/tools/kensai/domain/x.py", "README.md", ""]
)
def test_part_of_answers_for_a_path_that_is_no_module(path):
    assert isinstance(part_of(path), Part)


def test_a_well_formed_queue_parses_with_no_finding():
    """reached-when 1 — the queue's structure: its entries, counts and total as written."""
    queue = parse_queue(WELL_FORMED)

    assert queue.findings == ()
    assert queue.entries == WELL_FORMED_ENTRIES
    assert queue.paths == tuple(path for path, _ in WELL_FORMED_ENTRIES)
    assert dict(queue.counts) == {Part(1): 0, Part(2): 1, Part(3): 2, Part(4): 1, Part(5): 1}
    assert queue.total == 5


def test_a_parsed_queue_holds_nothing_mutable():
    queue = parse_queue(WELL_FORMED)

    with pytest.raises(dataclasses.FrozenInstanceError):
        queue.total = 7
    with pytest.raises(TypeError):
        queue.counts[Part(1)] = 9


def test_carriage_returns_and_trailing_spaces_change_nothing():
    queue = parse_queue(WELL_FORMED.replace("\n", "  \r\n"))

    assert queue == parse_queue(WELL_FORMED)


STRUCTURAL_FAULTS = {
    "duplicate-entry": (
        edited(
            ("- `core/tools/chain.py`\n", "- `core/tools/chain.py`\n- `core/tools/chain.py`\n"),
            ("**Count:** 2", "**Count:** 3"),
            ("**Total:** 5", "**Total:** 6"),
        ),
        ["core/tools/chain.py: the queue lists this path more than once."],
    ),
    "wrong-part": (
        edited(("`core/tools/chain.py`", "`core/tools/walk_stop.py`")),
        [
            "core/tools/walk_stop.py: the queue lists this path under part 3, "
            "and its path puts it under part 2."
        ],
    ),
    "part-3-count-one-higher": (
        edited(("**Count:** 2", "**Count:** 3"), ("**Total:** 5", "**Total:** 6")),
        [f"{Q}: part 3 states a count of 3, and the number of its entries is 2."],
    ),
    "total-differs": (
        edited(("**Total:** 5", "**Total:** 9")),
        [f"{Q}: the stated total is 9, and the five stated counts add up to 5."],
    ),
    "missing-total": (
        edited(("**Total:** 5\n", "")),
        [NO_TOTAL],
    ),
    "total-below-the-first-heading": (
        edited(("**Total:** 5\n", ""), ("## Part 1 — one\n", "## Part 1 — one\n**Total:** 5\n")),
        [NO_TOTAL],
    ),
    "missing-part-heading": (
        edited(("## Part 5 — five\n\n**Count:** 1\n\n- `.claude/hooks/context_cap.py`\n", "")),
        [f"{Q}: the queue has no heading for part 5."],
    ),
}


@pytest.mark.parametrize("fault", STRUCTURAL_FAULTS)
def test_each_structural_fault_is_named(fault):
    text, findings = STRUCTURAL_FAULTS[fault]

    assert list(parse_queue(text).findings) == findings


def test_an_entry_above_the_first_part_is_named_and_stays_listed():
    text = edited(("**Total:** 5\n", "**Total:** 5\n- `core/tools/early.py`\n"))

    queue = parse_queue(text)

    assert queue.findings == (
        "core/tools/early.py: the queue lists this path above its first part heading, "
        "so it sits under no part.",
    )
    assert queue.entries == (("core/tools/early.py", None), *WELL_FORMED_ENTRIES)


@pytest.mark.parametrize(
    "malformed",
    [
        "- core/tools/x.py",
        "- `core/tools/x.py` and more",
        "- `a` `b`",
        "- ``",
        "- ",
        "-  `core/tools/x.py`",
    ],
)
def test_a_dash_line_that_is_no_entry_is_named_by_its_line_number(malformed):
    text = edited(("**Total:** 5\n", f"**Total:** 5\n{malformed}\n"))

    assert parse_queue(text).findings == (
        f"{Q}:{line_number(text, malformed)}: this line starts with a dash but is not an entry. "
        "An entry is a dash, a space and the path in backticks.",
    )


def test_a_repeated_or_missing_count_total_or_heading_is_named():
    repeated_total = edited(("**Total:** 5\n", "**Total:** 5\n**Total:** 5\n"))
    total_again_below = edited(("## Part 1 — one\n", "## Part 1 — one\n**Total:** 5\n"))
    repeated_heading = edited(
        ("## Part 3 — three\n", "## Part 3 — three\n## Part 3 — again\n")
    )
    repeated_count = edited(("**Count:** 2\n", "**Count:** 2\n**Count:** 8\n"))
    missing_count = edited(("**Count:** 2\n", ""))

    more_than_one_total = (f"{Q}: the queue has more than one total line.",)
    assert parse_queue(repeated_total).findings == more_than_one_total
    assert parse_queue(total_again_below).findings == more_than_one_total
    assert parse_queue(repeated_heading).findings == (
        f"{Q}: the queue has more than one heading for part 3.",
    )
    assert parse_queue(repeated_count).findings == (
        f"{Q}: part 3 has more than one count line.",
    )
    assert parse_queue(repeated_count).counts[Part(3)] == 2
    # With one count unstated there is no sum of five to hold the total to.
    assert parse_queue(missing_count).findings == (
        f"{Q}: part 3 has no count line, **Count:** and a number, under its heading.",
    )
    assert Part(3) not in parse_queue(missing_count).counts


def test_an_empty_text_names_every_missing_line_and_raises_nothing():
    queue = parse_queue("")

    assert queue.entries == ()
    assert queue.total is None
    assert queue.findings == (
        NO_TOTAL,
        *(f"{Q}: the queue has no heading for part {k}." for k in range(1, 6)),
    )


def test_lines_that_name_a_sixth_part_or_a_count_above_the_parts_are_prose():
    text = edited(
        ("**Total:** 5\n", "**Total:** 5\n**Count:** 40\n"),
        ("`.claude/hooks/context_cap.py`\n", "`.claude/hooks/context_cap.py`\n## Part 6 — six\n"),
    )

    assert parse_queue(text).findings == ()


def test_several_faults_are_all_named_with_the_path_lines_sorted_by_path_first():
    text = edited(
        ("**Total:** 5\n", "**Total:** 8\n- `core/tools/zed.py`\n"),
        ("`core/tools/chain.py`", "`core/tools/walk_stop.py`"),
        ("`core/tools/commit_builder.py`", "`core/tools/walk_stop.py`"),
    )

    assert parse_queue(text).findings == (
        "core/tools/walk_stop.py: the queue lists this path more than once.",
        "core/tools/walk_stop.py: the queue lists this path under part 3, "
        "and its path puts it under part 2.",
        "core/tools/zed.py: the queue lists this path above its first part heading, "
        "so it sits under no part.",
        f"{Q}: the stated total is 8, and the five stated counts add up to 5.",
    )
