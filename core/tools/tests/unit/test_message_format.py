"""Layer 1 — the wording of the commit, merge and advance messages.

Characterization tests for `core/tools/kensai/domain/commit_builder/message_format.py` — pin
*today's* canonical commit/merge format and the `AGENT_ROLE` actor->Role mapping through the new
construction path. Nothing new is asserted here; these tests exist so the
builder's output is proven equal to the hand-authored format it replaces
(`core/doctrine/governance/commit_format.md`, `.claude/skills/_shared/merge-format.md`),
not just plausible. The commit format's prose single source is
`core/doctrine/governance/commit_format.md`; the merge format has no separate
prose file — `message_format.py` is its single source (the former
`.claude/skills/_shared/merge-format.md` retired 2026-07-08).

Tests exercise the module by importing its assembly function directly. The retired
inject-and-block hook
(`.claude/hooks/enforce_commit_role.py`) that a builder-completed commit
used to be proven against is gone — that same assertion ("a builder-made
commit passes enforcement") now lives in
`core/tools/tests/integration/test_verify_commit_msg.py::test_passes_builder_made_commit`,
against the git-layer `commit-msg` checker that replaced it.
"""

from __future__ import annotations

import pytest

from kensai.domain.commit_builder import message_format

CO_AUTHORED_BY = "Claude Sonnet 5 <noreply@anthropic.com>"


def test_role_derived_without_hook_payload():
    # No agent_type / hook payload anywhere in this call — the explicit actor
    # argument alone drives the derivation (the request's crux).
    message = message_format.build_message(
        "commit",
        subject="work",
        actor="tech-lead",
        directional="Shukuba: proto — progress: x",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Role: Tech Lead" in message


def test_unknown_actor_refuses_to_build():
    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "commit",
            subject="work",
            actor="some-future-agent",
            directional="Shukuba: proto — progress: x",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


# ── every refusal, in its own words ─────────────────────────────────────────

_REFUSED_FIELDS = {
    "commit": {"subject": "work", "directional": "Shukuba: proto — progress: x"},
    "merge": {
        "branch": "feature", "target_branch": "main", "description": "thing",
        "merge_context": "manual",
    },
    "advance": {"branch": "feature", "from_ref": "main", "taken_sha": "a" * 40},
}


@pytest.mark.parametrize(
    "operation,identity,words",
    (
        (
            "commit", {"actor": "zzz"},
            "unknown actor 'zzz' has no AGENT_ROLE mapping — refusing to build a commit with no "
            "derivable Role:",
        ),
        (
            "merge", {"actor": "developer"},
            "unknown merge actor 'developer' has no MERGE_AUTHORIZER mapping — refusing to build "
            "a merge with no derivable Merge-Authorized:",
        ),
        (
            "merge", {"authorizer": "Whoever"},
            "unknown merge authorizer 'Whoever' — an interactive merge may claim only "
            "['Product']. Refusing to build a merge whose authorizer is a string nobody "
            "sanctioned.",
        ),
        (
            "advance", {"actor": "zzz"},
            "unknown actor 'zzz' has no AGENT_ROLE mapping — refusing to build an advance with "
            "no derivable Merge-Authorized:",
        ),
        (
            "advance", {"authorizer": "Whoever"},
            "unknown advance authorizer 'Whoever' — an interactive advance may claim only "
            "['Product']. Refusing to build an advance whose authorizer is a string nobody "
            "sanctioned.",
        ),
    ),
    ids=("commit-actor", "merge-actor", "merge-authorizer", "advance-actor", "advance-authorizer"),
)
def test_an_identity_no_table_admits_is_refused_in_words(operation, identity, words):
    # The command prints these words as they are, so a caller reads what to fix from them alone.
    with pytest.raises(message_format.UnknownActorError) as refused:
        message_format.build_message(
            operation, surface="Claude Code", **identity, **_REFUSED_FIELDS[operation]
        )
    assert str(refused.value) == words


def test_an_unknown_operation_is_refused_in_words():
    with pytest.raises(ValueError) as refused:
        message_format.build_message("rebase", surface="Claude Code")
    assert str(refused.value) == "unknown op 'rebase' — expected 'commit', 'merge', or 'advance'"


# ── interactive --role: Role: supplied verbatim, no actor derivation ────────

def test_role_used_verbatim_when_given():
    # An interactive caller (shukuba-park) has no subagent identity — it
    # passes its posture Role: directly. "Product" is not an AGENT_ROLE value
    # (that map has "Product Owner"), so this also proves the value bypasses
    # derivation entirely rather than being mapped.
    message = message_format.build_message(
        "commit",
        subject="retire: shukuba/thing → trail/",
        role="Product",
        directional="Shukuba: thing — progress: reached, retired to trail",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Role: Product" in message


# ── merge block replaces Role:/directional with Merge-Authorized: ──────────

def test_merge_block_replaces_role_and_directional_with_merge_authorized():
    message = message_format.build_message(
        "merge",
        actor="pm",
        branch="2026-07-07_commit-builder",
        target_branch="main",
        description="build the one commit builder",
        branch_commits=["abc1234 developer: task 1", "def5678 developer: task 2"],
        merge_context="/development 2026-07-07_commit-builder (PoC: green suite)",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert message.startswith(
        "merge: 2026-07-07_commit-builder → main — build the one commit builder"
    )
    assert "-> abc1234 developer: task 1" in message
    assert "-> def5678 developer: task 2" in message
    # The `pm` merge actor derives `Merge-Authorized: PM` (automated seal, no
    # human gate); the caller-supplied context follows the ` — ` separator.
    assert (
        "Merge-Authorized: PM — /development 2026-07-07_commit-builder (PoC: green suite)"
        in message
    )
    assert "Role:" not in message
    assert "Shukuba:" not in message
    assert "Michi:" not in message


# ── canonical commit trailer order ──────────────────────────────────────────

def test_commit_trailers_in_canonical_order():
    message = message_format.build_message(
        "commit",
        subject="developer: task 1 — the builder",
        body="Implements the one executable.",
        actor="developer",
        directional="Shukuba: commit-builder — progress: builds it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: commit-builder — progress: builds it",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


# ── Claude-Session: — the conversation that produced the commit ────────────
# The neighbour of Co-Authored-By:, which names the model where this names the
# session. Optional on both ops, and — unlike the three *-Version: trailers —
# present on `merge` too: a merge is made in a session exactly as a commit is,
# and the authorizer is a role rather than a reason to drop the link.

SESSION_URL = "https://claude.ai/code/session_01LprRdLTUV4ymkZdjQDuNer"


def test_claude_session_sits_directly_after_co_authored_by():
    message = message_format.build_message(
        "commit",
        subject="developer: task 1 — the builder",
        body="Implements the one executable.",
        actor="developer",
        directional="Shukuba: commit-builder — progress: builds it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        claude_session=SESSION_URL,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: commit-builder — progress: builds it",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
        f"Claude-Session: {SESSION_URL}",
    ]


def test_claude_session_precedes_the_provenance_lines():
    # Which model and which conversation belong together; what machinery ran
    # is the next question, not an interruption of this one.
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Michi: sharpen-by-living — serves: it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        claude_session=SESSION_URL,
        skill_version="a-skill@1.0.0 " + "d" * 40,
        prompt_version="a_prompt@1.0.0 " + "e" * 40,
    )
    lines = message.split("\n\n")[-1].splitlines()
    assert lines.index(f"Claude-Session: {SESSION_URL}") < lines.index(
        "Skill-Version: a-skill@1.0.0 " + "d" * 40
    )


def test_no_claude_session_line_when_none():
    # A run with no session URL to give does not invent one, and the absence
    # is a clean omission rather than an empty trailer.
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Michi: sharpen-by-living — serves: it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Claude-Session:" not in message


# ── Reasoning-Effort: — resolved runtime attribution ───────────────────────

@pytest.mark.parametrize("effort", ("low", "medium", "high", "xhigh", "max"))
def test_commit_places_each_reasoning_effort_in_canonical_order(effort):
    message = message_format.build_message(
        "commit", subject="s", actor="developer",
        directional="Shukuba: proto — progress: x", surface="Codex",
        co_authored_by="gpt-5.6-terra <noreply@openai.com>",
        reasoning_effort=effort, claude_session=SESSION_URL,
        skill_version="skill@1.0.0 " + "a" * 40,
    )

    assert message.split("\n\n")[-1].splitlines() == [
        "Shukuba: proto — progress: x",
        "Role: Developer",
        "Surface: Codex",
        "Co-Authored-By: gpt-5.6-terra <noreply@openai.com>",
        f"Reasoning-Effort: {effort}",
        f"Claude-Session: {SESSION_URL}",
        "Skill-Version: skill@1.0.0 " + "a" * 40,
    ]


def test_merge_places_reasoning_effort_without_commit_provenance():
    message = message_format.build_message(
        "merge", actor="pm", branch="topic", target_branch="main", description="d",
        merge_context="ctx", surface="Codex",
        co_authored_by="gpt-5.6-sol <noreply@openai.com>",
        reasoning_effort="medium", claude_session=SESSION_URL,
        skill_version="ignored@1.0.0 " + "a" * 40,
    )

    assert message.split("\n\n")[-1].splitlines() == [
        "Merge-Authorized: PM — ctx",
        "Surface: Codex",
        "Co-Authored-By: gpt-5.6-sol <noreply@openai.com>",
        "Reasoning-Effort: medium",
        f"Claude-Session: {SESSION_URL}",
    ]


def test_advance_places_reasoning_effort_after_surface_without_a_co_author():
    message = message_format.build_message(
        "advance", actor="developer", from_ref="main", branch="topic",
        taken_sha="a" * 40, surface="Codex", reasoning_effort="high",
    )

    assert message.split("\n\n")[-1].splitlines() == [
        f"Merge-Authorized: Developer — takes main at {'a' * 40}",
        "Surface: Codex",
        "Reasoning-Effort: high",
    ]


def test_absent_reasoning_effort_preserves_each_pre_change_message():
    commit = message_format.build_message(
        "commit", subject="s", actor="developer", directional="Shukuba: proto — progress: x",
        surface="Codex", co_authored_by="gpt-5.6-terra <noreply@openai.com>",
    )
    merge = message_format.build_message(
        "merge", actor="pm", branch="topic", target_branch="main", description="d",
        merge_context="ctx", surface="Codex",
    )
    advance = message_format.build_message(
        "advance", actor="developer", from_ref="main", branch="topic",
        taken_sha="a" * 40, surface="Codex",
    )

    assert commit == (
        "s\n\n"
        "Shukuba: proto — progress: x\n"
        "Role: Developer\n"
        "Surface: Codex\n"
        "Co-Authored-By: gpt-5.6-terra <noreply@openai.com>"
    )
    assert merge == (
        "merge: topic → main — d\n\n"
        "Merge-Authorized: PM — ctx\n"
        "Surface: Codex"
    )
    assert advance == (
        "merge: main → topic — take main's advance\n\n"
        f"Merge-Authorized: Developer — takes main at {'a' * 40}\n"
        "Surface: Codex"
    )


def test_reasoning_effort_preserves_existing_trailer_values_and_relative_order():
    message = message_format.build_message(
        "commit", subject="s", actor="developer", directional="Shukuba: proto — progress: x",
        surface="Codex", co_authored_by="gpt-5.6-terra <noreply@openai.com>",
        reasoning_effort="low", claude_session=SESSION_URL,
        workflow_version="workflow@1.0.0 " + "b" * 40,
    )
    lines = message.split("\n\n")[-1].splitlines()

    assert lines == [
        "Shukuba: proto — progress: x",
        "Role: Developer",
        "Surface: Codex",
        "Co-Authored-By: gpt-5.6-terra <noreply@openai.com>",
        "Reasoning-Effort: low",
        f"Claude-Session: {SESSION_URL}",
        "Workflow-Version: workflow@1.0.0 " + "b" * 40,
    ]


# --- a committer with no model behind it ----------------------------------
#
# Every caller until now was an AI session, so `Co-Authored-By:` always had a
# real value and the flag was required. `core/tools/kensai/entrypoints/product-skeleton/` is
# the first committer that runs no model at all — a deterministic copier the
# owner invokes, whose header states "No `claude`, no `--agent`, no
# `--permission-mode`, no prompt". It has no model to name, and naming one
# would put a model's signature on bytes it never saw.
#
# Doctrine already allows the absence: `commit_format.md` § Role and its
# trailer block make `Role:` and `Surface:` the enforced set, and
# `verify_commit_msg.py` presence-checks exactly those two. Only this
# builder's CLI insisted. So the line becomes omittable, and its absence
# positively means no model authored the commit. The owner's call, 2026-09-03.


def test_no_co_authored_by_line_when_none():
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Finish-line: example-product — progress: it",
        surface="product-skeleton",
    )
    assert "Co-Authored-By:" not in message


def test_a_model_less_commit_still_carries_the_two_enforced_trailers():
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Finish-line: example-product — progress: it",
        surface="product-skeleton",
    )
    assert message.split("\n\n")[-1].splitlines() == [
        "Finish-line: example-product — progress: it",
        "Role: Product",
        "Surface: product-skeleton",
    ]


def test_a_model_less_merge_omits_the_line_too():
    message = message_format.build_message(
        "merge",
        actor="pm",
        branch="b",
        target_branch="main",
        description="d",
        merge_context="ctx",
        surface="product-skeleton",
    )
    assert "Co-Authored-By:" not in message
    assert "Surface: product-skeleton" in message


def test_claude_session_still_places_correctly_with_no_co_author():
    """The session line is defined as sitting directly after `Co-Authored-By:`.
    With no such line it follows `Surface:` — placement degrades, the trailer
    does not go missing."""
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Finish-line: example-product — progress: it",
        surface="product-skeleton",
        claude_session=SESSION_URL,
    )
    assert message.split("\n\n")[-1].splitlines() == [
        "Finish-line: example-product — progress: it",
        "Role: Product",
        "Surface: product-skeleton",
        f"Claude-Session: {SESSION_URL}",
    ]


def test_an_explicit_co_authored_by_is_still_placed(tmp_path):
    """The omission is an option, not a removal — every existing caller keeps
    the line exactly where it was."""
    message = message_format.build_message(
        "commit",
        subject="s",
        body="b",
        role="Product",
        directional="Finish-line: example-product — progress: it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert f"Co-Authored-By: {CO_AUTHORED_BY}" in message


def test_merge_carries_claude_session():
    # The one place this differs from Skill-Version: and its siblings, which
    # the merge path ignores outright.
    message = message_format.build_message(
        "merge",
        actor="pm",
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="manual",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        claude_session=SESSION_URL,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines()[-1] == f"Claude-Session: {SESSION_URL}"


# ── Skill-Version: provenance trailer — placement only (build_message stays
#    pure; it positions the finished value, it does not resolve it) ─────────

def test_skill_version_line_present_and_last():
    message = message_format.build_message(
        "commit",
        subject="developer: task 1 — the builder",
        body="Implements the one executable.",
        actor="developer",
        directional="Shukuba: commit-builder — progress: builds it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        skill_version="development-design@1.8.0 " + "a" * 40,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: commit-builder — progress: builds it",
        "Role: Developer",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
        "Skill-Version: development-design@1.8.0 " + "a" * 40,
    ]


def test_no_skill_version_line_when_none():
    # Both the explicit None and the omitted-parameter default land here.
    for kwargs in ({"skill_version": None}, {}):
        message = message_format.build_message(
            "commit",
            subject="work",
            actor="developer",
            directional="Shukuba: proto — progress: x",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
            **kwargs,
        )
        assert "Skill-Version:" not in message


def test_merge_ignores_skill_version():
    message = message_format.build_message(
        "merge",
        actor="pm",
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="manual",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        skill_version="anything@1.0.0 " + "b" * 40,
    )
    assert "Skill-Version:" not in message


# ── Prompt-Version: provenance trailer — placement only ────────────────────
# The sibling of Skill-Version:, for output produced by a prompt a session
# read directly. Same pure/impure split: build_message positions a finished
# value it does not resolve. The two are independent facts — which skill ran,
# which prompt ran — so both may appear, either may appear alone, and neither
# implies the other. Prompt-Version: is last when present.

def test_prompt_version_line_present_and_last():
    message = message_format.build_message(
        "commit",
        subject="cto: the instance states its domain doctrine",
        body="Read the prompt, wrote the file.",
        role="CTO",
        directional="Shukuba: doctrine — progress: states it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        prompt_version="cto_create_domain_doctrine@1.0.0 " + "c" * 40,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: doctrine — progress: states it",
        "Role: CTO",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
        "Prompt-Version: cto_create_domain_doctrine@1.0.0 " + "c" * 40,
    ]


def test_both_provenance_lines_appear_skill_then_prompt():
    # A thin skill over a fat prompt records both, in a fixed order: the
    # skill line first (it kept the position it has always had), the prompt
    # line last. Order is a fact of build_message's explicit sequence.
    message = message_format.build_message(
        "commit",
        subject="cpo: draft the PRD",
        actor="cpo",
        directional="Finish-line: thing — progress: drafts it",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        skill_version="product-prd@4.11.0 " + "a" * 40,
        prompt_version="cpo_create_prd@2.5.0 " + "c" * 40,
    )
    assert message.split("\n\n")[-1].splitlines()[-2:] == [
        "Skill-Version: product-prd@4.11.0 " + "a" * 40,
        "Prompt-Version: cpo_create_prd@2.5.0 " + "c" * 40,
    ]


def test_no_prompt_version_line_when_none():
    # Both the explicit None and the omitted-parameter default land here.
    for kwargs in ({"prompt_version": None}, {}):
        message = message_format.build_message(
            "commit",
            subject="work",
            actor="developer",
            directional="Shukuba: proto — progress: x",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
            **kwargs,
        )
        assert "Prompt-Version:" not in message


def test_merge_ignores_prompt_version():
    # Same reason the merge path ignores Skill-Version: — a merge is authored
    # by the merge authorizer, not by a producing artifact.
    message = message_format.build_message(
        "merge",
        actor="pm",
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="manual",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        prompt_version="anything@1.0.0 " + "c" * 40,
    )
    assert "Prompt-Version:" not in message


def test_workflow_version_line_present_and_last():
    message = message_format.build_message(
        "commit",
        subject="the conversation produced a design",
        body="A workflow held the loop.",
        role="CTO",
        directional="Shukuba: s — progress: p",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        workflow_version="sdd-conversation@1.0.0 " + "d" * 40,
    )
    trailer_block = message.split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: s — progress: p",
        "Role: CTO",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
        "Workflow-Version: sdd-conversation@1.0.0 " + "d" * 40,
    ]


def test_all_three_provenance_lines_appear_in_order():
    # Three independent facts — which skill ran, which prompt it followed,
    # which workflow drove it — and a capability can genuinely have all three.
    # The order is build_message's explicit sequence, not an accident.
    message = message_format.build_message(
        "commit",
        subject="cto: a turn in the conversation",
        body="Skill, prompt and workflow all ran.",
        actor="cto",
        directional="Shukuba: s — progress: p",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
        skill_version="product-sdd@2.0.0 " + "a" * 40,
        prompt_version="sdd_conversation@1.3.0 " + "b" * 40,
        workflow_version="sdd-conversation@1.0.0 " + "c" * 40,
    )
    trailers = message.split("\n\n")[-1].splitlines()
    assert trailers[-3].startswith("Skill-Version: ")
    assert trailers[-2].startswith("Prompt-Version: ")
    assert trailers[-1].startswith("Workflow-Version: ")


def test_no_workflow_version_line_when_none():
    message = message_format.build_message(
        "commit",
        subject="a hand-authored commit",
        body="No workflow drove this.",
        role="PM",
        directional="Finish-line: p — progress: x",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Workflow-Version:" not in message


def test_merge_ignores_workflow_version():
    # A merge is authored by its authorizer, never by a producing component.
    message = message_format.build_message(
        "merge",
        branch="b", target_branch="main", description="d",
        authorizer="Product", merge_context="ctx",
        surface="Claude Code", co_authored_by=CO_AUTHORED_BY,
        workflow_version="sdd-conversation@1.0.0 " + "d" * 40,
    )
    assert "Workflow-Version:" not in message


def test_merge_refuses_a_blank_branch_commit_entry():
    """A blank entry is refused, not dropped, so the caller's bug is visible.

    `ea557199` on `main` carries a body that is one `-> ` and nothing else. The
    caller built its list with the bash-only `mapfile`, which under zsh leaves the
    array unset, and `"${ARR[@]}"` on an unset array expands to a single empty
    string rather than to no arguments — so the builder received `[""]`.

    Dropping it silently would have produced a merge with no commit list and no
    signal, from a caller that believed it passed eleven. The visible `-> ` is what
    exposed the defect; refusing keeps that visibility and moves it earlier.
    """
    with pytest.raises(ValueError, match="branch_commits"):
        message_format.build_message(
            "merge",
            actor="pm",
            branch="2026-07-07_commit-builder",
            target_branch="main",
            description="build the one commit builder",
            branch_commits=[""],
            merge_context="/development 2026-07-07_commit-builder (PoC: green suite)",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_merge_refuses_a_whitespace_only_branch_commit_entry():
    with pytest.raises(ValueError, match="branch_commits"):
        message_format.build_message(
            "merge",
            actor="pm",
            branch="2026-07-07_commit-builder",
            target_branch="main",
            description="build the one commit builder",
            branch_commits=["abc1234 developer: task 1", "   "],
            merge_context="/development 2026-07-07_commit-builder (PoC: green suite)",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_merge_with_no_branch_commits_still_has_an_empty_body():
    """The empty-*list* path was always correct; the fix must not disturb it."""
    for empty in (None, []):
        message = message_format.build_message(
            "merge",
            actor="pm",
            branch="2026-07-07_commit-builder",
            target_branch="main",
            description="build the one commit builder",
            branch_commits=empty,
            merge_context="/development 2026-07-07_commit-builder (PoC: green suite)",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )
        assert "->" not in message
        assert "Merge-Authorized: PM" in message


# ── one code path serves both ops ───────────────────────────────────────────

def test_one_code_path_serves_commit_and_merge():
    commit_message = message_format.build_message(
        "commit",
        subject="work",
        actor="developer",
        directional="Shukuba: proto — progress: x",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    merge_message = message_format.build_message(
        "merge",
        actor="pm",
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="manual",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Role: Developer" in commit_message
    assert "Merge-Authorized: PM — manual" in merge_message
    # Guard against a future fork into two separate builder functions — the
    # Complex-task hint requires one entry point, op-parameterized, not two.
    assert not hasattr(message_format, "build_commit_message")
    assert not hasattr(message_format, "build_merge_message")
