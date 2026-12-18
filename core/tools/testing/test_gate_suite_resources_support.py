"""Gate fixtures: test_gate_suite_resources_support."""

from __future__ import annotations

from pathlib import Path
import gate_suite
import json

from testing.test_gate_suite_execution_support import (
    WORKTREE,
)

from testing.test_gate_suite_findings_support import (
    PROJECT,
)


def run_cli(harness: Harness, *args: str, inputs: dict | None = None,
            step: str | None = "close"):
    """`run` through the CLI; `step=None` passes no `--step` at all."""
    argv = ["run", "--worktree", WORKTREE, "--project", PROJECT, "--key", "key1", *args]
    if step is not None:
        argv += ["--step", step]
    if inputs is not None:
        path = Path("/tmp/inputs.json")
        harness.files.files[path] = json.dumps(inputs)
        argv += ["--inputs", str(path)]
    return gate_suite.main(argv, host=harness.host, stdout=harness.out, stderr=harness.err)

GUEST_NAME = "swift-guest"

CLOSING = "The test command was not run, on the owner's Mac or anywhere else."
