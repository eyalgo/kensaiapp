"""message_format.py — the one place that words a commit, a merge and an advance.

One code path serves both `git commit` and `git merge --no-ff` — the merge
path additionally emits `Merge-Authorized:` in place of the directional
trailer and `Role:`.

Canonical formats this executable constructs. The commit format's prose
single source stays `core/doctrine/governance/commit_format.md` (this module
is its executable source, not a second definition). The merge format has no
separate prose file — it lives here, in this module, as its single source
(the former `.claude/skills/_shared/merge-format.md` retired 2026-07-08):

  commit:
    <subject>

    <body>

    Shukuba: <...>  |  Michi: <...>   <- topmost, exactly one, caller-supplied
    Role: <derived from --actor via AGENT_ROLE>
    Surface: <...>
    Co-Authored-By: <...>  <- optional; omitted when no model authored the
                             commit (a deterministic launcher).
                             `kensai/entrypoints/commit_builder/__init__.py` says why.
    Reasoning-Effort: <the level, from --reasoning-effort; optional>
    Claude-Session: <the session URL, from --claude-session; optional>
    Skill-Version: <supplied by explicit --skill only; optional, omitted
                     when no --skill is passed or the named skill's source
                     can't be resolved>
    Prompt-Version: <the same, for --prompt: which prompt a session read to
                     produce this output. Independent of Skill-Version: —
                     both may appear, either may appear alone>
    Workflow-Version: <the same, for --workflow: which saved Workflow script
                     drove the run. The third independent fact; any subset of
                     the three may appear>

  merge (replaces Role: / the directional trailer with Merge-Authorized:):
    merge: <branch> → <target-branch> — <description>

    -> <each branch commit, one per line>

    Merge-Authorized: <...>
    Surface: <...>
    Co-Authored-By: <...>  <- optional, as above
    Reasoning-Effort: <the level, from --reasoning-effort; optional>
    Claude-Session: <the session URL, from --claude-session; optional>

  advance (a branch taking a named ref's advance — a `--no-ff` merge whose
  authorizer comes from any commit actor, since it lands nothing on `main`;
  same Role:-less shape as merge, and carries no body):
    merge: <ref> → <branch> — take <ref>'s advance

    Merge-Authorized: <...> — takes <ref> at <40-hex sha>
    Surface: <...>
    Co-Authored-By: <...>  <- optional, as above
    Reasoning-Effort: <the level, from --reasoning-effort; optional>
    Claude-Session: <the session URL, from --claude-session; optional>

Two trailers are actor-derived, each from its own map in `role_tables.py`:
`Role:` on the commit path (via `AGENT_ROLE`) and the `Merge-Authorized:`
authorizer token on the merge path (via `MERGE_AUTHORIZER`) — same shape,
different table. The `advance` path emits `Merge-Authorized:` too, but derives
it from `AGENT_ROLE` directly rather than from `MERGE_AUTHORIZER`: an advance
lands nothing on `main`, so any actor that may author a commit may authorize
one — `MERGE_AUTHORIZER`'s narrower set governs `merge` alone. Every other
trailer's content is supplied by the caller,
exactly as subject/body are; the caller resolves the directional trailer, the
merge context, the `Surface:` value, and the `Co-Authored-By:` model string,
and this module places them in order.
"""

from __future__ import annotations

from typing import Literal

from kensai.domain.commit_builder.role_tables import (
    AGENT_ROLE,
    INTERACTIVE_MERGE_AUTHORIZERS,
    MERGE_AUTHORIZER,
)

Op = Literal["commit", "merge", "advance"]

USER_INVISIBLE_LABEL = "User-invisible: "


class UnknownActorError(ValueError):
    """An actor with no `AGENT_ROLE` mapping (or, on the merge path, no
    `MERGE_AUTHORIZER` mapping). The builder refuses to construct a commit or
    merge it cannot derive the trailer for, rather than emit a Role-less or
    malformed trailer block that the `commit-msg` hook would then reject."""


def _role_for(actor: str) -> str:
    """Map an actor to its doctrine `Role:` value, or refuse."""
    try:
        return AGENT_ROLE[actor]
    except KeyError:
        raise UnknownActorError(
            f"unknown actor {actor!r} has no AGENT_ROLE mapping — refusing "
            "to build a commit with no derivable Role:"
        ) from None


def _merge_authorizer_for(actor: str | None, authorizer: str | None = None) -> str:
    """Resolve the `Merge-Authorized:` token from an actor or an interactive authorizer, or refuse.

    Exactly one arrives, enforced by the CLI's mutually-exclusive group. Both paths are closed
    sets — see INTERACTIVE_MERGE_AUTHORIZERS for why the verbatim one is validated where the
    commit path's `--role` is not.
    """
    if authorizer is not None:
        if authorizer not in INTERACTIVE_MERGE_AUTHORIZERS:
            raise UnknownActorError(
                f"unknown merge authorizer {authorizer!r} — an interactive merge may claim only "
                f"{sorted(INTERACTIVE_MERGE_AUTHORIZERS)}. Refusing to build a merge whose "
                "authorizer is a string nobody sanctioned."
            )
        return authorizer
    try:
        return MERGE_AUTHORIZER[actor]  # type: ignore[index]
    except KeyError:
        raise UnknownActorError(
            f"unknown merge actor {actor!r} has no MERGE_AUTHORIZER mapping — "
            "refusing to build a merge with no derivable Merge-Authorized:"
        ) from None


def _advance_authorizer_for(actor: str | None, authorizer: str | None = None) -> str:
    """Resolve the `Merge-Authorized:` token for an `advance` from any commit actor or an
    interactive authorizer, or refuse. Exactly one arrives, enforced by the CLI's
    mutually-exclusive group.

    Unlike `_merge_authorizer_for` (the merge-**to-`main`** path, narrowed by
    `MERGE_AUTHORIZER` because that op is the highest-consequence write in the repo), an advance
    lands nothing on `main` — it is the branch's own housekeeping, taking an advance the branch
    would otherwise simply fall behind on — so any actor that may author a commit may authorize
    it: the lookup is `AGENT_ROLE` directly, never `MERGE_AUTHORIZER`. The interactive axis
    (`--authorizer`) stays the same closed set `merge` uses — `INTERACTIVE_MERGE_AUTHORIZERS` —
    because an owner-directed advance has the same no-subagent-identity shape a directed merge
    does."""
    if authorizer is not None:
        if authorizer not in INTERACTIVE_MERGE_AUTHORIZERS:
            raise UnknownActorError(
                f"unknown advance authorizer {authorizer!r} — an interactive advance may claim "
                f"only {sorted(INTERACTIVE_MERGE_AUTHORIZERS)}. Refusing to build an advance "
                "whose authorizer is a string nobody sanctioned."
            )
        return authorizer
    try:
        return AGENT_ROLE[actor]  # type: ignore[index]
    except KeyError:
        raise UnknownActorError(
            f"unknown actor {actor!r} has no AGENT_ROLE mapping — refusing to build an advance "
            "with no derivable Merge-Authorized:"
        ) from None


def _assemble(subject: str, body: str, trailers: list[str]) -> str:
    """Join subject, body, and the trailer block with canonical commit-message
    spacing. Shared by both ops — trailer order becomes a fact of this
    explicit ordered sequence, never an insertion-anchor accident."""
    trailer_block = "\n".join(trailers)
    sections = [subject]
    if body:
        sections.append(body)
    sections.append(trailer_block)
    return "\n\n".join(sections)


def _attribution_trailers(
    co_authored_by: str | None,
    reasoning_effort: str | None,
    claude_session: str | None,
) -> list[str]:
    """Give the `Co-Authored-By:`, `Reasoning-Effort:` and `Claude-Session:` lines that are
    present, in that order. All three ops place them, so this is the one step they share.

    `reasoning_effort` is an already-resolved optional runtime value, placed
    directly after `Co-Authored-By:` when present (or `Surface:` otherwise)
    on **all three ops**. This builder places it but never selects or infers it.

    `claude_session` is the URL of the Claude Code session that produced the
    commit, placed after `Reasoning-Effort:` when present (otherwise directly
    after `Co-Authored-By:`) on **all three ops** — the
    two answer neighbouring questions, which model and which conversation, and
    a merge or an advance is made in a session exactly as a commit is.
    Optional throughout: omitted, nothing is appended, and a run with no
    session URL to give is not a run that has to invent one.
    """
    trailers = []
    # A committer with no model behind it omits the line rather than
    # naming one. `Role:` and `Surface:` are the enforced set
    # (`verify_commit_msg.py`), so the absence is clean, and it
    # positively means no model authored this commit.
    if co_authored_by:
        trailers.append(f"Co-Authored-By: {co_authored_by}")
    if reasoning_effort:
        trailers.append(f"Reasoning-Effort: {reasoning_effort}")
    if claude_session:
        trailers.append(f"Claude-Session: {claude_session}")
    return trailers


def _commit_message(
    *,
    subject: str | None,
    body: str,
    actor: str | None,
    role: str | None,
    directional: str | None,
    surface: str,
    attribution: list[str],
    skill_version: str | None,
    prompt_version: str | None,
    workflow_version: str | None,
) -> str:
    """Word a commit: the directional line, `Role:` and `Surface:`, the attribution lines, then
    the producing skill's, prompt's and workflow's provenance. `Role:` is the one actor-derived
    trailer (actor -> `AGENT_ROLE`); the directional line and `Surface:` are caller-supplied —
    this function places them, it does not resolve them.

    `skill_version` is the finished `<name>@<semver> <sha>` value (or `None`), resolved
    elsewhere (`resolve_skill_version`, in `skill_version.py`, in this package) and handed in
    for placement only — this function does no file or git I/O to produce it. A truthy value is
    appended after runtime/session attribution and before any prompt or workflow provenance;
    `None` (the default, or an explicit `None`) appends nothing.

    `prompt_version` is its sibling and behaves identically — placed after `Skill-Version:`
    when truthy. Neither is appended on `merge` or `advance`: a merge (or an advance) is
    authored by its authorizer, not a producing skill, so it never carries the line. The two
    are independent: either, both, or neither may appear, and passing one says nothing about
    the other.
    """
    # Two ways in: a workflow caller passes `actor` (mapped through
    # AGENT_ROLE), an interactive caller passes its posture `role`
    # verbatim (no subagent identity to derive from). Exactly one — the
    # CLI enforces it via a required mutually-exclusive group.
    role_value = role if role is not None else _role_for(actor)  # type: ignore[arg-type]
    trailers = [
        directional,
        f"Role: {role_value}",
        f"Surface: {surface}",
        *attribution,
    ]
    if skill_version:
        trailers.append(f"Skill-Version: {skill_version}")
    if prompt_version:
        trailers.append(f"Prompt-Version: {prompt_version}")
    if workflow_version:
        trailers.append(f"Workflow-Version: {workflow_version}")
    return _assemble(subject, body, trailers)  # type: ignore[arg-type]


def _merge_body(branch_commits: list[str] | None, user_invisible: str | None) -> str:
    """Word the merge body: one `-> ` line per branch commit, then the `User-invisible:` line
    when one is given. A blank commit line is refused.

    `user_invisible` is `merge`-only: the reason a merge declares that it changes nothing a
    user sees, placed as the body's last line, `User-invisible: <reason>`, after every `-> `
    commit line and exactly as given. It is not validated here; `merge` refuses an unusable
    reason before any effect (`user_invisible_refusal`, which is in
    `core/tools/kensai/domain/commit_builder/changelog_contract.py`). Absent, the body is
    unchanged.
    """
    # A blank entry is refused rather than dropped. `[""]` rendered `-> ` into
    # `ea557199` on `main`, from a caller whose zsh expanded an unset array
    # under `"${ARR[@]}"` to one empty string instead of to no arguments.
    # Dropping it would leave that caller a merge with no commit list and no
    # signal; the visible bullet is what exposed the defect, so the refusal
    # keeps the visibility and moves it earlier.
    for entry in branch_commits or []:
        if not entry.strip():
            raise ValueError(
                "branch_commits carries a blank entry — a commit line cannot be "
                "empty. Pass no entries for an empty body, or check the caller: "
                'in zsh, `"${ARR[@]}"` on an unset array yields one empty string.'
            )
    body_lines = [f"-> {line}" for line in (branch_commits or [])]
    if user_invisible is not None:
        body_lines.append(f"{USER_INVISIBLE_LABEL}{user_invisible}")
    return "\n".join(body_lines)


def _merge_message(
    *,
    actor: str | None,
    authorizer: str | None,
    branch: str | None,
    target_branch: str | None,
    description: str | None,
    branch_commits: list[str] | None,
    merge_context: str | None,
    user_invisible: str | None,
    surface: str,
    attribution: list[str],
) -> str:
    """Word a merge: its subject, its body, the `Merge-Authorized:` and `Surface:` lines and the
    attribution lines. The `Merge-Authorized:` authorizer is actor-derived (actor ->
    `MERGE_AUTHORIZER`); the merge context and the branch-commit lines are caller-supplied. The
    authorizer is resolved before the body, so an unknown actor with a blank commit line still
    raises `UnknownActorError`."""
    resolved = _merge_authorizer_for(actor, authorizer)
    merge_subject = f"merge: {branch} → {target_branch} — {description}"
    merge_body = _merge_body(branch_commits, user_invisible)
    trailers = [
        f"Merge-Authorized: {resolved} — {merge_context}",
        f"Surface: {surface}",
        *attribution,
    ]
    return _assemble(merge_subject, merge_body, trailers)


def _advance_message(
    *,
    actor: str | None,
    authorizer: str | None,
    from_ref: str | None,
    branch: str | None,
    taken_sha: str | None,
    surface: str,
    attribution: list[str],
) -> str:
    """Word an advance: its subject, the `Merge-Authorized:` and `Surface:` lines and the
    attribution lines.

    The `Merge-Authorized:` trailer key is the one `merge` carries, but its authorizer is resolved
    via `AGENT_ROLE` directly (`_advance_authorizer_for`), since an advance lands nothing on
    `main` and any commit actor may authorize one.

    `from_ref` and `taken_sha` are `advance`-only: the ref named by `--from`
    and the 40-hex sha of the commit actually merged (the resume case may
    differ from `from_ref`'s current tip — the caller resolves which sha that
    is; this function only places it in the `Merge-Authorized:` context).
    """
    resolved = _advance_authorizer_for(actor, authorizer)
    advance_subject = f"merge: {from_ref} → {branch} — take {from_ref}'s advance"
    trailers = [
        f"Merge-Authorized: {resolved} — takes {from_ref} at {taken_sha}",
        f"Surface: {surface}",
        *attribution,
    ]
    return _assemble(advance_subject, "", trailers)


def build_message(
    op: Op,
    *,
    subject: str | None = None,
    body: str = "",
    actor: str | None = None,
    role: str | None = None,
    authorizer: str | None = None,
    directional: str | None = None,
    branch: str | None = None,
    target_branch: str | None = None,
    description: str | None = None,
    branch_commits: list[str] | None = None,
    merge_context: str | None = None,
    from_ref: str | None = None,
    taken_sha: str | None = None,
    surface: str,
    co_authored_by: str | None = None,
    reasoning_effort: str | None = None,
    claude_session: str | None = None,
    skill_version: str | None = None,
    prompt_version: str | None = None,
    workflow_version: str | None = None,
    user_invisible: str | None = None,
) -> str:
    """Assemble a canonical commit, merge, or advance message. One function serves all three ops:
    `op` selects which one is worded, and the function it hands the op to says how. Every
    trailer's content that is not actor-derived is caller-supplied: this function places it, it
    does not resolve it. An op ignores a parameter it does not word: `from_ref` and `taken_sha` on
    `commit` and `merge`, the skill, prompt and workflow versions on `merge` and `advance`.
    """
    attribution = _attribution_trailers(co_authored_by, reasoning_effort, claude_session)
    if op == "commit":
        return _commit_message(
            subject=subject, body=body, actor=actor, role=role, directional=directional,
            surface=surface, attribution=attribution, skill_version=skill_version,
            prompt_version=prompt_version, workflow_version=workflow_version,
        )
    if op == "merge":
        return _merge_message(
            actor=actor, authorizer=authorizer, branch=branch, target_branch=target_branch,
            description=description, branch_commits=branch_commits, merge_context=merge_context,
            user_invisible=user_invisible, surface=surface, attribution=attribution,
        )
    if op == "advance":
        return _advance_message(
            actor=actor, authorizer=authorizer, from_ref=from_ref, branch=branch,
            taken_sha=taken_sha, surface=surface, attribution=attribution,
        )
    raise ValueError(f"unknown op {op!r} — expected 'commit', 'merge', or 'advance'")
