"""Explicit legacy entry point; normal collection uses the owning layer files."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def pytest_generate_tests(metafunc):
    # Workers receive collection args through Config, not through the launcher's sys.argv.
    # https://docs.pytest.org/en/stable/how-to/parametrize.html#basic-pytest-generate-tests-example
    requested = metafunc.config.args
    if not any(Path(arg.split("::")[0]).resolve() == Path(__file__).resolve()
               for arg in requested):
        pytest.skip("Legacy aliases are collected through their owning layer modules",
                    allow_module_level=True)


_tests = Path(__file__).resolve().parents[3] / "tests"
for _layer, _name in (
    ("unit", "test_code_quality_shellmetrics"),
    ("integration", "test_shellmetrics_real"),
    ("architecture", "test_shellmetrics_pins"),
):
    _spec = importlib.util.spec_from_file_location(_name, _tests / _layer / f"{_name}.py")
    _module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_module)
    globals().update({name: value for name, value in vars(_module).items()
                      if name.startswith("test_")})
