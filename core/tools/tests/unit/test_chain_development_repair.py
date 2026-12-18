"""Layer-1 tests of the walk's repair of a red that is `main`'s (CP-860–CP-866).

The walk launches the repair and reads its end.

WHY THIS FILE EXISTS: these tests sat in `test_chain_development.py`, a file far over its test
file budget, which the rename of the commit builder had to touch. The section moved here with
every assertion unchanged. The fakes and fixtures the tests share with the rest of the chain's
suite stay in `test_chain_development.py`, and this file imports them from there.
"""

from __future__ import annotations

import pytest

import chain_development as cd
from test_chain_development import (
    CARD,
    CORE,
    INSTANCE,
    KEY,
    PRODUCT,
    REPAIR_DIR,
    WORKTREE,
    _NEW_REPORT,
    _card_with_product_path,
    _main_mends,
    _qa_launches,
    _qa_repairing,
    layout,
    reader,
)
from test_providers import edited_text


_ADVANCE = [f"{CORE}/tools/locked_python.sh",
            f"{CORE}/tools/kensai/entrypoints/commit_builder/commit_builder.py", "--repo", WORKTREE,
            "advance", "--from", "main", "--actor", "senior-engineer", "--surface", "Claude Code"]


def test_the_repair_is_a_senior_engineer_run_and_no_step_the_tables_hold():
    walk = _qa_repairing()

    assert walk.processes.calls[-1]["env"]["INSTRUMENT_RUN_ROLE"] == "senior-engineer"
    assert "repair" not in [entry.id for entry in cd.CHANGE_STEPS + cd.WALK_STEPS]
    assert "dependency-repair" not in [entry.skill for entry in cd.CHANGE_STEPS
                                       + cd.WALK_STEPS]


def test_a_merged_repair_on_an_external_product_advances_its_worktree_too():
    walk = _qa_repairing()
    _main_mends(walk)

    walk.advance("repair")

    instance_advance, product_advance = [
        call for call in walk.processes.calls if call["argv"][:2] == _ADVANCE[:2]]
    assert (instance_advance["argv"], instance_advance["cwd"]) == (_ADVANCE, WORKTREE)
    product_worktree = f"{PRODUCT}/.worktrees/{KEY}"
    assert product_advance["argv"] == _ADVANCE[:3] + [product_worktree] + _ADVANCE[4:]
    assert product_advance["cwd"] == product_worktree


def test_a_repair_report_with_no_verdict_line_halts_saying_so():
    walk = _qa_repairing()
    walk.files.write_text(_NEW_REPORT, "# report with no verdict line\n")

    walk.advance("repair")

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-main-red — dependency-repair declared no verdict: "
        f"{_NEW_REPORT}")


def test_a_state_without_the_repair_fields_still_loads():
    saved_state = _qa_repairing().state
    for name in ("repairs", "repair_reports_before"):
        assert name in saved_state
        del saved_state[name]

    loaded = cd.WalkState.from_json(saved_state)

    assert loaded.repairs == 0
    assert loaded.repair_reports_before == []


def test_a_card_with_an_empty_product_path_has_no_nfdr():
    """An empty value is no product, not the instance root's own `docs/`."""
    files = {CARD: _card_with_product_path(""), f"{INSTANCE}/docs/nfdr.md": "nfdr"}

    assert reader(files).has_nfdr(layout()) is False


def test_one_merged_report_among_several_new_ones_does_not_hide_one_that_is_not():
    """Which of two new reports is the run's own is not decided by their names' order."""
    walk = _qa_repairing()
    unmerged = f"{REPAIR_DIR}/2026-10-24_dependency-repair_report.md"
    walk.files.write_text(unmerged, "Repair: unmerged\n")
    walk.files.write_text(f"{REPAIR_DIR}/2026-10-24_dependency-repair-2_report.md",
                          "Repair: merged\n")

    walk.advance("repair")

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-main-red — dependency-repair unmerged: {unmerged}")


@pytest.mark.parametrize("provider, surface", [
    ("claude", "Claude Code"),
    ("codex", "Codex"),
    ("gemini", "Gemini"),
    # `hf` and `ollama` are Claude Code aimed at another endpoint (`agent_run.py` `HfAdapter`,
    # `OllamaAdapter`), so Claude Code is what runs there.
    ("hf", "Claude Code"),
    ("ollama", "Claude Code"),
])
def test_a_merged_repair_advances_on_every_provider_the_file_accepts(provider, surface):
    """CP-863 holds whichever provider the repair ran on: every provider the provider file
    accepts takes `main`'s advance, with the surface that provider runs as."""
    walk = _qa_repairing()
    walk.provider_port.text = edited_text({"steps.code-integrity": provider})
    _main_mends(walk)

    walk.advance("repair")

    advances = [call["argv"] for call in walk.processes.calls
                if call["argv"][:2] == _ADVANCE[:2]]
    assert advances[0] == _ADVANCE[:-1] + [surface]
    assert [argv[-1] for argv in advances] == [surface, surface]
    assert walk.state["ended"] is None


def test_a_merged_repair_takes_mains_advance_and_asks_the_verdict_again_with_no_second_qa_launch():
    walk = _qa_repairing()
    _main_mends(walk)

    walk.advance("repair")

    advances = [call for call in walk.processes.calls if call["argv"][:2] == _ADVANCE[:2]]
    assert len(advances) == 2
    assert _qa_launches(walk) == 1
    assert "repair merged — asking red-behaviour's verdict again" in walk.state["history"]
    assert "red-behaviour landed" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-design"
    assert walk.state["ended"] is None
