"""Layer 2 — the command that hands a developer run its phase prompt, on a real git instance.

Every case lays out a temporary instance: a main checkout, a change worktree on the key's branch with
a plan and developer commits on it, and a `core/` with the skill's prompts beside it. `main` is
handed the real file readers, the real git, the real clock and the real ledger append; nothing is
faked. The streams are in-memory: stdout carries the prompt's bytes, stderr one line.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path

import pytest
from chain import Files

from kensai.domain.phase_ledger import cap_fired_line
from kensai.domain.review_result import DOCUMENTS
from kensai.entrypoints.phase_prompt import main, read_prompt_bytes
from kensai.entrypoints.review_result import main as review_result_main
from kensai.entrypoints.task_slice import main as task_slice_main
from testing.test_phase_prompt_support import (
    KEY, LEDGER_NAME, PROJECT, Instance, prompt_bytes)

EARLIER_LEDGER_NAME = "claude-development-implementation-20261208-090909-5.phases.jsonl"
REVIEW_PHASES = ("landing", "deferral", "build")
USAGE = "usage: phase_prompt.py <phase> --instance-root <main checkout> --project <project> --key <key>"


@pytest.fixture
def instance(tmp_path: Path) -> Instance:
    return Instance(tmp_path)


def test_review_prints_the_prompt_byte_for_byte(instance: Instance) -> None:
    code, stdout, stderr = instance.ask("review")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("review")
    assert instance.ledger_phases() == ("review",)


def test_every_other_phase_names_its_own_file(instance: Instance) -> None:
    instance.save_review()
    environ = instance.environ(KENSAIAPP_RESUME_AFTER="3")
    instance.ledger.write_text(cap_fired_line(datetime.now(timezone.utc)))
    instance.land(1)

    for phase in ("ask-qa", "ask-architect", "resume", "landing", "deferral", "build", "pause"):
        code, stdout, stderr = instance.ask(phase, environ=environ)

        assert (code, stderr) == (0, ""), phase
        assert stdout == prompt_bytes(phase), phase


def test_build_before_the_review_saved_is_refused(instance: Instance) -> None:
    code, stdout, stderr = instance.ask("build")

    assert (code, stdout) == (1, b"")
    assert stderr == "phase_prompt: refused build — the review has not saved its result in this run\n"


def _no_record_line(phase: str) -> str:
    return (f"phase_prompt: refused {phase} — the saved review result does not count, because it "
            "carries no readable record of what it was made from\n")


def _stale_line(phase: str) -> str:
    return (f"phase_prompt: refused {phase} — the saved review result no longer counts, because a "
            "document it was made from has changed since it was saved\n")


def test_a_result_with_no_record_from_another_run_is_refused(instance: Instance) -> None:
    instance.save_review(run=EARLIER_LEDGER_NAME, record=False)

    assert instance.ask("build") == (1, b"", _no_record_line("build"))


def test_a_review_result_with_no_language_line_does_not_count(instance: Instance) -> None:
    (instance.change / "review_result.md").write_text(
        f"Run: {LEDGER_NAME}\n\nLanguage resolution:\n\nStep 1b review:\n- Design coverage: ok\n\n"
        + instance.record())

    code, stdout, stderr = instance.ask("build")

    assert (code, stdout) == (1, b"")
    assert "the review has not saved its result in this run" in stderr


def test_build_is_handed_while_a_task_is_left(instance: Instance) -> None:
    instance.land(1)
    instance.save_review()

    code, stdout, stderr = instance.ask("build")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("build")


def test_close_only_launch_gets_close_and_is_refused_build(instance: Instance) -> None:
    instance.land(1)
    instance.land(2)

    assert instance.ask("review")[0] == 0
    instance.save_review()
    code, stdout, stderr = instance.ask("build")
    assert (code, stdout) == (1, b"")
    assert stderr == "phase_prompt: refused build — no task is left to build\n"
    code, stdout, stderr = instance.ask("close")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("close")
    assert instance.ledger_phases() == ("review", "close")


def test_an_integrity_report_lets_build_through_with_no_task_left(instance: Instance) -> None:
    instance.land(1)
    instance.land(2)
    instance.save_review()
    (instance.change / "code-integrity-report.md").write_text("# report\n")

    code, stdout, stderr = instance.ask("build")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("build")


def test_a_close_with_a_task_left_is_refused(instance: Instance) -> None:
    instance.land(1)

    code, stdout, stderr = instance.ask("close")

    assert (code, stdout) == (1, b"")
    assert stderr == "phase_prompt: refused close — a task is still to build or defer\n"


def test_resume_needs_the_setting_in_the_environment(instance: Instance) -> None:
    refused = instance.ask("resume")
    handed = instance.ask("resume", environ=instance.environ(KENSAIAPP_RESUME_AFTER="3"))

    assert refused[:2] == (1, b"")
    assert refused[2] == (
        "phase_prompt: refused resume — KENSAIAPP_RESUME_AFTER, the resume setting, "
        "is not a positive whole number\n")
    assert handed == (0, prompt_bytes("resume"), "")


def test_pause_waits_for_the_cap_line(instance: Instance) -> None:
    refused = instance.ask("pause")
    instance.ledger.write_text(cap_fired_line(datetime.now(timezone.utc)))
    handed = instance.ask("pause")

    assert refused[:2] == (1, b"")
    assert refused[2] == "phase_prompt: refused pause — the context cap has not fired in this run\n"
    assert handed == (0, prompt_bytes("pause"), "")


def test_the_ledger_is_untouched_by_a_refusal(instance: Instance) -> None:
    instance.ask("review")
    before = instance.ledger.read_text()

    instance.ask("build")
    instance.ask("pause")
    instance.ask("close")

    assert instance.ledger.read_text() == before
    assert instance.ledger_phases() == ("review",)


def test_with_no_ledger_the_prompt_is_handed_and_nothing_is_written(instance: Instance) -> None:
    before = sorted(p.name for p in instance.ledger.parent.iterdir())

    code, stdout, stderr = instance.ask("review", environ={})

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("review")
    assert sorted(p.name for p in instance.ledger.parent.iterdir()) == before


def test_an_unreadable_prompt_is_refused_and_not_logged(instance: Instance) -> None:
    (instance.prompts / "review.md").unlink()

    code, stdout, stderr = instance.ask("review")

    assert (code, stdout) == (1, b"")
    assert stderr == f"phase_prompt: cannot read the review prompt at {instance.prompts / 'review.md'}\n"
    assert instance.ledger_phases() == ()


def test_usage_errors_exit_2(instance: Instance) -> None:
    root = str(instance.root)
    cases = {
        ("bogus", "--instance-root", root, "--project", PROJECT, "--key", KEY): (
            "phase_prompt: unknown phase 'bogus' — the phases are review, resume, landing, "
            "deferral, build, pause, close, ask-qa and ask-architect"),
        ("review", "--instance-root", root, "--project", PROJECT): (
            f"phase_prompt: --key is required — {USAGE}"),
        (): f"phase_prompt: <phase> is required — {USAGE}",
        ("review", "--project", PROJECT, "--key", KEY): (
            f"phase_prompt: --instance-root is required — {USAGE}"),
        ("review", "--instance-root", root, "--project", PROJECT, "--key"): (
            f"phase_prompt: --key needs a value — {USAGE}"),
        ("review", "extra", "--instance-root", root, "--project", PROJECT, "--key", KEY): (
            f"phase_prompt: unexpected argument 'extra' — {USAGE}"),
        ("review", "--instance-root", str(instance.tmp), "--project", PROJECT, "--key", KEY): (
            f"phase_prompt: no worktree for {KEY} under {instance.tmp} — --instance-root is the "
            f"main checkout that holds .worktrees/{KEY}"),
    }

    for argv, line in cases.items():
        code, stdout, stderr = instance.ask("", argv=list(argv))

        assert (code, stdout, stderr) == (2, b"", line + "\n"), argv
    assert instance.ledger_phases() == ()


# --- Cases the code-integrity review added, each derived from the spec rule it names -------------


def _small_change(instance: Instance) -> None:
    """Make the change a small one: its request reads `**Lane:** small` and it has no plan, so the
    chain reads it as a change with no plan tasks."""
    (instance.change / "tl_instruction.md").unlink()
    (instance.change / "change_request.md").write_text("# Change request\n\n**Lane:** small\n")


def _open_qa_ask(instance: Instance, *, phase: str, asker: str = "implementation") -> None:
    """Write the change's QA ask record in the main checkout's `system/logs/`, with one open ask."""
    logs = instance.root / "system" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / f"chain-qa-{PROJECT}-{KEY}.json").write_text(
        json.dumps({"answered": [], "open": {"phase": phase, "asker": asker}}))


def test_resume_is_refused_for_a_setting_that_is_not_a_positive_whole_number(
    instance: Instance,
) -> None:
    # CP-998: only a positive whole number is a resume setting.
    for value in ("0", "-2", "two", "", "1.5", " 3"):
        code, stdout, stderr = instance.ask(
            "resume", environ=instance.environ(KENSAIAPP_RESUME_AFTER=value))

        assert (code, stdout) == (1, b""), value
        assert stderr == (
            "phase_prompt: refused resume — KENSAIAPP_RESUME_AFTER, the resume setting, "
            "is not a positive whole number\n"), value
    assert instance.ledger_phases() == ()


def test_a_review_result_with_no_run_line_does_not_count(instance: Instance) -> None:
    # CP-999 and CP-1000: the file must say which run wrote it.
    (instance.change / "review_result.md").write_text(
        "Language resolution:\n- Python — step 3\n\nStep 1b review:\n- Design coverage: ok\n\n"
        + instance.record())

    code, stdout, stderr = instance.ask("build")

    assert (code, stdout) == (1, b"")
    assert stderr == "phase_prompt: refused build — the review has not saved its result in this run\n"


def test_with_no_ledger_any_run_line_counts(instance: Instance) -> None:
    # A run with no ledger is judged as any other: what the `Run:` line names decides nothing.
    instance.save_review(run="none")

    code, stdout, stderr = instance.ask("build", environ={})

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("build")


def test_landing_and_deferral_wait_for_the_review_then_are_handed(instance: Instance) -> None:
    # CP-999: landing and deferral are refused before the review saved its result, handed after.
    for phase in ("landing", "deferral"):
        assert instance.ask(phase) == (
            1, b"", f"phase_prompt: refused {phase} — the review has not saved its result in this run\n")
    instance.save_review()

    for phase in ("landing", "deferral"):
        assert instance.ask(phase) == (0, prompt_bytes(phase), "")
    assert instance.ledger_phases() == ("landing", "deferral")


def test_an_open_qa_ask_owed_to_implementation_lets_build_through(instance: Instance) -> None:
    # CP-1001, the QA clause: every task landed, but QA's re-run has landed and the walk is back
    # with the implementation step.
    instance.land(1)
    instance.land(2)
    instance.save_review()
    _open_qa_ask(instance, phase="return")

    code, stdout, stderr = instance.ask("build")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("build")


def test_a_qa_ask_still_owed_to_qa_does_not_let_build_through(instance: Instance) -> None:
    # CP-1001: an ask whose re-run has not landed is owed to QA's step, not to the implementation.
    instance.land(1)
    instance.land(2)
    instance.save_review()
    _open_qa_ask(instance, phase="re-run")

    code, stdout, stderr = instance.ask("build")

    assert (code, stdout) == (1, b"")
    assert stderr == "phase_prompt: refused build — no task is left to build\n"


def test_a_close_already_handed_lets_build_through(instance: Instance) -> None:
    # CP-1001, the last clause: the close returned the run to a task.
    instance.land(1)
    instance.land(2)
    instance.save_review()
    assert instance.ask("close")[0] == 0

    code, stdout, stderr = instance.ask("build")

    assert (code, stderr) == (0, "")
    assert stdout == prompt_bytes("build")
    assert instance.ledger_phases() == ("close", "build")


def test_a_change_with_no_plan_tasks_closes_only_after_build(instance: Instance) -> None:
    # CP-1001 (no plan tasks is work left) and CP-1003 (close waits for build in the ledger).
    _small_change(instance)
    instance.save_review()

    refused = instance.ask("close")
    built = instance.ask("build")
    closed = instance.ask("close")

    assert refused == (
        1, b"", "phase_prompt: refused close — the build prompt has not been handed to this run\n")
    assert built == (0, prompt_bytes("build"), "")
    assert closed == (0, prompt_bytes("close"), "")
    assert instance.ledger_phases() == ("build", "close")


def test_a_change_with_no_plan_tasks_and_no_ledger_may_close(instance: Instance) -> None:
    # CP-1003: on a change with no plan tasks, a run with no ledger is handed the close.
    _small_change(instance)

    assert instance.ask("close", environ={}) == (0, prompt_bytes("close"), "")


def test_a_plan_with_no_task_heading_counts_as_no_plan_tasks(tmp_path: Path) -> None:
    # CP-1001: a plan that lists no task is a change with no plan tasks, so build has work.
    instance = Instance(tmp_path, tasks=0)
    instance.save_review()

    assert instance.ask("build") == (0, prompt_bytes("build"), "")


# --- A saved result counts for every run while the documents it was made from are unchanged -------


def test_a_later_run_is_handed_the_phases_on_an_earlier_runs_result(instance: Instance) -> None:
    instance.save_review(run=EARLIER_LEDGER_NAME)

    for phase in REVIEW_PHASES:
        assert instance.ask(phase) == (0, prompt_bytes(phase), ""), phase
    assert instance.ledger_phases() == REVIEW_PHASES


@pytest.mark.parametrize("has_ledger", [True, False], ids=["a-ledger", "no-ledger"])
@pytest.mark.parametrize("document", ["tl_instruction.md", "change_design.md", "change_spec.md"])
def test_a_changed_document_refuses_the_three_phases(
    instance: Instance, document: str, has_ledger: bool
) -> None:
    instance.save_review(run=EARLIER_LEDGER_NAME)
    with (instance.change / document).open("a") as handle:
        handle.write("edited\n")
    environ = instance.environ() if has_ledger else {}

    for phase in REVIEW_PHASES:
        assert instance.ask(phase, environ=environ) == (1, b"", _stale_line(phase)), phase
    assert not instance.ledger.exists()


def test_a_plan_that_appears_later_makes_the_result_stale(instance: Instance) -> None:
    (instance.change / "change_design.md").write_text("# design\n\n**Needs a plan:** no\n")
    plan = instance.change / "tl_instruction.md"
    plan_text = plan.read_text()
    plan.unlink()
    instance.save_review(run=EARLIER_LEDGER_NAME)
    plan.write_text(plan_text)

    for phase in REVIEW_PHASES:
        assert instance.ask(phase) == (1, b"", _stale_line(phase)), phase


def test_this_runs_own_result_goes_stale_too(instance: Instance) -> None:
    instance.save_review()
    (instance.change / "tl_instruction.md").write_text("### Task 1: another\n")

    assert instance.ask("build") == (1, b"", _stale_line("build"))


def test_a_deleted_document_makes_the_result_stale(instance: Instance) -> None:
    instance.save_review()
    (instance.change / "change_spec.md").unlink()

    assert instance.ask("landing") == (1, b"", _stale_line("landing"))


def test_a_document_put_back_to_its_saved_bytes_counts(instance: Instance) -> None:
    instance.save_review()
    design = instance.change / "change_design.md"
    saved = design.read_bytes()
    design.write_text("edited\n")
    design.write_bytes(saved)

    assert instance.ask("landing") == (0, prompt_bytes("landing"), "")


def test_a_change_with_none_of_the_three_documents_keeps_its_result(instance: Instance) -> None:
    for name in DOCUMENTS:
        (instance.change / name).unlink()
    instance.save_review(run=EARLIER_LEDGER_NAME)

    assert instance.ask("landing") == (0, prompt_bytes("landing"), "")


def test_this_runs_result_with_no_record_is_refused(instance: Instance) -> None:
    instance.save_review(record=False)

    for phase in REVIEW_PHASES:
        assert instance.ask(phase) == (1, b"", _no_record_line(phase)), phase


def test_a_result_with_no_record_is_refused_to_a_run_with_no_ledger(instance: Instance) -> None:
    instance.save_review(run="none", record=False)

    for phase in REVIEW_PHASES:
        assert instance.ask(phase, environ={}) == (1, b"", _no_record_line(phase)), phase
    assert not instance.ledger.exists()


def test_a_run_with_no_ledger_is_handed_the_phases_on_an_earlier_runs_result(
    instance: Instance,
) -> None:
    instance.save_review(run=EARLIER_LEDGER_NAME)

    for phase in REVIEW_PHASES:
        assert instance.ask(phase, environ={}) == (0, prompt_bytes(phase), ""), phase
    assert not instance.ledger.exists()


def _nothing_saved(instance: Instance) -> None:
    pass


def _saved_with_no_record(instance: Instance) -> None:
    instance.save_review(record=False)


def _saved_then_changed(instance: Instance) -> None:
    instance.save_review()
    (instance.change / "change_spec.md").write_text("edited\n")


def _saved(instance: Instance) -> None:
    instance.save_review()


@pytest.mark.parametrize(
    "prepare", [_nothing_saved, _saved_with_no_record, _saved_then_changed, _saved])
def test_check_agrees_with_the_phase_program(instance: Instance, prepare) -> None:
    prepare(instance)
    instance.ledger.write_text(cap_fired_line(datetime.now(timezone.utc)))
    before = instance.ledger.read_bytes()
    stdout, stderr = StringIO(), StringIO()

    checked = review_result_main(
        ["check", "--instance-root", str(instance.root), "--project", PROJECT, "--key", KEY],
        files=Files(), read_bytes=read_prompt_bytes, stdout=stdout, stderr=stderr)

    assert instance.ledger.read_bytes() == before
    assert "prompt —" not in stdout.getvalue()
    assert checked == instance.ask("landing")[0]


# --- the language hand-over on `review` --------------------------------------------------

SAVED_HEADING = (
    "==> A saved review result counts — take its language lines below and open no language "
    "packet <==\n"
).encode()
PICK_HEADING = (
    "==> No saved review result counts — take the languages below, which the project card "
    "declares <==\n"
).encode()
PROMPT_HEADING = b"==> Review prompt <==\n"
LANGUAGE_BLOCK = b"Language resolution:\n- Python \xe2\x80\x94 step 3, inferred from extensions\n"
PACKETS = Path("doctrine", "engineering", "languages")
REGISTRY = (
    "## The language registry\n\n| Language | Folder | File extensions |\n|---|---|---|\n"
    "| JavaScript | javascript | `.js` |\n| Python | python | `.py` |\n"
)


def _declare(instance: Instance, languages: str | None, registry: str | None = REGISTRY) -> None:
    """Give the main checkout's card a `Languages:` line and the core its packets."""
    card = "# demo\n\n**Product path:** skills\n"
    if languages is not None:
        card += f"**Languages:** {languages}\n"
    (instance.root / "system" / "projects" / PROJECT / "project.md").write_text(card)
    for folder in ("javascript", "python"):
        (instance.core / PACKETS / folder).mkdir(parents=True, exist_ok=True)
        (instance.core / PACKETS / folder / "README.md").write_text("# packet\n")
    if registry is not None:
        (instance.core / PACKETS / "README.md").write_text(registry)


def _with_prompt(hand_over: bytes) -> bytes:
    return hand_over + PROMPT_HEADING + prompt_bytes("review")


def _packet_line(instance: Instance, language: str) -> bytes:
    readme = instance.core / PACKETS / language.lower() / "README.md"
    return f"- {language} — open its packet at {readme}\n".encode()


def test_a_counting_result_hands_its_language_block(instance: Instance) -> None:
    instance.save_review()

    code, stdout, stderr = instance.ask("review")

    assert (code, stderr) == (0, "")
    assert stdout == _with_prompt(SAVED_HEADING + LANGUAGE_BLOCK)
    assert instance.ledger_phases() == ("review",)


def test_a_block_with_a_blank_line_is_handed_whole_by_both_commands(
    instance: Instance,
) -> None:
    block = "Language resolution:\n- first entry\n\n- second entry\n"
    (instance.change / "tl_instruction.md").write_text(
        "### Task 1: a task\n\n**Cites:**\n- design § 1. A part\n- spec CP-1\n\nbody\n")
    (instance.change / "change_spec.md").write_text("- **CP-1:** a rule\n")
    (instance.change / "change_design.md").write_text("## 1. A part\n\ntext\n")
    (instance.change / "review_result.md").write_text(
        f"Run: {LEDGER_NAME}\n\n{block}\nStep 1b review:\n- Design coverage: ok\n\n"
        + instance.record())
    sliced = BytesIO()

    _, stdout, _ = instance.ask("review")
    code = task_slice_main(
        ["task", "1", "--instance-root", str(instance.root), "--project", PROJECT, "--key", KEY],
        files=Files(), read_bytes=read_prompt_bytes, stdout=sliced, stderr=StringIO(),
    )

    assert code == 0
    assert block.encode() in stdout
    assert block.encode() in sliced.getvalue()


def test_a_python_only_card_picks_python_and_no_javascript(instance: Instance) -> None:
    _declare(instance, "Python")

    code, stdout, stderr = instance.ask("review")

    assert (code, stderr) == (0, "")
    assert stdout == _with_prompt(PICK_HEADING + _packet_line(instance, "Python"))


def test_a_card_with_both_languages_picks_both(instance: Instance) -> None:
    _declare(instance, "Python, JavaScript")

    code, stdout, stderr = instance.ask("review")

    lines = _packet_line(instance, "Python") + _packet_line(instance, "JavaScript")
    assert (code, stderr) == (0, "")
    assert stdout == _with_prompt(PICK_HEADING + lines)


def test_a_counting_result_hands_no_pick(instance: Instance) -> None:
    _declare(instance, "Python, JavaScript")
    instance.save_review()

    _, stdout, _ = instance.ask("review")

    assert stdout == _with_prompt(SAVED_HEADING + LANGUAGE_BLOCK)


def test_a_stale_result_hands_the_pick_and_build_is_still_refused(instance: Instance) -> None:
    _declare(instance, "Python")
    instance.save_review()
    (instance.change / "change_spec.md").write_text("# spec, changed\n")

    _, stdout, _ = instance.ask("review")

    assert stdout == _with_prompt(PICK_HEADING + _packet_line(instance, "Python"))
    assert instance.ask("build") == (1, b"", _stale_line("build"))


@pytest.mark.parametrize(
    "registry, lines",
    [
        pytest.param(
            REGISTRY,
            "- Kotlin — no packet for this language, so proceed on the language-agnostic floor\n",
            id="unknown-language",
        ),
        pytest.param(
            None,
            "The language registry's table could not be read in {registry}, so no packet was "
            "looked up for the languages below. Look for each language's packet yourself, in the "
            "folders beside that file.\n- Kotlin\n",
            id="unreadable-registry",
        ),
    ],
)
def test_an_unknown_language_and_an_unreadable_registry_still_exit_0(
    instance: Instance, registry: str | None, lines: str
) -> None:
    _declare(instance, "Kotlin", registry)

    code, stdout, _ = instance.ask("review")

    expected = lines.format(registry=instance.core / PACKETS / "README.md")
    assert code == 0
    assert stdout == _with_prompt(PICK_HEADING + expected.encode())


@pytest.mark.parametrize("languages", [None, "<blank>", "none"], ids=["no-line", "blank", "none"])
def test_no_languages_line_prints_the_prompt_alone(
    instance: Instance, languages: str | None
) -> None:
    _declare(instance, languages)

    assert instance.ask("review") == (0, prompt_bytes("review"), "")


def test_the_card_is_read_from_the_main_checkout(instance: Instance) -> None:
    _declare(instance, "Python")
    card = instance.worktree / "system" / "projects" / PROJECT / "project.md"
    card.write_text("**Product path:** skills\n**Languages:** JavaScript\n")

    _, stdout, _ = instance.ask("review")

    assert stdout == _with_prompt(PICK_HEADING + _packet_line(instance, "Python"))


def test_every_other_phase_prints_its_prompt_alone_with_a_hand_over_due(
    instance: Instance,
) -> None:
    _declare(instance, "Python")
    instance.save_review()
    environ = instance.environ(KENSAIAPP_RESUME_AFTER="3")
    instance.ledger.write_text(cap_fired_line(datetime.now(timezone.utc)))
    instance.land(1)

    for phase in ("ask-qa", "ask-architect", "resume", "landing", "deferral", "build", "pause"):
        assert instance.ask(phase, environ=environ) == (0, prompt_bytes(phase), ""), phase
    instance.land(2)
    assert instance.ask("close", environ=environ) == (0, prompt_bytes("close"), "")


def test_an_unreadable_prompt_prints_nothing_with_a_hand_over_due(instance: Instance) -> None:
    _declare(instance, "Python")
    instance.save_review()
    (instance.prompts / "review.md").unlink()

    code, stdout, stderr = instance.ask("review")

    assert (code, stdout) == (1, b"")
    assert "cannot read the review prompt" in stderr
    assert instance.ledger_phases() == ()
