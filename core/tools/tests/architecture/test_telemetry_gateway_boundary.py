"""Gateway regression contracts, separated by test layer."""
from __future__ import annotations
import ast
import importlib.abc
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec
import pytest
import telemetry_gateway as gateway
from testing.telemetry_gateway_support import (
    PACKAGE, TOOLS_DIR, CONTEXT_LINE, FakeBackend, block_package, SUBPROCESS_BLOCKER,
    package_run, package_spend, REPO, HOOK, GATEWAY_PATH, SIX_OLD_MODULES, CALLERS,
    HarnessError, Outcome, start, Blocked, run_blocked, make_venv,
    write_usage_transcript, OWN_PREFIX, HOOK_STDIN,
)

@pytest.fixture
def backend():
    return FakeBackend()

@pytest.fixture
def telemetry(backend):
    return gateway.build_telemetry(backend)

def git_lines(*args: str) -> list[str]:
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True,
                          check=False)
    if done.returncode not in (0, 1):
        raise HarnessError(done.stderr)
    return done.stdout.splitlines()


def test_tracked_python_has_only_the_gateway_package_boundary():
    # A mention followed by `-` is the distribution folder, `ka_telemetry-<version>.dist-info`,
    # and not a door.
    production = {
        relative for relative in git_lines("ls-files", "--", "*.py")
        if not any(part in {"tests", "testing", "fixtures"} for part in Path(relative).parts)
        and not Path(relative).name.startswith("test_")
        and Path(relative).name != "conftest.py"
        and not (REPO / relative).is_symlink()
    }
    import re
    assert {p for p in production if re.search(
        r"ka_telemetry([^-]|$)", (REPO / p).read_text()
    )} == {GATEWAY_PATH}

    gateway_tree = ast.parse((REPO / GATEWAY_PATH).read_text())
    for node in ast.walk(gateway_tree):
        if isinstance(node, ast.FunctionDef):
            nested = {id(inner) for inner in ast.walk(node)}
            for other in ast.walk(gateway_tree):
                if isinstance(other, (ast.Import, ast.ImportFrom)) and id(other) in nested:
                    assert node.name == "build_telemetry"
    imports = [n for n in ast.walk(gateway_tree)
               if isinstance(n, ast.ImportFrom) and (n.module or "").startswith(PACKAGE)]
    assert len(imports) == 1
    assert not [n for n in gateway_tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
                and PACKAGE in ast.unparse(n)]

    for relative in production:
        tree = ast.parse((REPO / relative).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & SIX_OLD_MODULES, relative
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in SIX_OLD_MODULES, relative
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    assert "run_usage" not in ast.unparse(base), relative
                    assert PACKAGE not in ast.unparse(base), relative

    private = [line for line in git_lines("grep", "-n", "-F", "_attr(", "--", "*.py")
               if line.split(":")[0] in production - {GATEWAY_PATH}]
    assert private == []
    calls = [n for n in ast.walk(gateway_tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "_attr"]
    assert len(calls) == 1


