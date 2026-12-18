"""Layer-2 tests of the satellite's own `settings.local.json` the spawner writes.

WHY THIS FILE EXISTS: these tests sat in `test_spawn_satellite.py`, a file far over its test file
budget, which the rename of the commit builder had to touch. The section moved here with every
assertion unchanged. The `host` fixture and the `_plan` helper the rest of the spawner's suite
shares stay in `test_spawn_satellite.py`, and this file imports them from there.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import spawn_satellite
from test_spawn_satellite import _plan, host  # noqa: F401  (host is a fixture the tests request)


def test_settings_local_written_fresh_with_empty_allow(host: Path):
    plan = _plan(host)
    spawn_satellite.spawn(plan, check=False)

    data = json.loads((plan.satellite / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert data["permissions"]["allow"] == []


def test_settings_local_grants_absolute_product_path(host: Path, tmp_path: Path):
    product = tmp_path / "external-product"
    plan = _plan(host, project="demo", product_path=str(product))
    spawn_satellite.spawn(plan, check=False)

    data = json.loads((plan.satellite / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert data["permissions"]["additionalDirectories"] == [os.path.normpath(str(product))]


def test_settings_local_empty_directories_for_relative_product_path(host: Path):
    plan = _plan(host, project="demo", product_path="products/demo")
    spawn_satellite.spawn(plan, check=False)

    data = json.loads((plan.satellite / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert data["permissions"]["additionalDirectories"] == []


def test_hosts_settings_local_is_never_read(host: Path):
    (host / ".claude" / "settings.local.json").write_text('{"permissions": {"allow": ["poison"]}}\n')
    plan = _plan(host)
    spawn_satellite.spawn(plan, check=False)

    data = json.loads((plan.satellite / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert data["permissions"]["allow"] == []


def test_check_writes_nothing_for_task_5(host: Path):
    plan = _plan(host)
    spawn_satellite.spawn(plan, check=True)

    assert not (plan.satellite / ".claude" / "settings.local.json").exists()
