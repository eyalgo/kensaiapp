#!/usr/bin/env python3
"""Observe a detached provider process through its structured event log.

WHAT IT WATCHES
    One process `agent_run.py --background` started and returned the pid of — a Claude
    `--print --output-format stream-json` run or a Codex `exec --json` run — through the log that
    process writes, read by the provider's own inspector (`agent_turn.inspect`). The log ends with
    the `kensai.exit` record `agent_run.Subprocesses.start_detached` appends, so a process that
    dies before its first event still leaves something to read.

WHAT ENDS THE WATCH, AND WHAT THE HOOK IS HANDED
    It reports through the same reporter, notifier and on-complete hook `watch_agent.py` uses for
    a `claude --bg` run, and hands the hook the same words:

    - The provider ended the turn, or the caller's completion marker appeared → the reporter's
      `completed` / `produced_nothing`. For Claude a `result` event of any subtype ends the turn:
      a `--bg` session whose turn ended on an error went idle and reached the chain as completed,
      and the chain read the disk — so an error result does the same, and the message names the
      error. A Codex `turn.failed` stays `failed`, as does a
      process that died with no terminal event (`_AN_ERROR_RESULT_ENDS_THE_TURN`).
    - `--multi-turn`: a run that says it is finished with its marker and ended without it was cut
      off mid-walk → `stopped`, `watch_agent.py`'s own reading of the same ending.
    - The process died with no terminal provider event → `failed`.
    - The deadline passed → `timeout`, stopping nothing, as `watch_agent.py` does.

    Before it hands the hook the outcome, on every ending, it records the run: a run-size record
    of the files the run read and changed beside its cost (`kensai/entrypoints/run_sizes.py`). A
    recording that fails prints one line on standard error and changes nothing about how the run
    ended or what runs after it.

    After an ending it stops the process if it lingers (`stop_lingering`) — `watch_agent.py`'s
    `claude stop` for a run it watched — with SIGINT first, which ends a `claude -p` turn rather
    than abandoning it (https://code.claude.com/docs/en/headless.md § Stop a run with SIGTERM).
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
from enum import Enum
from pathlib import Path

import agent_turn
import completion_shim
import reporters
import walk_stop
import watch_agent

__version__ = "2.7.0"

# The providers whose error result is still an ending the disk decides on (module docstring).
_AN_ERROR_RESULT_ENDS_THE_TURN = frozenset({"claude", "hf", "ollama"})


class ProcessHookOutcome(str, Enum):
    """Outcomes a structured provider process can hand to an orchestration hook."""

    COMPLETED = "completed"
    PRODUCED_NOTHING = "produced_nothing"
    STOPPED = "stopped"
    FAILED = "failed"
    TIMEOUT = "timeout"


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider", choices=("claude", "codex", "gemini", "hf", "ollama"), required=True
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cwd", default=os.getcwd())
    parser.add_argument("--reporter", default="generic")
    parser.add_argument("--artifact-path")
    parser.add_argument("--document-stem", default="")
    parser.add_argument("--head-repo")
    parser.add_argument("--done-when-exists")
    parser.add_argument("--multi-turn", action="store_true",
                        help="the run says it is finished with --done-when-exists; ending "
                             "without it is a cut-off, handed on as stopped")
    parser.add_argument("--notify", default=watch_agent.default_notifier())
    parser.add_argument("--on-complete")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--timeout-seconds", type=float, default=6 * 60 * 60)
    args = parser.parse_args(argv)
    if args.multi_turn and not args.done_when_exists:
        parser.error("--multi-turn requires --done-when-exists")
    return args


class Process:
    """The watched provider process: its structured log, whether it still runs, and stopping
    what outlives its ending. Each method is the real thing; only `main` builds one, and a test
    hands a checked mock in its place."""

    def inspect(self, provider: str, log: str):
        return agent_turn.inspect(provider, Path(log))

    def alive(self, pid: int) -> bool:
        return walk_stop.process_alive(pid)

    def stop_lingering(self, pid: int) -> None:
        walk_stop.stop_lingering(pid)


def _outcome(args, state, head_before, reports_before, *, machine: watch_agent.Machine,
             report_files: reporters.Files, reporter_for):
    head_repo = args.head_repo or args.artifact_path
    ctx = reporters.OutcomeContext(
        label=args.label,
        files=report_files,
        cwd=args.cwd,
        artifact_path=args.artifact_path,
        document_stem=args.document_stem,
        state=state,
        head_before=head_before,
        head_after=machine.git_head(head_repo),
        reports_before=reports_before,
    )
    try:
        result = reporter_for(args.reporter)(ctx)
        return dataclasses.replace(
            result, produced_nothing=reporters.produced_nothing(ctx)
        )
    except Exception:
        return reporters.Outcome(f"{args.label}: run ended.")


def _publish_receipt(files, destination: str | None, turn) -> None:
    """Publish the provider's final message at `destination`, before the hook runs. A failure to
    write it never suppresses the hook: the receipt is evidence for the engine, and an engine
    that finds none reads the run as having left none."""
    try:
        completion_shim.write_result(files, destination, turn.last_message)
    except OSError as error:
        print(f"watch_process: could not publish the final message at {destination}: {error}",
              file=sys.stderr, flush=True)


def _hook(machine: watch_agent.Machine, path: str | None, outcome: ProcessHookOutcome) -> None:
    if not path:
        return
    machine.run_hook(path, outcome)


def _record(record_run, log: str) -> None:
    """Record the run before its hook, and say so on one line when no chain log names it.
    Best-effort by contract: any failure becomes one line on standard error, because the record
    is evidence for a later comparison and an ending that waited on it would change what the
    chain reads."""
    try:
        if record_run(log) is None:
            from kensai.domain.run_sizes.record import no_record_line

            print(no_record_line(log), flush=True)
    except Exception as error:
        reason = str(error).removesuffix(".")
        print(f"watch_process: could not write the run-size record for {log}: {reason}. "
              "The run's ending goes ahead unchanged.", file=sys.stderr, flush=True)


def _end(machine: watch_agent.Machine, args, record_run, outcome: ProcessHookOutcome) -> None:
    """One ending: the run is recorded, then the hook is handed its outcome."""
    _record(record_run, args.log)
    _hook(machine, args.on_complete, outcome)


def _ended_by_provider(provider: str, turn) -> bool:
    return turn.state == "completed" or (
        turn.terminal and provider in _AN_ERROR_RESULT_ENDS_THE_TURN
    )


def _state_note(args, turn, marker_seen: bool, cut_off: bool) -> str:
    """The process's own ending, as a footnote — it qualifies the outcome, never states it."""
    if cut_off:
        note = (f"(run process {args.pid} ended without its completion marker at "
                f"{args.done_when_exists} — provider: {args.provider}; it may have been cut off "
                f"mid-walk)")
    elif turn.terminal and turn.state == "failed":
        note = (f"(run process {args.pid} ended its turn on an error — provider: "
                f"{args.provider}: {turn.detail or 'no detail'})")
    else:
        note = f"(run process {args.pid} completed — provider: {args.provider})"
    if marker_seen:
        note += f"\n(completion marker: {args.done_when_exists})"
    if turn.session_id:
        note += f"\n(run session {turn.session_id})"
    return note


def _denial_note(denials: tuple[str, ...]) -> str:
    count = len(denials)
    noun = "action" if count == 1 else "actions"
    return f"(the run was denied {count} {noun} nobody could approve: {', '.join(denials)})"


def _hook_refusal_note(refusals: tuple[str, ...]) -> str:
    count = len(refusals)
    noun = "call" if count == 1 else "calls"
    return (f"(a hook refused {count} {noun} and told the run what to do instead — no approval "
            f"was needed: {', '.join(refusals)})")


def main(argv=None) -> int:
    """The composition root: the only place the real machine, the watched process, the receipt
    and report disks and the reporter registry are built, and handed to `watch`."""
    args = parse_args(argv)
    return watch(
        args,
        machine=watch_agent.build_machine(),
        process=Process(),
        receipt_files=completion_shim.DiskReceiptFiles(),
        # Read once, at startup: where this watcher publishes the final message, if it was told.
        receipt_destination=os.environ.get(completion_shim.RESULT_FILE_VARIABLE) or None,
        report_files=reporters.Files(),
        reporter_for=reporters.get_reporter,
        record_run=_record_the_run,
    )


def _record_the_run(log: str):
    """Record the run the log belongs to, and return its record, or `None` when no chain log names
    it. The instance is the grandparent of the log's folder (`<instance>/system/logs/<log>`); the
    recorder is imported here, so importing this module builds nothing."""
    from kensai.entrypoints import run_sizes

    instance_root = Path(log).resolve().parent.parent.parent
    return run_sizes.build_recorder(instance_root).record_run(Path(log))


def watch(args, *, machine: watch_agent.Machine, process: Process, receipt_files,
          receipt_destination: str | None, report_files: reporters.Files, reporter_for,
          record_run) -> int:
    """Everything `main` does once it has its collaborators. `report_files` is the disk every
    reporter reads the run's outcome through (`reporters.OutcomeContext.files`); `record_run`
    takes the run log's path and is called once, just before each ending's hook."""
    # What makes an empty watcher log mean "the watcher never started", as `watch_agent.py`'s own
    # first line does for a `claude --bg` run.
    print(f"watch_process: watching {args.label} — {args.provider} process {args.pid}, log "
          f"{args.log} — at {machine.stamp()}", file=sys.stderr, flush=True)
    head_repo = args.head_repo or args.artifact_path
    head_before = machine.git_head(head_repo)
    reports_before = (
        reporters.self_answer_reports_present(report_files, args.artifact_path,
                                              args.document_stem or None)
        if args.artifact_path else None
    )
    marker_before = bool(args.done_when_exists and machine.exists(args.done_when_exists))
    deadline = machine.now() + args.timeout_seconds

    while True:
        turn = process.inspect(args.provider, args.log)
        marker = watch_agent.completion_marker_seen(args.done_when_exists, marker_before,
                                                    exists=machine.exists)
        if marker or _ended_by_provider(args.provider, turn):
            cut_off = args.multi_turn and not marker
            outcome = _outcome(args, "completed", head_before, reports_before,
                               machine=machine, report_files=report_files,
                               reporter_for=reporter_for)
            message = outcome.body
            refusal = machine.refusal_of(turn.session_id) if turn.session_id else None
            if refusal:
                message += "\n" + watch_agent.refusal_note(refusal)
            message += "\n" + _state_note(args, turn, marker, cut_off)
            if turn.denials:
                message += "\n" + _denial_note(turn.denials)
            if turn.hook_refusals:
                message += "\n" + _hook_refusal_note(turn.hook_refusals)
            if outcome.footnote:
                message += "\n" + outcome.footnote
            machine.notify(args.notify, message)
            _publish_receipt(receipt_files, receipt_destination, turn)
            if cut_off:
                _end(machine, args, record_run, ProcessHookOutcome.STOPPED)
            else:
                _end(
                    machine,
                    args,
                    record_run,
                    ProcessHookOutcome.PRODUCED_NOTHING
                    if outcome.produced_nothing
                    else ProcessHookOutcome.COMPLETED,
                )
            process.stop_lingering(args.pid)
            return 0
        if turn.state == "failed":
            machine.notify(
                args.notify,
                f"⚠️ {args.label}: {args.provider} run failed.\n{turn.detail or 'No detail.'}\n"
                f"(structured log: {args.log})",
            )
            _end(machine, args, record_run, ProcessHookOutcome.FAILED)
            return 1
        if not process.alive(args.pid):
            machine.notify(
                args.notify,
                f"⚠️ {args.label}: process {args.pid} exited without a terminal provider event.\n"
                f"(structured log: {args.log})",
            )
            _end(machine, args, record_run, ProcessHookOutcome.FAILED)
            return 1
        if machine.now() >= deadline:
            break
        machine.sleep(args.poll_seconds)

    timeout_message = (
        f"⏱️ {args.label}: process {args.pid} still has no terminal event after "
        f"{int(args.timeout_seconds / 3600)}h — no longer watching.\n"
        f"(structured log: {args.log})"
    )
    if args.done_when_exists:
        timeout_message += f"\nThe marker at {args.done_when_exists} never appeared."
    machine.notify(args.notify, timeout_message)
    _end(machine, args, record_run, ProcessHookOutcome.TIMEOUT)
    return 1


if __name__ == "__main__":
    sys.exit(main())
