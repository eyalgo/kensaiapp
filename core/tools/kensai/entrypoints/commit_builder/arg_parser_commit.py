"""The `commit` subcommand's options, declared on the builder's parser."""

from __future__ import annotations

import argparse

from kensai.entrypoints.commit_builder.arg_parser_attribution import add_attribution_arguments


_ONLY_HELP = (
    "commit exactly the declared paths (--add ∪ --rm ∪ --staged) and nothing else: the commit "
    "is HEAD plus those paths, and every other staged entry stays staged and outside it. "
    "Because nothing undeclared can ride along, the staged-set guard is not consulted. The "
    "commit hooks run as on any commit. For a caller that commits its own files into an index "
    "another writer may share. Refused with --take-index."
)


def add_commit_parser(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Declare the `commit` subcommand on `subparsers`: `--subject`, `--body`, `--body-file`, the
    `--actor` / `--role` group, `--directional`, the attribution options, then the provenance,
    staging and waiver options, in the order `--help` prints them."""
    commit_parser = subparsers.add_parser("commit", help="assemble + run a git commit")
    commit_parser.add_argument("--subject", required=True)
    # `--body` has no default text: an explicit empty `--body ""` is a body given, which
    # `--body-file` may not accompany, and an omitted one is the empty body.
    commit_parser.add_argument("--body")
    commit_parser.add_argument(
        "--body-file",
        help=(
            "read the commit body from this file instead of --body: its text with the trailing "
            "newlines removed, every other character as the file holds it. The builder removes "
            "the file once the commit lands and leaves it in place on every refusal, failed "
            "staging or rejected commit. Make the path with mktemp in the run that writes the "
            "body; never a fixed or shared name. Mutually exclusive with --body."
        ),
    )
    _add_commit_identity(commit_parser)
    commit_parser.add_argument(
        "--directional",
        required=True,
        help=(
            "the full Shukuba:/Finish-line:/Michi: line, already resolved by the "
            "caller. A referent that IS present (a project name, a Way slug, "
            "a station slug) is resolved against --repo's own journey and "
            "refused if it does not exist; none and Michi's aside: carry no "
            "referent and are never checked, and a Shukuba:/Finish-line: line with "
            "progress: or aside: where the name belongs is refused"
        ),
    )
    add_attribution_arguments(
        commit_parser,
        claude_session_help=(
            "URL of the session that produced this commit; placed after Reasoning-Effort: "
            "when present, otherwise after Co-Authored-By:. Optional — omit it and no line "
            "is written."
        ),
    )
    _add_provenance_arguments(commit_parser)
    _add_staging_arguments(commit_parser)
    _add_waiver_arguments(commit_parser)


def _add_commit_identity(commit_parser: argparse.ArgumentParser) -> None:
    """Declare the `--actor` / `--role` group, of which exactly one is required."""
    # Exactly one of --actor (workflow: derive Role: from the agent_type) or
    # --role (interactive: the posture-supplied Role: value, used verbatim).
    identity = commit_parser.add_mutually_exclusive_group(required=True)
    identity.add_argument(
        "--actor",
        help="the caller's own agent_type; mapped through AGENT_ROLE to derive Role:",
    )
    identity.add_argument(
        "--role",
        help=(
            "the Role: value verbatim — for an interactive caller with no "
            "subagent identity to derive from (supplied from its own posture)"
        ),
    )


def _add_provenance_arguments(commit_parser: argparse.ArgumentParser) -> None:
    """Declare `--skill`, `--prompt` and `--workflow`, which name what produced the commit."""
    commit_parser.add_argument(
        "--skill",
        help=(
            "name the producing skill that authored this commit's output, so "
            "Skill-Version: records what ran. Explicit-only: the trailer is "
            "stamped iff this flag is passed — omit it for a skill-less commit "
            "(a --role hand-authoring, a bare --actor bookkeeping commit), "
            "which correctly carries no line. Resolved against the instance "
            "repo (where the skill source lives), never --repo."
        ),
    )
    commit_parser.add_argument(
        "--prompt",
        help=(
            "name the prompt this session read to produce the output, so "
            "Prompt-Version: records what it followed — the sibling of "
            "--skill, for output a prompt produced with no skill around it. "
            "Takes the bare NAME (pm_right_size), resolved to "
            "core/prompts/<name>.md in the instance repo, or <skill>/<prompt> "
            "(seed-pick/thin), resolved to that skill's "
            "prompts/<prompt>.md — never a path and "
            "never --repo. Independent of --skill: pass either, both, or "
            "neither. Explicit-only, and omitting it correctly carries no line."
        ),
    )
    commit_parser.add_argument(
        "--workflow",
        help=(
            "name the saved Workflow script that drove this run, so "
            "Workflow-Version: records what held the loop — the third of the "
            "provenance trio, for a capability whose load-bearing half is a "
            "workflow rather than a skill or a prompt. Takes the bare NAME "
            "(sdd-conversation), resolved to .claude/workflows/<name>.js in "
            "the instance repo, never a path and never --repo. Its version is "
            "read from the `// Version:` comment below the meta block, not "
            "from frontmatter, which a workflow does not have. Independent of "
            "--skill and --prompt: pass any subset. Explicit-only, and "
            "omitting it correctly carries no line."
        ),
    )


def _add_staging_arguments(commit_parser: argparse.ArgumentParser) -> None:
    """Declare `--rm`, `--add` and `--staged`, which name the paths the commit takes."""
    commit_parser.add_argument(
        "--rm",
        nargs="*",
        action="extend",
        default=[],
        dest="rm_paths",
        help=(
            "paths to stage for removal via `git -C <repo> rm` before the "
            "commit — e.g. docs/PRD_open_issues.md on the round that finishes "
            "clean. Staged inside the builder (the `-C` form) so the caller "
            "never composes a `cd <repo> && git rm` compound, which would trip "
            "the harness untrusted-hooks guard and halt an autonomous run. "
            "Repeats accumulate (`--rm a --rm b` == `--rm a b`); the "
            "single-flag form stays the documented house style."
        ),
    )
    commit_parser.add_argument(
        "--add",
        nargs="*",
        action="extend",
        default=[],
        dest="add_paths",
        help=(
            "paths to stage via `git -C <repo> add` before the commit — e.g. "
            "docs/PRD.md. Same `-C`-form guard-avoidance as --rm. Repeats "
            "accumulate (`--add a --add b` == `--add a b`); the single-flag "
            "form stays the documented house style."
        ),
    )
    commit_parser.add_argument(
        "--staged",
        nargs="*",
        action="extend",
        default=[],
        dest="staged_paths",
        help=(
            "paths staged OUTSIDE the builder, deliberately (e.g. a `git mv` "
            "rename) — declare both halves of a rename, or a covering "
            "directory prefix. The staged-set guard refuses any staged path "
            "not covered by --add ∪ --rm ∪ --staged; this flag is a "
            "declaration only and stages nothing itself. Repeats accumulate."
        ),
    )


def _add_waiver_arguments(commit_parser: argparse.ArgumentParser) -> None:
    """Declare `--take-index`, `--only`, `--copied-from` and `--allow-empty`. Each waives a check
    the commit would otherwise make."""
    commit_parser.add_argument(
        "--take-index",
        action="store_true",
        help=(
            "accept the whole index as staged and skip the staged-set guard "
            "entirely, for THIS call — for an interactive session that "
            "staged by hand and cannot usefully enumerate paths. This "
            "waives the check: it restores the pre-guard whole-index "
            "behaviour, and a concurrent session's staged file can be swept "
            "in. Never use this in a skill's or workflow's scripted call — "
            "interactive use only."
        ),
    )
    commit_parser.add_argument(
        "--only",
        action="store_true",
        help=_ONLY_HELP,
    )
    commit_parser.add_argument(
        "--copied-from",
        nargs=2,
        action="append",
        default=[],
        metavar=("REPO", "REVISION"),
        help=(
            "declare that files this branch adds are verbatim copies of files in the git "
            "repository at REPO, at REVISION. An added file whose version marker is not 1.0.0 "
            "then passes the marker guard when its bytes equal a file at that revision, at any "
            "path there. REVISION is anything REPO resolves to a commit, and it is recorded as "
            "that commit, so a branch named there moving later changes nothing. The declaration "
            "is recorded against the checked-out branch, holds for every later commit on that "
            "branch without repeating the flag, and ends when the branch is deleted. Refused on "
            "main and on a detached HEAD. Repeat the flag to declare more than one source."
        ),
    )
    commit_parser.add_argument(
        "--allow-empty",
        action="store_true",
        help=(
            "make an empty marker commit (nothing staged) — e.g. "
            "development-implementation's closing commit"
        ),
    )
