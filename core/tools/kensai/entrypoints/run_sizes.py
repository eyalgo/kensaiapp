#!/usr/bin/env python3
"""Compose the run-size recorder as a command, and as the recorder the run watcher calls.

`record --run-log <path>` writes one run-size record, `record --all` one for every run a chain log
names, and `compare` prints whether runs that touched over-budget files spent more.
`build_recorder` is the composition root: the real git, logs, record store and usage, the only
place any of them is built.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.adapters.run_sizes import GatewayClaudeUsage, LocalRunFiles  # noqa: E402
from kensai.domain.run_sizes.compare import compare, render_json, render_text  # noqa: E402
from kensai.domain.run_sizes.effects import RecordError  # noqa: E402
from kensai.domain.run_sizes.record import (  # noqa: E402
    RecordAllSummary, Recorder, no_record_line)
from kensai.domain.run_sizes.sizing import Roots  # noqa: E402

RECORDS_FOLDER = ("system", "logs", "run-sizes")


def build_recorder(instance_root: Path) -> Recorder:
    import telemetry_gateway

    try:
        telemetry = telemetry_gateway.build_telemetry()
    except telemetry_gateway.TelemetryUnavailable:
        telemetry = None
    program = shutil.which("git")
    git = CommandLineGit(runner=SubprocessRunner(), program=Path(program or "git"), env=os.environ)
    pins = Path(os.environ.get("HOME", "/")) / ".kensaiapp" / "pins"
    return Recorder(
        files=LocalRunFiles(), git=git,
        claude_usage=GatewayClaudeUsage(telemetry, telemetry.files if telemetry else None),
        roots=Roots(instance_root, pins), records_folder=instance_root.joinpath(*RECORDS_FOLDER))


def _instance_root() -> Path:
    """The main checkout of the repository the command runs in, even from one of its worktrees."""
    done = SubprocessRunner().run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=Path.cwd(), env=os.environ, input="")
    return Path(done.stdout.strip()).parent if done.exit_code == 0 else Path.cwd()


def _summary_line(summary: RecordAllSummary, logs_dir: str) -> str:
    if not summary.named:
        return f"No chain log in {logs_dir} names a run."
    if summary.recorded == summary.named:
        return f"Recorded all {summary.named} runs that the chain logs in {logs_dir} name."
    reasons = ", ".join(f"{count} {reason.value}" for reason, count in summary.not_recorded)
    return (f"Recorded {summary.recorded} of the {summary.named} runs that the chain logs in "
            f"{logs_dir} name. Not recorded: {reasons}.")


def _refuse(message: str) -> int:
    print(f"run_sizes: {message}", file=sys.stderr)
    return 1


def _cannot_write(error: RecordError) -> int:
    return _refuse(f"cannot write the run-size record {error.path}: {error.reason.rstrip('.')}.")


def _record_run(run_log: str) -> int:
    path = Path(run_log)
    if not path.is_file():
        return _refuse(f"no run log at {run_log}.")
    try:
        record = build_recorder(path.parent.parent.parent).record_run(path)
    except RecordError as error:
        return _cannot_write(error)
    if record is None:
        print(no_record_line(run_log))
    else:
        folder = path.parent.parent.parent.joinpath(*RECORDS_FOLDER)
        print(f"Recorded run {record.run_id} in {folder / f'{record.run_id}.json'}.")
    return 0


def _record_all(logs_dir: str | None) -> int:
    folder = Path(logs_dir) if logs_dir else _instance_root() / "system" / "logs"
    if not folder.is_dir():
        return _refuse(f"no chain logs folder at {logs_dir or folder}.")
    summary = build_recorder(folder.parent.parent).record_all(folder)
    print(_summary_line(summary, logs_dir or str(folder)))
    return 0


def _compare(records_dir: str | None, as_json: bool) -> int:
    folder = Path(records_dir) if records_dir else _instance_root().joinpath(*RECORDS_FOLDER)
    shown = records_dir or str(folder)
    if not folder.is_dir():
        return _refuse(f"no run-size records folder at {shown}.")
    try:
        records = LocalRunFiles().records(folder)
    except RecordError as error:
        return _refuse(f"cannot read the run-size record {error.path}: {error.reason.rstrip('.')}.")
    result = compare(records)
    print(render_json(result, shown).rstrip("\n") if as_json else render_text(result, shown))
    return 0 if records else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_sizes")
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record")
    target = record.add_mutually_exclusive_group(required=True)
    target.add_argument("--run-log")
    target.add_argument("--all", action="store_true")
    record.add_argument("--logs-dir")
    compare_command = commands.add_parser("compare")
    compare_command.add_argument("--records-dir")
    compare_command.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "compare":
        return _compare(args.records_dir, args.json)
    if args.logs_dir and not args.all:
        parser.error("--logs-dir goes with --all")
    return _record_all(args.logs_dir) if args.all else _record_run(args.run_log)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
