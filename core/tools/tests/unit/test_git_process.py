"""Layer-1 tests of `GitProcess`, the base `CommandLineGit` runs every operation through.

The environment a process is given is read off the checked mock of `ProcessRunner`.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.ports.process_runner import Completed, ProcessRunner

from test_git import BUILT_ENV, PORT_OPERATIONS, PROGRAM, REPO, adapter_over


@pytest.mark.parametrize("name", ["head", "git_path"])
def test_env_is_copied_when_the_adapter_is_built(name):
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run.return_value = Completed(0, "abc\n", "")
    env = {"HOME": "/h"}
    adapter = CommandLineGit(runner=runner, program=PROGRAM, env=env)

    env["HOME"] = "/changed-after-build"
    args, kwargs = PORT_OPERATIONS[name]
    getattr(adapter, name)(*args, **kwargs)

    assert runner.run.call_args.kwargs["env"] == {"HOME": "/h"}


def test_a_runner_changing_the_env_it_was_given_does_not_change_the_next_call():
    adapter, runner = adapter_over("abc\n")

    adapter.head(REPO)
    runner.run.call_args_list[0].kwargs["env"]["HOME"] = "/changed-by-the-runner"
    adapter.head(REPO)

    assert runner.run.call_args_list[1].kwargs["env"] == BUILT_ENV
