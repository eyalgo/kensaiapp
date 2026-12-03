"""Layer-1 characterization of what the eval viewer shows for an answer-only run.

The run-skill-evals workflow writes such a run's reply to ``outputs/answer.md`` and its work log to
``outputs/transcript.md``. The owner can review the reply only because the viewer lists the first as
a run's output and hides the second. Adding ``answer.md`` to the viewer's metadata names, or renaming
the file, would hide every reply of a round while the workflow's own tests stayed green.
"""

from __future__ import annotations

from pathlib import Path

import generate_review

RUN_ID = "case-one-with_skill"


def _answer_only_round(workspace: Path, answer: str, answer_name: str = "answer.md") -> Path:
    outputs = workspace / "case-one" / "with_skill" / "outputs"
    outputs.mkdir(parents=True)
    (outputs / answer_name).write_text(answer)
    (outputs / "transcript.md").write_text("Read the task, then replied.")
    return workspace


def _answer_output(content: str, name: str = "answer.md") -> dict:
    return {"name": name, "type": "text", "content": content}


def test_an_answer_only_run_shows_its_answer_file_and_no_transcript(tmp_path):
    answer = "The runner needs access to the Docker socket.\nGrant it read-only."
    workspace = _answer_only_round(tmp_path / "iteration-2", answer)

    runs = generate_review.find_runs(workspace)

    assert [(run["id"], run["outputs"]) for run in runs] == [(RUN_ID, [_answer_output(answer)])]


def test_the_previous_round_comparison_carries_that_rounds_answer_file(tmp_path):
    previous = _answer_only_round(tmp_path / "iteration-1", "The earlier reply.")

    comparison = generate_review.load_previous_iteration(previous)

    assert comparison[RUN_ID]["outputs"] == [_answer_output("The earlier reply.")]


def test_the_previous_round_comparison_carries_an_earlier_rounds_output_by_its_own_name(tmp_path):
    """Rounds before ``answer.md`` named their reply file themselves, as iteration 1's ``decision.md``."""
    previous = _answer_only_round(tmp_path / "iteration-1", "The earlier decision.", "decision.md")

    comparison = generate_review.load_previous_iteration(previous)

    assert comparison[RUN_ID]["outputs"] == [_answer_output("The earlier decision.", "decision.md")]
