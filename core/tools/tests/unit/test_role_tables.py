"""Layer 1 — what the actor -> Role and merge-authorizer tables admit, and what they leave out.

Tests of `core/tools/kensai/domain/commit_builder/role_tables.py`. A table's meaning is in what it
omits, so these tests pin the omissions as well as the rows: an intentional absence has no line to
read and is otherwise indistinguishable from an oversight.
"""

from __future__ import annotations

import pytest

from kensai.domain.commit_builder import message_format, role_tables

CO_AUTHORED_BY = "Claude Sonnet 5 <noreply@anthropic.com>"


# ── every row of each table ─────────────────────────────────────────────────
#
# The parametrized tests below read their cases from the tables themselves, so a row dropped,
# added or respelled takes its own case with it and they stay green. These three do not.

def test_agent_role_holds_exactly_its_rows():
    assert role_tables.AGENT_ROLE == {
        "cpo": "CPO",
        "cto": "CTO",
        "cdo": "CDO",
        "product-owner": "Product Owner",
        "architect": "Architect",
        "tech-lead": "Tech Lead",
        "developer": "Developer",
        "senior-engineer": "Senior Engineer",
        "content-manager": "Content Manager",
        "content-editor": "Content Editor",
        "qa": "QA",
        "pm": "PM",
        "principal-pm": "Principal PM",
        "principal-architect": "Principal Architect",
        "scrum-master": "Scrum Master",
        "kensaiapp-auditor": "KensaiApp Auditor",
        "kaizen-fix-author": "Kaizen Fix Author",
        "kaizen-fixer": "Kaizen Fixer",
    }


def test_merge_authorizer_holds_exactly_its_rows():
    assert role_tables.MERGE_AUTHORIZER == {"pm": "PM", "senior-engineer": "Senior Engineer"}


def test_the_interactive_axis_admits_product_alone():
    assert role_tables.INTERACTIVE_MERGE_AUTHORIZERS == {"Product"}


# ── actor -> Role derivation via AGENT_ROLE ─────────────────────────────────

@pytest.mark.parametrize("actor,role", role_tables.AGENT_ROLE.items())
def test_role_derived_from_actor_via_agent_role(actor, role):
    message = message_format.build_message(
        "commit",
        subject="work",
        actor=actor,
        directional="Shukuba: proto — progress: x",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert f"Role: {role}" in message


# ── merge authorizer derived from the merge actor via MERGE_AUTHORIZER ──────

@pytest.mark.parametrize("actor,authorizer", role_tables.MERGE_AUTHORIZER.items())
def test_merge_authorizer_derived_from_actor(actor, authorizer):
    message = message_format.build_message(
        "merge",
        actor=actor,
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="/development <key> (PoC: green suite)",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert f"Merge-Authorized: {authorizer} — /development <key> (PoC: green suite)" in message


def test_an_interactive_merge_may_be_authorized_by_product():
    # The merge path had no equivalent of the commit path's `--role`: a merge the owner directed
    # could only be recorded by borrowing an actor that did not do the authorizing. Doctrine already
    # named the value — commit_format.md: "a future interactive, human-gated merge would derive
    # Merge-Authorized: Product".
    message = message_format.build_message(
        "merge",
        authorizer="Product",
        branch="feature",
        target_branch="main",
        description="thing",
        branch_commits=["abc1234 do the thing"],
        merge_context="owner-directed",
        surface="Claude Code",
        co_authored_by=CO_AUTHORED_BY,
    )
    assert "Merge-Authorized: Product — owner-directed" in message


def test_the_interactive_authorizer_is_a_closed_set_not_a_free_string():
    # `--role` on the commit path is verbatim and unvalidated, and that is fine there. Here it is not:
    # MERGE_AUTHORIZER's entire value is being a closed, deliberately narrow list, and an unchecked
    # verbatim flag would dissolve that in one argument — any caller could write anything.
    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "merge",
            authorizer="Supreme Overlord",
            branch="feature",
            target_branch="main",
            description="thing",
            branch_commits=[],
            merge_context="ctx",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_product_is_on_the_interactive_axis_not_the_actor_axis():
    # Why `Product` is not simply a MERGE_AUTHORIZER row: that table is keyed by subagent agent_type
    # and its rows must be spelled as that actor's own Role. There is no `product` agent. Putting it
    # there would break the strict-subset property below, which is the thing carrying the policy.
    assert "Product" in role_tables.INTERACTIVE_MERGE_AUTHORIZERS
    assert "product" not in role_tables.MERGE_AUTHORIZER
    assert "product" not in role_tables.AGENT_ROLE


def test_merge_authorizer_is_narrower_than_agent_role():
    # The table's meaning is in what it omits, and an omission has no line to read — without this
    # test, a deliberate exclusion is indistinguishable from someone forgetting a row, and the next
    # person to hit `UnknownActorError` "fixes" it by adding the actor.
    #
    # Every merge authorizer must also be a valid commit actor (one vocabulary, no second spelling),
    # but the reverse must NOT hold: the set of identities that may authorize a merge to main is
    # deliberately smaller than the set that may author a commit.
    assert set(role_tables.MERGE_AUTHORIZER) < set(role_tables.AGENT_ROLE), (
        "MERGE_AUTHORIZER must be a strict subset of AGENT_ROLE — if it grew to match, the table "
        "stopped expressing a policy and became duplication"
    )
    for actor, authorizer in role_tables.MERGE_AUTHORIZER.items():
        assert role_tables.AGENT_ROLE[actor] == authorizer, (
            f"{actor!r} spells its authorizer differently from its Role — one identity, one name"
        )


def test_cdo_is_a_commit_actor_but_not_a_merge_authorizer():
    # The CDO is an executive-tier originator — it authors the UXD and the design language, so it
    # commits under its own Role the way CPO and CTO do. It does not merge: merging to main is
    # `tobiishi-seal`'s terminal step, run as `pm`. Pinned explicitly because the parametrized
    # AGENT_ROLE test would pass for any spelling of the value, and because the exclusion from
    # MERGE_AUTHORIZER is a policy an omission cannot state on its own.
    assert role_tables.AGENT_ROLE["cdo"] == "CDO"
    assert "cdo" not in role_tables.MERGE_AUTHORIZER


def test_content_manager_commit_standing():
    # A delivery-tier originator: it owns the product's words and authors CONTENT.md, so it commits
    # under its own Role. It does not merge — merging to main is `tobiishi-seal`'s terminal step, run
    # as `pm`. Pinned explicitly for the same two reasons as the CDO above, plus one of its own: the
    # key is the agent's `name:`, which is hyphenated, while this role's loader filenames are
    # underscored. A key spelled `content_manager` here would look right and raise at the commit step.
    assert role_tables.AGENT_ROLE["content-manager"] == "Content Manager"
    assert "content-manager" not in role_tables.MERGE_AUTHORIZER


def test_content_editor_commit_standing():
    # A delivery-tier originator: it writes the text one change publishes, so it commits under its
    # own Role. It may author a commit and may not authorize a merge — merging to main is
    # `tobiishi-seal`'s terminal step, run as `pm`. Pinned explicitly because the parametrized
    # AGENT_ROLE test would pass for any spelling of the value. The key is the agent's hyphenated
    # `name:`, while this role's loader filenames are underscored; a key spelled `content_editor`
    # would look right and raise at the commit step.
    assert role_tables.AGENT_ROLE["content-editor"] == "Content Editor"
    assert "content-editor" not in role_tables.MERGE_AUTHORIZER


def test_a_content_editor_merge_refuses_to_build():
    # The refusal itself, not only the table's omission: a merge built as `content-editor` must
    # raise before any message exists. The membership test above would stay green if the merge path
    # ever fell back to AGENT_ROLE for an actor it cannot find.
    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "merge",
            actor="content-editor",
            branch="feature",
            target_branch="main",
            description="thing",
            branch_commits=["abc1234 do the thing"],
            merge_context="ctx",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_qa_is_a_commit_actor_but_not_a_merge_authorizer():
    # Pinned explicitly because the parametrized AGENT_ROLE test would pass for any spelling of the
    # value, and the exclusion from MERGE_AUTHORIZER is a policy an omission cannot state on its own.
    assert role_tables.AGENT_ROLE["qa"] == "QA"
    assert "qa" not in role_tables.MERGE_AUTHORIZER


def test_scrum_master_is_a_commit_actor_but_not_a_merge_authorizer():
    # A delivery-tier process seat, so it commits under its own Role like the CDO and Content
    # Manager above. It does not merge —
    # merging to main is `tobiishi-seal`'s terminal step, run as `pm`. Pinned explicitly for the
    # same two reasons as those two: the parametrized AGENT_ROLE test would pass for any spelling
    # of the value, and the exclusion from MERGE_AUTHORIZER is a policy an omission cannot state
    # on its own. The key is the agent's hyphenated `name:` ("scrum-master"), while this role's
    # loader filenames are underscored ("scrum_master_global.md").
    assert role_tables.AGENT_ROLE["scrum-master"] == "Scrum Master"
    assert "scrum-master" not in role_tables.MERGE_AUTHORIZER


def test_a_scrum_master_merge_refuses_to_build():
    # The refusal itself, not only the table's omission: a merge built as `scrum-master` must raise
    # before any message exists. The membership test above would stay green if the merge path ever
    # fell back to AGENT_ROLE for an actor it cannot find.
    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "merge",
            actor="scrum-master",
            branch="feature",
            target_branch="main",
            description="thing",
            branch_commits=["abc1234 do the thing"],
            merge_context="ctx",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_a_developer_may_not_authorize_a_merge():
    # The specific exclusion the table exists to state: a developer does not merge its own branch.
    # The senior-engineer runs development-code-integrity over it and merges on that pass. If this
    # test ever fails because `developer` was added, the worker/reviewer split has been dissolved in
    # a one-line data change — which is exactly how it would happen.
    assert "developer" in role_tables.AGENT_ROLE, "developer must remain a valid commit actor"
    assert "developer" not in role_tables.MERGE_AUTHORIZER

    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "merge",
            actor="developer",
            branch="feature",
            target_branch="main",
            description="thing",
            branch_commits=["abc1234 do the thing"],
            merge_context="ctx",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )


def test_unknown_merge_actor_refuses_to_build():
    with pytest.raises(message_format.UnknownActorError):
        message_format.build_message(
            "merge",
            actor="architect",  # a valid commit actor, but no merge authorizer
            branch="feature",
            target_branch="main",
            description="thing",
            branch_commits=["abc1234 do the thing"],
            merge_context="manual",
            surface="Claude Code",
            co_authored_by=CO_AUTHORED_BY,
        )
