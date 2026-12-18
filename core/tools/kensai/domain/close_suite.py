"""Read one run of the change's whole suite into the close's verdict.

The run is handed in as a `SuiteRun`; nothing here reaches the machine. What failed is read from
what the run printed, and the refusal that stops the walk at the close is worded here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["SuiteRun", "close_suite_refusal", "suite_failures", "suite_last_line"]

__version__ = "1.0.0"

# The first word of an `Environment:` line by which the gate declares that an environment was not
# ready to run the suite.
_ENVIRONMENT_PREFIX = "Environment: "
_NOT_READY = "not-ready"
# The words are `change_text.md`'s, section *The close's three new stop reasons*.
_SUITE_UNAVAILABLE = "suite-unavailable — {why}"
_SILENT_GATE = "the gate tool issued no command and wrote nothing to standard error"
# How many characters of a commit's hash the refusal quotes, as the walk's other lines do.
_SHORT_HASH_LENGTH = 7
# pytest's short test summary: a header line holding these words, then one `FAILED <id>` or
# `ERROR <id>` line per test, the id ending at ` - <why>` or at the line's end, so an id with a
# space in it is read whole. Only the lines right after a header are read: a test's captured
# output, printed raw above it, may hold the same words. A matrix prints one summary per cell.
# Other runners print no such section, and their red quotes the run's last line instead.
_SUMMARY_HEADER = "short test summary info"
_FAILURE_LINE = re.compile(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$")
# How many failures the red names before it counts the rest; the log holds them all.
_FAILURES_NAMED = 10
# The gate tool's own lines on standard output, which are not the run's: its `Environment:`
# declarations and, on a matrix, the line saying how each cell ended.
_GATE_LINE_PREFIXES = (_ENVIRONMENT_PREFIX, "gate_suite: ")


@dataclass(frozen=True)
class SuiteRun:
    """What one whole-suite run answered: whether the command was issued, the exit status (a
    negative one is a process that ended on a signal, with no status of its own), every
    `Environment:` line declared in the order printed, the first line written to standard error
    (`""` when none was) and the command issued. Then what the run printed, so a red close can
    name what failed: the tests its output names as failed or in error, its last non-blank line
    of standard output, and where the whole output was kept, relative to the instance root
    (`None` when it could not be written)."""

    issued: bool
    status: int
    environment_lines: tuple[str, ...]
    first_error_line: str
    command: str
    failures: tuple[str, ...] = ()
    last_line: str = ""
    log: str | None = None


def suite_failures(printed: str) -> tuple[str, ...]:
    """Each test a pytest short test summary in the run's output names as failed or in error,
    once, in the order printed."""
    found, in_summary = [], False
    for line in printed.splitlines():
        match = _FAILURE_LINE.match(line.rstrip()) if in_summary else None
        if match:
            found.append(match.group(1))
        else:
            in_summary = _SUMMARY_HEADER in line
    return tuple(dict.fromkeys(found))


def suite_last_line(printed: str) -> str:
    """The run's last non-blank line of output, stripped, or `""` when it printed none. The gate
    tool's own lines are not the run's and are passed over."""
    return next((line.strip() for line in reversed(printed.splitlines())
                 if line.strip() and not line.startswith(_GATE_LINE_PREFIXES)), "")


def _red_evidence(run: SuiteRun) -> str:
    """What a red close adds after its exit status: the failing tests, or the run's last line
    where it named none, or its first line on standard error where it printed nothing on standard
    output, then where the whole output is."""
    parts = []
    if run.failures:
        named = ", ".join(run.failures[:_FAILURES_NAMED])
        more = len(run.failures) - _FAILURES_NAMED
        parts.append(f"failing: {named}" + (f" and {more} more" if more > 0 else ""))
    elif run.last_line:
        parts.append(f"its last line: {run.last_line}")
    elif run.first_error_line:
        parts.append(f"its first line on standard error: {run.first_error_line}")
    if run.log is not None:
        parts.append(f"the full output is in {run.log}")
    return "".join(f" — {part}" for part in parts)


def close_suite_refusal(run: SuiteRun, *, command: str, commit: str) -> str | None:
    """Why the close stops on a whole-suite run, or `None` when it passes. The order is the
    contract (CP-2208 to CP-2210): an environment declared not ready, whether or not the command
    ran; then no command issued; then any status but `0`, which names what failed and where the
    whole output is."""
    for line in run.environment_lines:
        if line.removeprefix(_ENVIRONMENT_PREFIX).startswith(_NOT_READY):
            return f"environment-not-ready — {line}"
    if not run.issued:
        return _SUITE_UNAVAILABLE.format(why=run.first_error_line or _SILENT_GATE)
    if run.status == 0:
        return None
    status = "without a status" if run.status < 0 else run.status
    return (f"close-suite-red — {command} exited {status} at "
            f"{commit[:_SHORT_HASH_LENGTH]}{_red_evidence(run)}")
