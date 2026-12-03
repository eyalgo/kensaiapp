"""The warm-stub facility reaches a suite under `core/tools`: the built one, and the fixture.

What the facility itself guarantees is held by `core/launchers/test_warm_executables.py`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from testing.warm_executables import build_warm_executables

STUB = "#!/usr/bin/env bash\nexit 0\n"


def run_status(stub: Path) -> int:
    return subprocess.run([str(stub)]).returncode


def test_the_built_facility_links_a_stub_that_runs(tmp_path):
    (tmp_path / "warm").mkdir()
    facility = build_warm_executables(tmp_path / "warm")

    stub = facility.link(tmp_path / "bin" / "stub", STUB)

    assert run_status(stub) == 0


def test_a_suite_under_core_tools_gets_the_warm_executables_fixture(warm_executables, tmp_path):
    stub = warm_executables.link(tmp_path / "bin" / "stub", STUB)

    assert run_status(stub) == 0
