"""The development-specs skill quotes the relabel subject words the chain's commit carries."""

from __future__ import annotations

from pathlib import Path

from kensai.domain import relabel

_REPO = Path(__file__).resolve().parents[4]
_SKILL = "product-owner/.claude/skills/development-specs"


def _development_specs_step_four() -> str:
    """Step four of the skill, its line wrapping undone."""
    text = (_REPO / f"skills/{_SKILL}/SKILL.md").read_text(encoding="utf-8")
    start = text.index("### Step 4 — Create the change worktree(s)")
    return " ".join(text[start:text.index("### Step 5 —", start)].split())


def test_development_specs_step_four_quotes_the_relabel_subject_words():
    step = _development_specs_step_four()

    assert f"<key> — {relabel.RELABELLED}" in step
    assert "`$WORKTREE` is the path of the `git worktree list --porcelain` entry on " \
           "`refs/heads/<key>`" in step
    assert step.index(f"<key> — {relabel.RELABELLED}") < step.index("create_change_worktree.py")


def test_development_specs_step_four_keeps_the_branch_exists_refusal_for_every_other_unit():
    step = _development_specs_step_four()

    assert "an existing branch is refused exactly as below" in step
    assert "**A non-zero exit is a halt, `worktree-not-created`.**" in step
    assert step.count(f"<key> — {relabel.RELABELLED}") == 1
    assert step.count("Do not run the create command") == 1
