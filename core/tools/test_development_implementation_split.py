"""The developer skill is split by phase, and a run reads only the prompts of the phases it enters.

WHY THIS EXISTS
    `development-implementation` was one `SKILL.md` that every launched developer run loaded whole.
    It is now a thin `SKILL.md` that routes, and one prompt per phase under its own `prompts/`. The
    split is worth something only while these stay true, and the tests below hold them:

    - the routing section names every prompt on disk, and names none that is not there (CP-944);
    - a run whose every task has landed — the close-only run — reads no file holding the build's
      per-task loop or its lanes (CP-945, CP-946), on a change with no tasks too (CP-965);
    - the routing names the build of a change with no tasks, and when the run reads it, in a row
      that is not a close-only state (CP-961, CP-962, CP-965);
    - the every-run row names the review prompt and no other (CP-965);
    - the routing section forbids opening an unentered phase's prompt by any tool, and no prompt
      restates the rule (CP-969 to CP-972, CP-975);
    - the close reaches the re-lane note's form in `SKILL.md`, without the build prompt, and its
      re-lane bullet names no file at all (CP-963), and the build prompt's lanes still point at
      that form (CP-964);
    - every pointer a run meets in the review is reachable there, the ask row covers the no-reach
      record, the section says when each phase is entered and which copy of the skill its rule
      reaches, and its two key statements are pinned (CP-979, CP-980, CP-983 to CP-985);
    - the section's sentence that bars an early read is pinned whole, so dropping or reversing it
      is seen;
    - each prompt opens with its own version marker and names no literal project (CP-955), and the
      cold-read manifest lists `SKILL.md` and then every prompt (CP-957);
    - the doctrine names the shape (CP-950, CP-951).

    Everything is read from committed files; nothing is written. Each assertion anchors on a short
    string, matched after whitespace is collapsed, so a line wrap cannot split it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # core/tools on path

from coldread.manifest import load_stack

REPO = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO / "skills" / "developer" / ".claude" / "skills" / "development-implementation"
SKILL = SKILL_DIR / "SKILL.md"
PROMPTS = SKILL_DIR / "prompts"
ROUTING_HEADING = "## Which prompt a run reads, and when"

# The states a close-only run passes through, by the opening words of their rows in the routing
# table: every task has landed or been deferred, and the completion check reopens none (CP-945).
CLOSE_ONLY_STATES = (
    "Every run, once the startup gates pass",
    "The launch prompt carries `Tasks 1–<N> are committed`",
    "The run first enters any one of the resume check, the build or the close",
    "The run first enters the build or the close",
    "No task remains to implement or defer",
)

# The build's text: the per-task loop and the six task lanes (the request's own words).
BUILD_MARKERS = (
    "#### Work and repair",
    "**(a) Preserving relocation lane**",
    "**(b) No-test structural lane**",
    "**(c) Review-verified lane**",
    "**(d) Already-green lane**",
    "**(e) TDD lane**",
    "**(f) Red-at-baseline lane**",
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _prompts_on_disk() -> list[Path]:
    return sorted(PROMPTS.glob("*.md"))


def _section(heading: str) -> str:
    """The text of `SKILL.md` under a heading, up to the next one of its level or a higher one."""
    text = SKILL.read_text("utf-8")
    start = text.index(f"\n{heading}\n") + len(heading) + 1
    level = len(heading) - len(heading.lstrip("#"))
    following = re.compile(rf"^#{{1,{level}}} ", re.MULTILINE).search(text, start)
    return text[start:following.start() if following else len(text)]


def _routing_prose() -> str:
    """The routing section's text outside its table, whitespace collapsed."""
    return _flat("\n".join(line for line in _section(ROUTING_HEADING).splitlines()
                           if not line.startswith("|")))


def _missing_from_routing(statements: tuple[str, ...]) -> list[str]:
    prose = _routing_prose()
    return [statement for statement in statements if statement not in prose]


def _routing_cells() -> list[tuple[str, str]]:
    """Each row of the routing table: its state, and its read column."""
    rows = []
    for line in _section(ROUTING_HEADING).splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) < 2 or set(cells[0]) <= {"-"}:
            continue
        if cells[0] == "State":
            continue
        rows.append((cells[0], cells[-1]))
    return rows


def _prompts_named(read_cell: str) -> list[str]:
    return re.findall(r"`prompts/([a-z_]+\.md)`", read_cell)


def _routing_rows() -> list[tuple[str, list[str]]]:
    """Each row of the routing table: its state, and the prompt files its read column names."""
    return [(state, _prompts_named(read)) for state, read in _routing_cells()]


def _rows_for_a_change_with_no_tasks() -> list[tuple[str, str]]:
    """The routing rows whose state names both kinds of change that hold no task."""
    kinds = ("**Lane:** small", "**Needs a plan:** no")
    return [(state, read) for state, read in _routing_cells()
            if all(kind in _flat(state) for kind in kinds)]


def test_the_skill_has_more_than_one_phase_prompt():
    assert len(_prompts_on_disk()) > 1


def test_the_routing_names_every_prompt_on_disk_and_no_other():
    named = {name for _, prompts in _routing_rows() for name in prompts}

    assert named == {path.name for path in _prompts_on_disk()}


def test_a_close_only_run_reads_no_file_holding_the_builds_text():
    rows = _routing_rows()
    close_only = [prompts for state, prompts in rows if state.startswith(CLOSE_ONLY_STATES)]
    assert len(close_only) == len(CLOSE_ONLY_STATES), [state for state, _ in rows]
    read = [SKILL, *(PROMPTS / name for prompts in close_only for name in prompts)]

    assert PROMPTS / "build.md" not in read
    for path in read:
        text = path.read_text("utf-8")
        assert [marker for marker in BUILD_MARKERS if marker in text] == [], path.name


def test_the_routing_names_the_build_of_a_change_with_no_tasks():
    rows = _rows_for_a_change_with_no_tasks()
    assert len(rows) == 1, [state for state, _ in _routing_cells()]
    state, read = rows[0]
    entries = (
        "first build",
        "a resume of it",
        "the resume check",
        "the close returns to",
        "code-integrity-report.md",
        "this run's own work shows up",
        "the repair before a close on a re-entry",
    )

    assert _prompts_named(read) == ["build.md"]
    assert "a change with no tasks" in _flat(state)
    assert [entry for entry in entries if entry not in _flat(state)] == []
    assert "when it first comes to" in _flat(read)
    assert "before the close" in _flat(read)


def test_the_build_of_a_change_with_no_tasks_is_not_a_close_only_state():
    states = [state for state, _ in _rows_for_a_change_with_no_tasks()]

    assert len(states) == 1
    assert not states[0].startswith(CLOSE_ONLY_STATES)


def test_the_routing_forbids_opening_an_unentered_phases_prompt_by_any_tool():
    anchors = (
        # the base statement, kept word for word as the paragraph's opening (CP-973)
        "reads only the prompts of the phases it enters",
        # the prohibition (CP-969)
        "by any tool",
        "a shell command included",
        "`head`",
        "`cat`",
        "`sed`",
        "`grep`",
        # what opening a prompt is (CP-970)
        "any part of its content",
        "only whether or where it matches",
        "as the `Read` tool does",
        "a search over a folder",
        "opens none",
        # when a phase is entered (CP-971)
        "by being in the state that row names",
        "and not before",
        "reaches that point later",
        # a pointer to a prompt (CP-972)
        "is not a route",
    )

    assert _missing_from_routing(anchors) == []


def test_the_routing_states_a_run_opens_no_prompt_of_an_unentered_phase():
    assert "A run opens no prompt of a phase it has not entered" in _routing_prose()


def test_the_routing_states_a_shell_read_of_a_prompt_file_opens_it():
    statement = "A `head`, `cat`, `sed` or `grep` on a prompt file opens it"

    assert statement in _routing_prose()


def test_the_routing_states_a_prompt_opened_early_is_of_a_phase_not_entered():
    # The whole sentence: a fragment of it stays in the text when the sentence is reversed.
    statement = ("A prompt opened earlier is a prompt of a phase not entered, "
                 "even when the run reaches that point later.")

    assert statement in _routing_prose()


def test_the_routing_states_when_each_phase_is_entered():
    statements = (
        "never by what the run has read",
        "enters no phase",
        "has finished once its whole Step 1 has finished",
        "is entered once the review has finished",
        "in no build row's state",
        "reopened no task",
        "does not by itself put the run in the close",
    )

    assert _missing_from_routing(statements) == []


def test_the_routing_states_what_puts_the_run_in_the_review_the_build_and_the_close():
    statements = (
        "is entered once the startup gates pass",
        "the critical review pass (Step 1b) included",
        "is entered at the first state a build row names",
        "is entered once no task remains to implement or defer",
        "re-check of every task it is left to check included",
    )

    assert _missing_from_routing(statements) == []


def test_the_routing_says_another_copy_of_the_skill_opens_no_prompt():
    statements = (
        "the copy of this skill the run was loaded from",
        "opens no prompt in the rule's sense",
        "takes no instruction from such a copy",
    )

    assert _missing_from_routing(statements) == []


def test_the_ask_row_covers_a_no_reach_record():
    states = [_flat(state) for state, read in _routing_cells()
              if "ask_qa.md" in _prompts_named(read)]

    assert len(states) == 1, states
    assert "no-reach record" in states[0]
    assert "the recorded way in does reach" in states[0]


def test_no_prompt_states_the_phase_read_rule():
    statements = ("by any tool", "phase it has not entered", "phases it enters")
    prompts = _prompts_on_disk()

    assert prompts
    assert [(path.name, statement) for path in prompts for statement in statements
            if statement in _flat(path.read_text("utf-8"))] == []


def test_the_every_run_row_names_the_review_prompt_only():
    every_run = [prompts for state, prompts in _routing_rows() if state.startswith("Every run")]

    assert every_run == [["review.md"]]


def test_no_prompt_the_review_reads_names_the_build_prompt():
    reviewing = {name for state, prompts in _routing_rows()
                 if state.startswith("Every run") or "the review comes to" in state
                 for name in prompts}

    assert reviewing
    assert [name for name in sorted(reviewing)
            if "build.md" in (PROMPTS / name).read_text("utf-8")] == []


def test_the_stopping_condition_sits_in_the_deferral_prompt_once():
    condition = "remains developer work; do not convert it into a deferral"
    holders = [path.name for path in [SKILL, *_prompts_on_disk()]
               for _ in range(_flat(path.read_text("utf-8")).count(condition))]

    assert holders == ["deferral.md"]


def test_the_close_reaches_the_re_lane_form_without_the_build_prompt():
    asking = _flat(_section("#### Ask the chain before the marker is committed"))
    template = _section("### The closing commit").splitlines()

    assert "prompts/build.md" not in asking
    assert "`Task N no red (lane d)`" in asking
    assert "`Task N red at baseline (lane f)`" in asking
    assert "§ *The closing commit*" in asking
    for form in ("- Task N no red (lane d) —", "- Task N red at baseline (lane f) —"):
        assert any(line.startswith(form) for line in template), form


def test_the_re_lane_bullet_names_the_template_lines_and_no_prompt_file():
    asking = _section("#### Ask the chain before the marker is committed")
    bullets = [bullet for bullet in re.split(r"\n(?=- )", asking)
               if bullet.startswith("- its red phase could not go red")]
    assert len(bullets) == 1, asking
    bullet = _flat(bullets[0])

    assert not re.search(r"[A-Za-z_]+\.md", bullet), bullet
    assert "`Task N no red (lane d)`" in bullet
    assert "`Task N red at baseline (lane f)`" in bullet
    assert "§ *The closing commit*" in bullet


def test_the_build_prompts_re_lane_paragraphs_still_name_the_template_line():
    pointer = "the template line in `SKILL.md` § *The closing commit*"

    assert _flat((PROMPTS / "build.md").read_text("utf-8")).count(pointer) == 2


def test_the_builds_text_sits_in_the_build_prompt_once():
    files = [SKILL, *_prompts_on_disk()]
    for marker in BUILD_MARKERS:
        holders = [path.name for path in files
                   for _ in range(path.read_text("utf-8").count(marker))]
        assert holders == ["build.md"], marker


def test_a_moved_rule_sits_once_in_the_split_with_its_words():
    rule = "The subject must never contain `implementation complete`."
    files = [SKILL, *_prompts_on_disk()]

    assert sum(_flat(path.read_text("utf-8")).count(rule) for path in files) == 1


def test_each_prompt_opens_with_its_version_and_names_no_literal_project_or_home_path():
    for path in _prompts_on_disk():
        text = path.read_text("utf-8")
        assert re.match(r'---\nversion: "\d+\.\d+\.\d+"\n---\n', text), path.name
        assert not re.search(r"system/projects/[a-z]", text), path.name
        assert "~/.claude/" not in text, path.name


def test_each_prompt_names_skill_md_as_the_file_that_sends_a_run_to_it():
    for path in _prompts_on_disk():
        body = path.read_text("utf-8").split("\n---\n", 1)[1]
        assert f"`SKILL.md` § *{ROUTING_HEADING[3:]}* sends a run here" in _flat(body), path.name


def test_the_cold_read_manifest_lists_skill_md_then_every_prompt():
    manifest = json.loads((SKILL_DIR / "stack.json").read_text("utf-8"))
    substance = manifest["substance"]
    relative = [path.relative_to(REPO).as_posix() for path in _prompts_on_disk()]

    assert substance[0] == SKILL.relative_to(REPO).as_posix()
    assert sorted(substance[1:]) == relative
    assert len(load_stack(str(SKILL_DIR), str(REPO)).substance) == len(relative) + 1


def test_the_structure_map_names_the_phase_shape_and_its_case():
    structure = REPO / "core" / "doctrine" / "setup" / "kensaiapp_structure.md"
    text = _flat(structure.read_text("utf-8"))

    assert "may instead hold one prompt per phase, read by phase" in text
    assert "as `development-implementation`'s does" in text
    assert "a run reads only the prompts of the phases it enters" in text


def test_the_authoring_layers_say_the_phase_prompts_are_one_body():
    text = _flat((REPO / "core" / "doctrine" / "setup" / "authoring_layers.md").read_text("utf-8"))

    assert "**One prompt per phase** is a shape the skill's prompts may take" in text
    assert "body, partitioned by phase" in text
    assert "every piece of its thinking sits in exactly one of them" in text
