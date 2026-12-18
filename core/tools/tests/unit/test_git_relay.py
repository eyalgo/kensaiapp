"""Layer-1 tests of the git steps the builder runs for a commit, handed checked mocks of the `Git`
port and the `Terminal` port, so no git starts and nothing is written to the machine's streams."""

from __future__ import annotations

from unittest.mock import call, create_autospec

from kensai.domain.commit_builder.git_relay import relay_runs, run_git_add
from kensai.ports.git import Git
from kensai.ports.process_runner import Completed
from kensai.ports.terminal import Terminal


def test_staging_no_additions_is_a_noop():
    # No repo needed: an empty list returns 0 before any port call. The
    # `merge` op stages its bumps through this helper.
    git = create_autospec(Git, spec_set=True, instance=True)
    terminal = create_autospec(Terminal, spec_set=True, instance=True)

    assert run_git_add("/nonexistent-repo", [], git=git, terminal=terminal) == 0
    assert git.mock_calls == []


def test_relay_runs_shows_each_runs_out_then_err_in_run_order():
    terminal = create_autospec(Terminal, spec_set=True, instance=True)
    runs = [Completed(0, "out one\n", "err one\n"), Completed(1, "out two", "err two")]

    relay_runs(runs, terminal=terminal)

    assert terminal.mock_calls == [
        call.out("out one\n"),
        call.err("err one\n"),
        call.out("out two"),
        call.err("err two"),
    ]
