"""The `commit` operation's command steps, from the body to the report."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from kensai.domain.commit_builder.body_file_text import body_file_conflict_refusal
from kensai.domain.commit_builder.branch_marker_guard import branch_marker_refusal
from kensai.domain.commit_builder.commit_report import commit_and_report
from kensai.domain.commit_builder.copy_declaration import (
    declared_copy_sources,
    record_copy_sources,
    resolve_copy_declaration,
)
from kensai.domain.commit_builder.directional_check import commit_directional_refusal
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver
from kensai.domain.commit_builder.message_format import UnknownActorError, build_message
from kensai.domain.commit_builder.own_paths_commit import CommitCall, only_refusal
from kensai.domain.commit_builder.prompt_version import resolve_prompt_version
from kensai.domain.commit_builder.ref_reads import current_branch
from kensai.domain.commit_builder.skill_version import resolve_skill_version
from kensai.domain.commit_builder.version_source import SourceFiles
from kensai.domain.commit_builder.workflow_version import resolve_workflow_version
from kensai.entrypoints.commit_builder.body_file import body_from_file, remove_body_file
from kensai.ports.git import Git
from kensai.ports.referent_tree import ReferentTree
from kensai.ports.terminal import Terminal


def run_commit(
    args: argparse.Namespace,
    *,
    argv: list[str],
    index_git: Git,
    referent_tree: ReferentTree,
    source_files: SourceFiles,
    read_body_file: Callable[[str], str],
    marker_observer: GitMarkerObserver,
    instance_root: Callable[[], Path],
    remove_file: Callable[[str], None],
    program: Sequence[str],
    terminal: Terminal,
) -> int:
    """Run `commit` and return its exit status; each refusal is printed to stderr and returns 1."""
    body, refusal = _settled_body(args, read_body_file=read_body_file)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    message, refusal = _commit_message(
        args, body, instance_root=instance_root, index_git=index_git, source_files=source_files
    )
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    refusal = _pre_staging_refusal(args, referent_tree=referent_tree)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    branch = current_branch(args.repo, git=index_git)
    refusal = _copy_declaration_refusal(
        args, branch, index_git=index_git, referent_tree=referent_tree
    )
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    committed = commit_and_report(
        _commit_call(args, message, referent_tree=referent_tree),
        index_git=index_git,
        marker_refusal=lambda: branch_marker_refusal(
            args.repo, copy_sources=declared_copy_sources(args.repo, branch, git=index_git),
            observer=marker_observer,
        ),
        command=[*program, *argv],
        terminal=terminal,
    )
    if committed == 0 and args.body_file is not None:
        remove_body_file(args.body_file, remove_file)
    return committed


def _settled_body(
    args: argparse.Namespace, *, read_body_file: Callable[[str], str]
) -> tuple[str, str | None]:
    """The commit body from `--body` or `--body-file`, and the refusal text when the two are
    given together or the file cannot be read. The body is settled before anything is staged or
    recorded, so a refusal about it leaves the index, HEAD and the body file exactly as they
    were."""
    body = args.body or ""
    if args.body_file is None:
        return body, None
    if args.body is not None:
        return body, body_file_conflict_refusal(args.body_file)
    file_body, refusal = body_from_file(args.body_file, read_body_file)
    return file_body or "", refusal


def _commit_message(
    args: argparse.Namespace,
    body: str,
    *,
    instance_root: Callable[[], Path],
    index_git: Git,
    source_files: SourceFiles,
) -> tuple[str, str | None]:
    """The commit message built from `body`, with the skill, prompt and workflow versions
    resolved against the instance root, and the refusal text when the actor is unknown."""
    try:
        skill_version = resolve_skill_version(
            str(instance_root()), args.skill, git=index_git, files=source_files
        )
        prompt_version = resolve_prompt_version(
            str(instance_root()), args.prompt, git=index_git, files=source_files
        )
        workflow_version = resolve_workflow_version(
            str(instance_root()), args.workflow, git=index_git, files=source_files
        )
        message = build_message(
            "commit",
            subject=args.subject,
            body=body,
            actor=args.actor,
            role=args.role,
            directional=args.directional,
            surface=args.surface,
            co_authored_by=args.co_authored_by,
            reasoning_effort=args.reasoning_effort,
            claude_session=args.claude_session,
            skill_version=skill_version,
            prompt_version=prompt_version,
            workflow_version=workflow_version,
        )
    except UnknownActorError as exc:
        return "", f"commit_builder: {exc}"
    return message, None


def _pre_staging_refusal(
    args: argparse.Namespace, *, referent_tree: ReferentTree
) -> str | None:
    """The refusal that stops the commit before anything is staged — the directional line's, then
    `--only`'s — or None. Before anything is staged, same as an unknown actor: a refusal here must
    leave the index and the working tree exactly as it found them. The directional check runs
    unconditionally — --take-index waives only the staged-set guard, never this check."""
    directional_refusal = commit_directional_refusal(
        args.repo, args.directional, files=referent_tree
    )
    if directional_refusal is not None:
        return directional_refusal
    if args.only:
        return only_refusal(args.take_index, args.add_paths, args.rm_paths, args.staged_paths)
    return None


def _copy_declaration_refusal(
    args: argparse.Namespace,
    branch: str | None,
    *,
    index_git: Git,
    referent_tree: ReferentTree,
) -> str | None:
    """Resolve and record `--copied-from` against `branch`, or return the refusal text. A call
    that declares no source records nothing. Same rule as the directional check: a declaration
    that cannot be made leaves the index untouched and records nothing. A declaration recorded
    before a LATER refusal (the staged-set or marker guard) stays — it only ever lets through
    bytes the guard compares."""
    if not args.copied_from:
        return None
    declared_sources, declaration_refusal = resolve_copy_declaration(
        args.repo, args.copied_from, git=index_git, files=referent_tree
    )
    if declaration_refusal is not None:
        return declaration_refusal
    assert branch is not None  # guaranteed by resolve_copy_declaration
    record_copy_sources(args.repo, branch, declared_sources, git=index_git)
    return None


def _commit_call(
    args: argparse.Namespace, message: str, *, referent_tree: ReferentTree
) -> CommitCall:
    """The `CommitCall` the parsed command line describes, carrying `message`."""
    return CommitCall(
        repo=referent_tree.resolved(Path(args.repo)),
        message=message,
        add=tuple(args.add_paths),
        rm=tuple(args.rm_paths),
        staged=tuple(args.staged_paths),
        take_index=args.take_index,
        only=args.only,
        allow_empty=args.allow_empty,
    )
