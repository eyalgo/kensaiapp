"""Pin preparation and re-execution tests."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
import pytest
import pin
from testing.pin_run_scenes import _base_env, _init_pin_run_host, _pin_lines, _recorded, _run_stub


# New-pin preparation: the runner is a collaborator of the real pin_run.sh. Its wrapper records
# when preparation is requested and observes the environment before pin.py env can create one.
_PREPARATION_RUNNER = """#!/usr/bin/env bash
set -euo pipefail
runner_dir="$(cd -P "$(dirname "$0")" && pwd)"
root="$(cd "$runner_dir/../.." && pwd)"
if [ "${2:-}" = "make" ] && [ -n "${SNAPSHOT_FAILURE:-}" ]; then
  echo snapshot-refused >&2
  exit "$SNAPSHOT_FAILURE"
elif [ "${1:-}" = "--prepare-pin" ]; then
  printf 'prepare|%s|%s\n' "$root" "$2" >> "$PREPARATION_LOG"
  if [ -n "${PREPARATION_FAILURE:-}" ]; then
    echo preparation-refused >&2
    exit "$PREPARATION_FAILURE"
  fi
elif [ "${2:-}" = "env" ]; then
  if [ -x "$root/.venv/bin/python" ]; then ready=ready; else ready=missing; fi
  printf 'env|%s|%s\n' "$root" "$ready" >> "$PREPARATION_LOG"
fi
exec "$runner_dir/preparation_real_runner.sh" "$@"
"""


def _preparation_world(tmp_path: Path):
    host = tmp_path / "source host"
    stub = _init_pin_run_host(host)
    tools = host / "core" / "tools"
    shutil.copy2(tools / "locked_python.sh", tools / "preparation_real_runner.sh")
    (tools / "locked_python.sh").write_text(_PREPARATION_RUNNER)
    pins = tmp_path / "pins"
    pins.mkdir()
    record = tmp_path / "body-record"
    env = _base_env(tmp_path, pins, record)
    env["PREPARATION_LOG"] = str(tmp_path / "preparation-log")
    result = subprocess.run(
        [str(tools / "locked_python.sh"), "-c", "pass"], env=env,
        cwd=tmp_path, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    return host, stub, pins, record, env


def _full_probe(tmp_path: Path, env: dict):
    from test_locked_python import _forwarding_python3

    env["PATH"], log = _forwarding_python3(tmp_path)
    store = tmp_path / "managed-store"
    store.mkdir()
    env["UV_PYTHON_INSTALL_DIR"] = str(store)
    return log, store


def _assert_prepared_launch(result, host, pins, record, env, probe, store):
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert record.exists(), "the re-executed launch body must finish"
    new = Path(_recorded(record)["kensaiapp_pin"])
    assert _pin_lines(result) == [f"Pin: {new} (new)"]
    assert result.stdout == f"Pin: {new} (new)\n"
    lines = Path(env["PREPARATION_LOG"]).read_text().splitlines()
    assert lines == [f"prepare|{host.resolve()}|{new}", f"env|{new}|ready"]
    parents = probe.read_text().splitlines() if probe.exists() else []
    assert not [line for line in parents if str(new) in line
                or "core/launchers/" in line or "core/tools/" in line], parents
    assert list(store.iterdir()) == []
    versions = []
    for root in (host, new):
        versions.append(subprocess.run(
            [str(root / ".venv" / "bin" / "python"), "--version"],
            capture_output=True, text=True, check=True,
        ).stdout)
    assert versions[0] == versions[1]
    assert not (new / ".venv").is_symlink()
    assert (new / ".venv").resolve() != (host / ".venv").resolve()
    return new


def test_first_launch_prepares_its_new_pin_before_reexec(tmp_path):
    host, stub, pins, record, env = _preparation_world(tmp_path)
    probe, store = _full_probe(tmp_path, env)
    result = _run_stub(stub, tmp_path, env, "first")
    _assert_prepared_launch(result, host, pins, record, env, probe, store)


@pytest.mark.parametrize("entry", ["inside-pin", "host-with-pin"])
def test_changed_host_renewal_prepares_from_the_selected_host(tmp_path, entry):
    host, _, pins, record, env = _preparation_world(tmp_path)
    made = pin.make(host, pins)
    # Existing pins can be used directly: establish their environment before the measured renewal.
    prepared = subprocess.run(
        [str(host / "core/tools/preparation_real_runner.sh"), "--prepare-pin", str(made.root)],
        env=env, text=True, capture_output=True,
    )
    assert prepared.returncode == 0, prepared.stderr
    (host / "core/tools/changed.txt").write_text("new host content")
    env["KENSAIAPP_PIN"] = str(made.root)
    origin = made.root if entry == "inside-pin" else host
    stub = origin / "core/launchers/renewing/launcher.sh"
    probe, store = _full_probe(tmp_path, env)
    result = _run_stub(stub, tmp_path, env, entry)
    new = _assert_prepared_launch(result, host, pins, record, env, probe, store)
    assert new != made.root
    assert _recorded(record)["cwd"] == str(tmp_path.resolve())


@pytest.mark.parametrize("renew", [False, True])
def test_new_pin_runs_the_hosts_python_without_installing_another(tmp_path, renew):
    host, stub, pins, record, env = _preparation_world(tmp_path)
    if renew:
        made = pin.make(host, pins)
        (host / "core/tools/changed.txt").write_text("changed")
        env["KENSAIAPP_PIN"] = str(made.root)
        stub = host / "core/launchers/renewing/launcher.sh"
    probe, store = _full_probe(tmp_path, env)
    result = _run_stub(stub, tmp_path, env)
    _assert_prepared_launch(result, host, pins, record, env, probe, store)


@pytest.mark.parametrize("entry", ["first", "inside-pin", "host-with-pin"])
def test_failed_preparation_stops_before_announcement_and_launch(tmp_path, entry):
    host, stub, pins, record, env = _preparation_world(tmp_path)
    if entry != "first":
        made = pin.make(host, pins)
        (host / "core/tools/changed.txt").write_text("changed")
        env["KENSAIAPP_PIN"] = str(made.root)
        origin = made.root if entry == "inside-pin" else host
        stub = origin / "core/launchers/renewing/launcher.sh"
    env["PREPARATION_FAILURE"] = "37"
    result = _run_stub(stub, tmp_path, env)
    assert (result.returncode, result.stdout, result.stderr) == (37, "", "preparation-refused\n")
    assert not record.exists()
    lines = Path(env["PREPARATION_LOG"]).read_text().splitlines()
    assert len(lines) == 1 and lines[0].startswith(f"prepare|{host.resolve()}|")
    assert len(list(pins.iterdir())) == (1 if entry == "first" else 2)


@pytest.mark.parametrize("entry", ["existing", "dry-run", "host-gone"])
def test_existing_pin_dry_run_and_continuation_do_not_prepare_again(tmp_path, entry):
    host, _, pins, record, env = _preparation_world(tmp_path)
    made = pin.make(host, pins)
    prepared = subprocess.run(
        [str(host / "core/tools/preparation_real_runner.sh"), "--prepare-pin", str(made.root)],
        env=env, text=True, capture_output=True,
    )
    assert prepared.returncode == 0, prepared.stderr
    stub = made.root / "core/launchers/renewing/launcher.sh"
    env["KENSAIAPP_PIN"] = str(made.root)
    args = []
    if entry == "dry-run":
        (host / "core/tools/changed.txt").write_text("changed")
        args = ["--dry-run"]
    elif entry == "host-gone":
        shutil.rmtree(host)
    env["PREPARATION_FAILURE"] = "37"
    result = _run_stub(stub, tmp_path, env, *args)
    assert result.returncode == 0, result.stderr
    log = Path(env["PREPARATION_LOG"])
    lines = log.read_text().splitlines() if log.exists() else []
    assert not [line for line in lines if line.startswith("prepare|")]
    assert len(list(pins.iterdir())) == 1
    if entry == "host-gone":
        assert "is gone — keeping the pin" in result.stderr
        assert record.exists()
    elif entry == "existing":
        assert record.exists() and result.stderr == ""
    else:
        assert result.stdout == f"Pin: a new pin of {host.resolve()}\n"
        assert record.exists(), "pin_enter returns to its caller on a dry run"


@pytest.mark.parametrize("renew", [False, True])
def test_new_pin_preserves_launch_streams_arguments_status_and_child_environment(tmp_path, renew):
    host, stub, pins, record, env = _preparation_world(tmp_path)
    suffix = '\ncat; printf "body-err\\n" >&2; exit 23\n'
    stub.write_text(stub.read_text() + suffix)
    renewing = host / "core/launchers/renewing/launcher.sh"
    renewing.write_text(renewing.read_text() + suffix)
    if renew:
        made = pin.make(host, pins)
        (host / "core/tools/changed.txt").write_text("changed")
        env["KENSAIAPP_PIN"] = str(made.root)
        stub = renewing
    env.update({"VIRTUAL_ENV": "/caller/environment", "UV": "caller-uv",
                "UV_RUN_RECURSION_DEPTH": "1", "STUB_CHILD_ENV_FILE": str(tmp_path / "child-env")})
    result = subprocess.run(
        ["/bin/bash", str(stub), "one", "two words"], cwd=tmp_path,
        input="stdin-payload", capture_output=True, text=True, env=env,
    )
    new = Path(_recorded(record)["kensaiapp_pin"])
    assert result.returncode == 23
    assert result.stdout == f"Pin: {new} (new)\nstdin-payload"
    assert result.stderr == "body-err\n"
    assert _recorded(record)["argv"] == "one two words"
    assert _recorded(record)["cwd"] == str(tmp_path.resolve())
    child = dict(line.split("=", 1) for line in Path(env["STUB_CHILD_ENV_FILE"]).read_text()
                 .splitlines() if "=" in line)
    for name in ("PATH", "VIRTUAL_ENV", "UV", "UV_RUN_RECURSION_DEPTH"):
        assert child[name] == env[name]
    assert not any(name.startswith("KENSAIAPP_CALLER_") for name in child)
    assert str(new / ".venv/bin") not in child["PATH"].split(os.pathsep)
    assert len([line for line in Path(env["PREPARATION_LOG"]).read_text().splitlines()
                if line.startswith("prepare|")]) == 1


@pytest.mark.parametrize("entry", ["first", "inside-pin"])
def test_snapshot_failure_stops_before_preparation(tmp_path, entry):
    host, stub, pins, record, env = _preparation_world(tmp_path)
    if entry == "inside-pin":
        made = pin.make(host, pins)
        (host / "core/tools/changed.txt").write_text("changed")
        env["KENSAIAPP_PIN"] = str(made.root)
        stub = made.root / "core/launchers/renewing/launcher.sh"
    env["SNAPSHOT_FAILURE"] = "29"

    result = _run_stub(stub, tmp_path, env)

    assert (result.returncode, result.stdout, result.stderr) == (29, "", "snapshot-refused\n")
    assert not Path(env["PREPARATION_LOG"]).exists()
    assert not record.exists()
    assert len(list(pins.iterdir())) == (0 if entry == "first" else 1)
