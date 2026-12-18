"""Layer 2 — the task-slice command on real files in a temporary instance.

Every case lays out a main checkout that is a git repository and holds a `.worktrees/<key>` folder
with the change folder in it. `main` is handed the real file reader and the real bytes reader;
nothing is faked, and the streams are in-memory.
"""

from __future__ import annotations

import subprocess
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from chain import Files

from kensai.domain.review_result import DOCUMENTS, made_from
from kensai.entrypoints.review_result import main as review_result_main
from kensai.entrypoints.review_result import read_file_bytes
from kensai.entrypoints.task_slice import main

KEY = "2026-12-16_a-change"
PROJECT = "demo"
USAGE = (
    "usage: task_slice.py <task <N> | tasks | unit | change-level | coverage> "
    "--instance-root <main checkout> --project <project> --key <key>"
)
LANGUAGE = "Language resolution:\n- python — declared, chain step 1\n"
COVERAGE = "- Design coverage: the instruction covers change_design.md\n"
RESULT = f"Run: a.phases.jsonl\n\n{LANGUAGE}\nStep 1b review:\n{COVERAGE}\n"
NO_COUNT = (
    "==> Saved review coverage <==\nNo saved review result counts, so this slice holds no saved "
    "Language resolution: block and no saved Design coverage: line.\n"
)
SAVED = f"==> Saved review coverage <==\n{LANGUAGE}{COVERAGE}"


def task(number: int, design: str) -> str:
    return (
        f"### Task {number}: a thing\n\n**Dependencies:** none\n**Cites:**\n"
        f"- design § {design}\n- spec CP-1\n- spec CP-2\n\nbuild it\n"
    )


PLAN = "# Plan\n\n## Project layout\n\nx\n\n" + task(1, "1. One") + "\n" + task(2, "2. Two")
DESIGN = "# Design\n\n**Needs a plan:** yes\n\n## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
SPEC = "## Rules\n\n- **CP-1:** one\n- **CP-2:** two\n"
UNIT_DESIGN = (
    "# Design\n\n**Needs a plan:** no — one piece\n**Cites:**\n- design § 2. Two\n- spec CP-1\n\n"
    "## 1. One\n\nfirst\n\n## 2. Two\n\nsecond\n"
)
TASK_2_SLICE = (
    "==> Task 2 — tl_instruction.md <==\n" + task(2, "2. Two")
    + "==> § 2. Two — change_design.md <==\n## 2. Two\n\nsecond\n"
    + "==> CP-1 — change_spec.md <==\n- **CP-1:** one\n"
    + "==> CP-2 — change_spec.md <==\n- **CP-2:** two\n"
)


class Instance:
    """One temporary instance: a main checkout with the change folder in the change's worktree."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "inst"
        self.worktree = self.root / ".worktrees" / KEY
        self.change = self.worktree / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY
        self.change.mkdir(parents=True)
        self.write("tl_instruction.md", PLAN)
        self.write("change_design.md", DESIGN)
        self.write("change_spec.md", SPEC)
        self.git("init", "--quiet")
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "base")

    def git(self, *arguments: str) -> str:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        return subprocess.run(
            ["git", "-C", str(self.worktree), *identity, *arguments],
            check=True, capture_output=True, text=True,
        ).stdout

    def write(self, name: str, text: str) -> None:
        (self.change / name).write_text(text, encoding="utf-8")

    def flags(self) -> list[str]:
        return ["--instance-root", str(self.root), "--project", PROJECT, "--key", KEY]

    def save(self, *, record: bool = True) -> None:
        documents = {name: read_file_bytes(str(self.change / name)) for name in DOCUMENTS}
        self.write("review_result.md", RESULT + (made_from(documents) if record else ""))

    def run(self, argv: list[str]) -> tuple[int, str, str]:
        stdout, stderr = BytesIO(), StringIO()
        code = main(argv, files=Files(), read_bytes=read_file_bytes, stdout=stdout, stderr=stderr)
        return code, stdout.getvalue().decode(), stderr.getvalue()

    def ask(self, *verb: str) -> str:
        code, stdout, stderr = self.run([*verb, *self.flags()])
        assert (code, stderr) == (0, "")
        return stdout

    def tree(self) -> dict[str, bytes]:
        return {
            str(path.relative_to(self.root)): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and ".git" not in path.parts
        }


@pytest.fixture
def instance(tmp_path: Path) -> Instance:
    return Instance(tmp_path)


def test_a_counting_result_hands_the_slice_and_the_coverage(instance) -> None:
    instance.save()

    assert instance.ask("task", "2") == TASK_2_SLICE + SAVED


def test_a_spec_edited_after_the_save_hands_the_no_count_line(instance) -> None:
    instance.save()
    instance.write("change_spec.md", SPEC + "- **CP-3:** three\n")

    assert instance.ask("task", "2") == TASK_2_SLICE + NO_COUNT


def test_no_saved_result_hands_the_no_count_line(instance) -> None:
    assert instance.ask("task", "2") == TASK_2_SLICE + NO_COUNT


@pytest.mark.parametrize("separator", ["\n", "\n---\n\n"])
@pytest.mark.parametrize("asked", ["1", "2"])
def test_the_slice_is_byte_identical_after_a_task_is_added(instance, separator, asked) -> None:
    instance.save()
    before = instance.ask("task", asked)

    instance.write("tl_instruction.md", PLAN + separator + task(3, "1. One"))
    instance.save()

    assert instance.ask("task", asked) == before


@pytest.mark.parametrize(
    "name, added",
    [
        ("change_design.md", DESIGN + "\n## 3. Three\n\nthird\n"),
        ("change_spec.md", SPEC + "- **CP-3:** three\n"),
        ("change_spec.md", SPEC + "\n## More\n\ntext\n"),
    ],
)
def test_the_slice_is_byte_identical_after_an_uncited_part_is_added(instance, name, added) -> None:
    instance.save()
    before = instance.ask("task", "2")

    instance.write(name, added)
    instance.save()

    assert instance.ask("task", "2") == before


def test_the_unit_slice_is_byte_identical_after_uncited_parts_are_added(instance) -> None:
    (instance.change / "tl_instruction.md").unlink()
    instance.write("change_design.md", UNIT_DESIGN)
    instance.save()
    before = instance.ask("unit")

    instance.write("change_design.md", UNIT_DESIGN + "\n## 3. Three\n\nthird\n")
    instance.write("change_spec.md", SPEC + "- **CP-3:** three\n")
    instance.save()

    assert instance.ask("unit") == before
    assert before.startswith("==> Header — change_design.md <==\n# Design\n")


def test_change_level_and_coverage_print_their_part_alone(instance) -> None:
    assert instance.ask("change-level") == "# Plan\n\n## Project layout\n\nx\n\n"
    assert instance.ask("coverage") == COVERAGE


def test_coverage_names_the_uncited_sibling_of_a_cited_sub_heading(instance) -> None:
    instance.write(
        "change_design.md",
        "## 1. One\n\nfirst\n\n## 2. Two\n\n### 2.1 A\n\na\n\n### 2.2 B\n\nb\n",
    )
    instance.write("tl_instruction.md", task(1, "1. One") + "\n" + task(2, "2.1 A"))

    assert instance.ask("coverage") == (
        "- Design coverage: the instruction omits § 2.2 B of change_design.md, which no "
        "citation covers\n"
    )


def test_tasks_lists_every_task_past_a_gap(instance) -> None:
    instance.write("tl_instruction.md", PLAN + "\n" + task(4, "1. One"))

    assert instance.ask("tasks") == "1\n2\n4\n"


def test_tasks_on_a_plan_holding_no_task_prints_nothing(instance) -> None:
    instance.write("tl_instruction.md", "# Plan\n\n## Project layout\n\nx\n")

    assert instance.ask("tasks") == ""


def test_tasks_takes_no_number(instance) -> None:
    assert instance.run(["tasks", "4", *instance.flags()]) == (
        2, "", f"task_slice: unexpected argument '4' — {USAGE}\n",
    )


def test_tasks_reads_the_plan_and_no_other_document(instance) -> None:
    read_bytes = create_autospec(read_file_bytes, side_effect=read_file_bytes)

    code = main(
        ["tasks", *instance.flags()], files=Files(), read_bytes=read_bytes,
        stdout=BytesIO(), stderr=StringIO(),
    )

    assert code == 0
    assert read_bytes.call_args_list == [call(str(instance.change / "tl_instruction.md"))]


@pytest.mark.parametrize(
    "verb, line",
    [
        (["task", "7"], "refused task 7 — tl_instruction.md holds no Task 7"),
        (
            ["unit"],
            "refused unit — the Needs a plan: line of change_design.md does not read no, so the "
            "change is sliced by task",
        ),
    ],
)
def test_a_refusal_exits_1_with_one_line_and_nothing_on_stdout(instance, verb, line) -> None:
    assert instance.run([*verb, *instance.flags()]) == (1, "", f"task_slice: {line}\n")


def test_every_verb_refuses_when_its_document_is_absent(instance) -> None:
    for name in DOCUMENTS:
        (instance.change / name).unlink()

    for verb, line in [
        (["task", "1"], "refused task 1 — the change holds no tl_instruction.md"),
        (["unit"], "refused unit — the change holds no change_design.md"),
        (["change-level"], "refused change-level — the change holds no tl_instruction.md"),
        (["coverage"], "refused coverage — the change holds no change_design.md"),
        (["tasks"], "refused tasks — the change holds no tl_instruction.md"),
    ]:
        assert instance.run([*verb, *instance.flags()]) == (1, "", f"task_slice: {line}\n")


@pytest.mark.parametrize(
    "argv, line",
    [
        (["task"], "task needs a task number"),
        (["task", "0"], "task number '0' is not a positive whole number"),
        (["task", "-2"], "task number '-2' is not a positive whole number"),
        (["task", "x"], "task number 'x' is not a positive whole number"),
        (["bogus"], "unknown verb 'bogus'"),
        (["unit", "extra"], "unexpected argument 'extra'"),
        ([], "task, tasks, unit, change-level or coverage is required"),
    ],
)
def test_a_wrong_call_exits_2_with_the_usage(instance, argv, line) -> None:
    assert instance.run([*argv, *instance.flags()]) == (2, "", f"task_slice: {line} — {USAGE}\n")


def test_task_as_the_last_word_needs_a_number(instance) -> None:
    assert instance.run([*instance.flags(), "task"]) == (
        2, "", f"task_slice: task needs a task number — {USAGE}\n",
    )


def test_a_call_missing_a_flag_or_its_value_exits_2(instance) -> None:
    assert instance.run(["unit", "--project", PROJECT]) == (
        2, "", f"task_slice: --instance-root is required — {USAGE}\n",
    )
    assert instance.run(["unit", "--key"]) == (
        2, "", f"task_slice: --key needs a value — {USAGE}\n",
    )


def test_a_call_for_a_key_with_no_worktree_exits_2(instance) -> None:
    argv = ["unit", "--instance-root", str(instance.root), "--project", PROJECT, "--key", "other"]

    assert instance.run(argv) == (
        2, "", f"task_slice: no worktree for other under {instance.root} — {USAGE}\n",
    )


def test_no_verb_changes_a_file_or_makes_a_commit(instance) -> None:
    instance.save()
    tree, head = instance.tree(), instance.git("rev-parse", "HEAD")

    for verb in (
        ["task", "1"], ["task", "9"], ["tasks"], ["unit"], ["change-level"], ["coverage"],
    ):
        instance.run([*verb, *instance.flags()])

    assert (instance.tree(), instance.git("rev-parse", "HEAD")) == (tree, head)


def unsaved(instance: Instance) -> None:
    pass


def recordless(instance: Instance) -> None:
    instance.save(record=False)


def stale(instance: Instance) -> None:
    instance.save()
    instance.write("change_design.md", DESIGN + "more\n")


def counting(instance: Instance) -> None:
    instance.save()


@pytest.mark.parametrize("standing", [unsaved, recordless, stale, counting])
def test_the_standing_agrees_with_review_result_check(instance, standing) -> None:
    standing(instance)
    checked = review_result_main(
        ["check", *instance.flags()], files=Files(), read_bytes=read_file_bytes,
        stdout=StringIO(), stderr=StringIO(),
    )

    assert instance.ask("task", "1").endswith(SAVED) is (checked == 0)
