"""Shared pinning fixtures for the launcher entry and start-of-run suites."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

_PIN_RUN_SH = Path(__file__).resolve().parents[1] / "pin_run.sh"
_LOCKED_PYTHON_SH = Path(__file__).resolve().parents[1] / "locked_python.sh"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_ROOT_LOCK_FILES = ("pyproject.toml", "uv.lock")
_PIN_PY = Path(__file__).resolve().parents[1] / "pin.py"
_PIN_HOST_CHANGED_PY = Path(__file__).resolve().parents[1] / "pin_host_changed.py"


def _hosts_python_version() -> str:
    """The host's `.python-version`: one line naming the minor version of the Python the suite
    runs on, so a pin finds that Python on the machine instead of downloading the repository's."""
    major, minor = sys.version_info[:2]
    return f"{major}.{minor}\n"


_STUB_LAUNCHER = """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SCRIPT_PATH="${SCRIPT_DIR}/$(basename "${BASH_SOURCE[0]}")"
CORE_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd -P)"

source "${CORE_DIR}/tools/pin_run.sh"
pin_enter "${CORE_DIR}" "${SCRIPT_PATH}" "$@" || exit $?

{
    echo "core_dir=${CORE_DIR}"
    echo "script_ran_from=${SCRIPT_PATH}"
    echo "cwd=$(pwd -P)"
    echo "argv=$*"
    echo "kensaiapp_pin=${KENSAIAPP_PIN:-}"
    echo "git_config_count=${GIT_CONFIG_COUNT:-}"
    echo "git_config_key_0=${GIT_CONFIG_KEY_0:-}"
    echo "git_config_value_0=${GIT_CONFIG_VALUE_0:-}"
} >> "${STUB_RECORD}"

if [ -n "${STUB_CHILD_ENV_FILE:-}" ]; then
    env > "${STUB_CHILD_ENV_FILE}"
fi
"""

# The same stub, entering through `pin_enter_renewing` — the entry `build-idea` alone uses.
_RENEWING_STUB_LAUNCHER = _STUB_LAUNCHER.replace(
    'pin_enter "${CORE_DIR}"', 'pin_enter_renewing "${CORE_DIR}"'
)


def _init_pin_run_host(root: Path) -> Path:
    """A throwaway host at `root` with two stub launchers that source `pin_run.sh`: the plain one
    (`core/launchers/stub/launcher.sh`) calls `pin_enter` and is returned; the renewing one
    (`core/launchers/renewing/launcher.sh`) calls `pin_enter_renewing`."""
    tools_dir = root / "core" / "tools"
    tools_dir.mkdir(parents=True)
    shutil.copy2(_PIN_PY, tools_dir / "pin.py")
    shutil.copy2(_PIN_RUN_SH, tools_dir / "pin_run.sh")
    shutil.copy2(_PIN_HOST_CHANGED_PY, tools_dir / "pin_host_changed.py")
    # The runner a launch reaches its Python through, and the root files it reads the pinned
    # Python from (two directories above itself) — which a pin copies along with `core/`.
    shutil.copy2(_LOCKED_PYTHON_SH, tools_dir / "locked_python.sh")
    for name in _ROOT_LOCK_FILES:
        shutil.copy2(_REPO_ROOT / name, root / name)
    (root / ".python-version").write_text(_hosts_python_version())

    renewing_dir = root / "core" / "launchers" / "renewing"
    renewing_dir.mkdir(parents=True)
    renewing = renewing_dir / "launcher.sh"
    renewing.write_text(_RENEWING_STUB_LAUNCHER)
    renewing.chmod(0o755)

    stub_dir = root / "core" / "launchers" / "stub"
    stub_dir.mkdir(parents=True)
    stub = stub_dir / "launcher.sh"
    stub.write_text(_STUB_LAUNCHER)
    stub.chmod(0o755)

    return stub


def _base_env(tmp_path: Path, pins_home_dir: Path, record: Path) -> dict:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "KENSAIAPP_PINS_HOME": str(pins_home_dir),
        "STUB_RECORD": str(record),
    }


def _run_stub(stub: Path, tmp_path: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(stub), *args], cwd=str(tmp_path), capture_output=True, text=True, env=env
    )


def _pin_lines(result: subprocess.CompletedProcess) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith("Pin: ")]


def _recorded(record: Path) -> dict:
    return dict(line.split("=", 1) for line in record.read_text().strip().splitlines())
