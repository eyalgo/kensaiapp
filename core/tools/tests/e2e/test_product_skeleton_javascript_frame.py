"""Contract tests for `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`.

**The model was the `seeds-from-product-docs` launcher**, read 2026-09-02 and removed 2026-09-25, for
the argument surface and card resolution this launcher shares with every sibling: `--instance-root`
first, one positional that is a PROJECT NAME (never a path — the shape check is the exact inverse
of the bare-word rule the `seeds-from-idea` launcher held until it was removed on 2026-10-24),
the project resolved through
`system/projects/<project>/project.md`, and its `Product path:` line read through the trailing HTML
comment exactly as every sibling reads it.

**The one design difference is the whole plan**
(`docs/proposals/product-skeleton-launcher/ad_hoc_plan.md`): every sibling launcher spawns a model
behind a fixed `claude --bg` prompt. This one spawns nothing. It reads the project's card and,
where the product has one, its settled `docs/SDD.md`, copies the language-and-kind trees under
`core/templates/skeleton-templates/` for the units the SDD's own § 3 table names, and exits. A
pre-units SDD retains the original language-root and part-directory behavior. No `claude`, no
`--agent`, no `--permission-mode`, no prompt, no completion watcher, no `--keep-awake`.

**A product with no `docs/SDD.md` is built from the card alone.** Each declared language's frame
lands at the folder the card's `Language roots:` names for it, or at the product root, and no part
directory is made. Only "nothing is at that path" counts as no SDD, and anything else there that
is not a file is refused.

**A product that is its own repository gets `CHANGELOG.md merge=union` in its root
`.gitattributes`.** A product inside the instance gets none, because the instance root's own
`.gitattributes` covers it.

**The templates root is overridable** via `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` — the same reason
`$WATCHER` is overridable on every sibling that spawns one: this suite builds its own fake trees
(the plan's own instruction, so the suite does not break every time a real tree changes) except in
the cases that read a real tree through the pin.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance (and its own fake skeleton-templates root, except in the cases that read a real tree
through the session pin).
"""


from __future__ import annotations
import ast
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tokenize
import tomllib
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_product_skeleton_javascript_packet import (
    JAVASCRIPT_LAYERS_1_TO_3_COMMAND,
    JAVASCRIPT_UNIT_COMMAND,
    _JAVASCRIPT_E2E_COMMAND,
)
from test_product_skeleton_shell_frame import (
    _real_root_env,
)
from test_product_skeleton import (
    run,
)



# --- the JavaScript frame, placed by the real launcher from the real templates root --------------

_JAVASCRIPT_HARNESS_TEST = "tests/unit/the-harness-runs.test.js"
_JAVASCRIPT_HARNESS_NAME = "the harness runs and can import the product"
# Node picks its default reporter by version and by whether stdout is a terminal: "When stdout is a
# TTY, the spec reporter is used by default. Otherwise, the tap reporter is used by default"
# (https://nodejs.org/docs/latest-v22.x/api/test.html § Test reporters), while v26 prints spec
# into a pipe too. Both shapes are read, so the cases hold from the packet's floor upward.
_NODE_RESULT_LINES = (
    re.compile(r"^\s*(?P<mark>✔|✖) (?P<name>.+?) \(\d[\d.]*ms\)$"),
    re.compile(r"^\s*(?P<mark>ok|not ok) \d+ - (?P<name>.+?)(?: # .*)?$"),
)
_NODE_PASS_MARKS = {"✔", "ok"}
_NODE_SUMMARY_LINE = re.compile(r"^(?:ℹ|#) (?P<key>tests|pass|fail) (?P<count>\d+)$")


def _node_results(output):
    """Each named result the runner printed, as `{name: {passed, ...}}`."""
    results = {}
    for line in output.splitlines():
        for shape in _NODE_RESULT_LINES:
            found = shape.match(line)
            if found:
                passed = found["mark"] in _NODE_PASS_MARKS
                results.setdefault(found["name"], set()).add(passed)
    return results


def _node_summary(output):
    matches = (_NODE_SUMMARY_LINE.match(line) for line in output.splitlines())
    return {found["key"]: int(found["count"]) for found in matches if found}


def _a_placed_javascript_frame(run):
    """A card declaring only JavaScript, no SDD, and a real run that places the real tree."""
    run.project("example-product", languages="JavaScript", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    result = run("example-product", use_env=_real_root_env(run))
    assert result.returncode == 0, result.stderr
    assert (product / _JAVASCRIPT_HARNESS_TEST).is_file()
    return product


# A real tool the test runs is given settings the test wrote, never the machine's
# (testing_doctrine.md § A test at layer 2 or 5 waits on the event). So every `NODE_*` and
# `npm_config_*` variable is dropped, npm reading the latter in any case, with `FORCE_COLOR`:
# each changes what node or npm runs or prints, and an inherited `NODE_TEST_CONTEXT` makes
# `node --test` run no file and exit 0.
_INHERITED_NODE_SETTINGS = ("NODE_", "NPM_CONFIG_")


def _node_env():
    return {
        name: value
        for name, value in os.environ.items()
        if name != "FORCE_COLOR" and not name.upper().startswith(_INHERITED_NODE_SETTINGS)
    }


def _run_node_command(cwd, command):
    """A pack command with `shell=False`, so `node` receives each glob unexpanded."""
    return subprocess.run(
        shlex.split(command), cwd=str(cwd), capture_output=True, text=True, env=_node_env()
    )


def _run_npm(run, product, *args):
    """`npm` in the placed product, with no update check, and its cache, logs and HOME in the
    test's own folder, so it reaches no network and writes nowhere else."""
    scratch = Path(run.env["HOME"]).parent / "npm"
    env = _node_env()
    env.update(
        HOME=run.env["HOME"],
        npm_config_update_notifier="false",
        npm_config_cache=str(scratch / "cache"),
        npm_config_logs_dir=str(scratch / "logs"),
    )
    return subprocess.run(
        ["npm", *args], cwd=str(product), capture_output=True, text=True, env=env
    )


def _add_javascript_test(product, folder, name, *, fails=False):
    body = "assert.fail('written to fail')" if fails else "assert.ok(true)"
    path = product / folder / f"{name.replace(' ', '-')}.test.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "import assert from 'node:assert/strict'\n"
        "import { test } from 'node:test'\n\n"
        f"test('{name}', () => {{\n  {body}\n}})\n"
    )


def _installed_leftovers(product):
    return [name for name in ("package-lock.json", "node_modules") if (product / name).exists()]


def test_a_real_javascript_card_with_no_sdd_lists_the_harness_test_on_a_dry_run(run):
    run.project("example-product", languages="JavaScript", slug="example-product")
    run.product_root().mkdir(parents=True, exist_ok=True)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would create:" in result.stdout
    listed = result.stdout.split("DRY RUN — would create:", 1)[1].splitlines()
    assert f"  file: {_JAVASCRIPT_HARNESS_TEST}" in listed
    assert "  file: tests/the-harness-runs.test.js" not in listed


def test_a_real_run_places_the_javascript_frame_and_its_scripts_pass(run):
    run.project("example-product", languages="JavaScript", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    assert _installed_leftovers(product) == []

    placed = run("example-product", use_env=_real_root_env(run))

    assert placed.returncode == 0, placed.stderr
    assert "Copied JavaScript tree." in placed.stdout
    assert (product / _JAVASCRIPT_HARNESS_TEST).is_file()
    assert not (product / "tests/the-harness-runs.test.js").exists()
    manifest = json.loads((product / "package.json").read_text())
    assert manifest["scripts"]["test"] == JAVASCRIPT_LAYERS_1_TO_3_COMMAND
    assert manifest["scripts"]["test:e2e"] == _JAVASCRIPT_E2E_COMMAND
    assert manifest["dependencies"] == {}
    assert _installed_leftovers(product) == []

    suite = _run_npm(run, product, "test")
    end_to_end = _run_npm(run, product, "run", "test:e2e")

    assert suite.returncode == 0, suite.stdout + suite.stderr
    assert _node_results(suite.stdout)[_JAVASCRIPT_HARNESS_NAME] == {True}, suite.stdout
    assert end_to_end.returncode == 0, end_to_end.stdout + end_to_end.stderr
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_the_harness_test_alone(run):
    product = _a_placed_javascript_frame(run)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, result.stdout
    assert _node_summary(result.stdout) == {"tests": 1, "pass": 1, "fail": 0}, result.stdout
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_no_layer_2_3_or_5_test(run):
    product = _a_placed_javascript_frame(run)
    outside = {
        "tests/integration": "an integration probe",
        "tests/application": "an application probe",
        "tests/e2e": "an end to end probe",
    }
    for folder, name in outside.items():
        _add_javascript_test(product, folder, name, fails=True)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout)[_JAVASCRIPT_HARNESS_NAME] == {True}, result.stdout
    for name in outside.values():
        assert name not in result.stdout + result.stderr, name


def test_npm_test_runs_layers_1_to_3_and_the_unit_command_runs_layer_1_alone(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/unit", "a unit probe")
    _add_javascript_test(product, "tests/integration", "an integration probe")
    _add_javascript_test(product, "tests/application", "an application probe")

    suite = _run_npm(run, product, "test")
    unit = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert suite.returncode == 0, suite.stdout + suite.stderr
    ran = _node_results(suite.stdout)
    for name in (
        _JAVASCRIPT_HARNESS_NAME,
        "a unit probe",
        "an integration probe",
        "an application probe",
    ):
        assert ran.get(name) == {True}, (name, suite.stdout)
    assert unit.returncode == 0, unit.stdout + unit.stderr
    assert _node_results(unit.stdout) == {
        _JAVASCRIPT_HARNESS_NAME: {True},
        "a unit probe": {True},
    }, unit.stdout
    for name in ("an integration probe", "an application probe"):
        assert name not in unit.stdout + unit.stderr, name
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_prefixed_from_above_the_product(run):
    product = _a_placed_javascript_frame(run)
    words = [
        f"{product.name}/{word}" if word.startswith("tests/") else word
        for word in shlex.split(JAVASCRIPT_UNIT_COMMAND)
    ]

    result = _run_node_command(product.parent, shlex.join(words))

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, result.stdout


def test_npm_test_does_not_run_a_layer_5_test(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/e2e", "an end to end probe", fails=True)

    result = _run_npm(run, product, "test")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "an end to end probe" not in result.stdout + result.stderr
    assert _installed_leftovers(product) == []


def test_a_failing_javascript_unit_test_fails_the_unit_command_and_is_named_failed(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/unit", "a failing unit probe", fails=True)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode != 0, result.stdout + result.stderr
    ran = _node_results(result.stdout)
    assert ran["a failing unit probe"] == {False}, result.stdout
    assert ran[_JAVASCRIPT_HARNESS_NAME] == {True}, result.stdout


def test_npm_test_fails_and_names_a_failing_layer_2_or_3_test(run):
    """The layers-1–3 command exits non-zero when a test it runs fails (CP-667), so a red layer 2
    or layer 3 stops `npm test` rather than passing unseen."""
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/integration", "a failing integration probe", fails=True)
    _add_javascript_test(product, "tests/application", "a failing application probe", fails=True)

    suite = _run_npm(run, product, "test")

    assert suite.returncode != 0, suite.stdout + suite.stderr
    ran = _node_results(suite.stdout)
    assert ran.get("a failing integration probe") == {False}, suite.stdout
    assert ran.get("a failing application probe") == {False}, suite.stdout
    assert ran.get(_JAVASCRIPT_HARNESS_NAME) == {True}, suite.stdout


def test_the_javascript_commands_take_no_node_or_npm_setting_from_the_machine(run, monkeypatch):
    """A real tool the test runs is given settings the test wrote, never the machine's
    (`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event…*). Under an inherited
    `NODE_TEST_CONTEXT` `node --test` runs no file and exits 0, which would pass every case here
    that proves a test was not run; an inherited npm setting changes how `npm test` runs."""
    product = _a_placed_javascript_frame(run)
    monkeypatch.setenv("NODE_TEST_CONTEXT", "child")
    monkeypatch.setenv("npm_config_script_shell", "/usr/bin/false")

    unit = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)
    suite = _run_npm(run, product, "test")

    assert unit.returncode == 0, unit.stdout + unit.stderr
    assert _node_results(unit.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, unit.stdout
    assert suite.returncode == 0, suite.stdout + suite.stderr
    assert _node_results(suite.stdout).get(_JAVASCRIPT_HARNESS_NAME) == {True}, suite.stdout
