"""A delivery given no `--builder` lands its merges through the commit builder's program file."""

from __future__ import annotations

import subprocess
import sys

from test_deliver_change import TOOL, Scenario, git, success


def test_a_delivery_with_no_builder_lands_its_merges_through_the_program_file(tmp_path):
    scenario = Scenario(tmp_path)
    paths = scenario.write_inputs()

    result = subprocess.run(
        [sys.executable, str(TOOL), "--contract", str(paths[0]), "--merges", str(paths[1]),
         "--seal-action", str(paths[2])],
        cwd=tmp_path, capture_output=True, text=True,
    )

    success(result, "instance")
    repo = scenario.repos["instance"]
    parents = git(repo, "show", "-s", "--format=%P", "main").stdout.split()
    assert len(parents) == 2 and parents[0] == scenario.tips["instance"]
    message = git(repo, "show", "-s", "--format=%B", "main").stdout
    assert "Surface: Codex" in message
