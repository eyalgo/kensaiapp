"""Proof that the `core/tools/` and `core/launchers/` suites have one hang limit, and that a guard
keeps it (`hang_limit_guard.py`).

This file never imports `hang_limit_guard` at the top: a top-level import would be a collection
error wherever the guard is absent, and each test here has to fail by an assertion of its own
there. A test reaches the guard through `sys.modules`, or imports it inside its own body.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

# How long the planted-hang test waits on its small run. It is below the suites' own limit, so a
# run with no working limit fails this test by its own wait.
_CHILD_WAIT_SECONDS = 60
# The limit of the small run the planted-hang test starts, in its own config.
_SMALL_RUN_LIMIT_SECONDS = 3

_PLANTED_TESTS = '''\
import time


def test_hangs():
    while True:
        time.sleep(0.1)


def test_passes_first():
    assert True


def test_passes_second():
    assert True
'''


def _child_environment(home: Path) -> dict[str, str]:
    """The environment a started pytest run gets: nothing inherited from this run, so no
    `PYTEST_ADDOPTS` or `PYTEST_TIMEOUT` sets its state and no `.pyc` lands in the tree."""
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _end_process_group(process: subprocess.Popen) -> None:
    """End every member of the process group `process` leads, and reap `process`."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass  # the group already exited; macOS reports a finished group as EPERM
    process.wait()


def _outcomes(junit_file: Path) -> dict[str, str]:
    """Each test case of a junit file mapped to `passed`, or `failed: <the failure message>`."""
    outcomes = {}
    for case in ElementTree.parse(junit_file).getroot().iter("testcase"):
        failure = case.find("failure")
        outcomes[case.get("name")] = (
            "passed" if failure is None else f"failed: {failure.get('message')}"
        )
    return outcomes


def test_a_planted_hanging_test_is_failed_by_the_limit_and_the_others_pass(tmp_path):
    project = tmp_path / "small_run"
    project.mkdir()
    (project / "pytest.ini").write_text(
        "[pytest]\n"
        "addopts = -n 32 -p no:cacheprovider\n"
        f"timeout = {_SMALL_RUN_LIMIT_SECONDS}\n"
    )
    (project / "test_planted.py").write_text(_PLANTED_TESTS)
    junit_file = tmp_path / "small_run.xml"

    process = subprocess.Popen(
        [sys.executable, "-m", "pytest", f"--junitxml={junit_file}"],
        cwd=project,
        env=_child_environment(tmp_path),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        try:
            output, _ = process.communicate(timeout=_CHILD_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            _end_process_group(process)
            output, _ = process.communicate()
            raise AssertionError(
                f"the small run was still going after {_CHILD_WAIT_SECONDS} seconds, so no limit "
                f"ended its hanging test:\n{output}"
            ) from None
    finally:
        _end_process_group(process)

    outcomes = _outcomes(junit_file)
    assert set(outcomes) == {"test_hangs", "test_passes_first", "test_passes_second"}, output
    assert outcomes["test_hangs"].startswith("failed:"), output
    assert "Timeout" in outcomes["test_hangs"], output
    assert outcomes["test_passes_first"] == "passed", output
    assert outcomes["test_passes_second"] == "passed", output


def _guard():
    """The guard module, imported inside the test that uses it: where it is absent, that test
    fails here by its own import and the file still collects."""
    import hang_limit_guard

    return hang_limit_guard


def _item(guard, node_id, limit_seconds, *, func_only=False):
    return guard.ItemLimit(node_id=node_id, limit_seconds=limit_seconds, func_only=func_only)


def test_judge_accepts_a_run_where_all_three_conditions_hold():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    items = [_item(guard, "core/tools/test_a.py::test_one", fixed)]

    assert guard.judge(plugin_loaded=True, items=items, fixed_seconds=fixed) is None


def test_judge_accepts_many_items_that_all_carry_the_fixed_value():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    items = [
        _item(guard, "core/tools/test_a.py::test_one", fixed),
        _item(guard, "core/tools/test_b.py::test_two[x]", fixed),
        _item(guard, "core/launchers/test_c.py::test_three", fixed),
    ]

    assert guard.judge(plugin_loaded=True, items=items, fixed_seconds=fixed) is None


def test_judge_accepts_a_float_limit_equal_to_the_fixed_value():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    items = [_item(guard, "core/tools/test_a.py::test_one", float(fixed))]

    assert guard.judge(plugin_loaded=True, items=items, fixed_seconds=fixed) is None


def test_judge_accepts_an_empty_item_list_when_the_plugin_is_loaded():
    guard = _guard()

    assert guard.judge(
        plugin_loaded=True, items=[], fixed_seconds=guard.FIXED_LIMIT_SECONDS
    ) is None


def test_the_conditions_are_numbered_one_two_three():
    guard = _guard()

    assert [condition.value for condition in guard.Condition] == [1, 2, 3]


def test_the_refusal_text_names_each_failed_condition_once():
    guard = _guard()
    refusal = guard.Refusal(
        failed=(guard.Condition(1), guard.Condition(3)), differing=()
    )

    text = guard.refusal_text(refusal, guard.FIXED_LIMIT_SECONDS)

    assert text.count("condition 1") == 1
    assert text.count("condition 3") == 1
    assert "condition 2" not in text


def test_the_refusal_text_names_each_differing_test_with_its_limit_and_the_fixed_value():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    refusal = guard.Refusal(
        failed=(guard.Condition(2),),
        differing=(
            _item(guard, "core/tools/test_a.py::test_one", fixed + 1),
            _item(guard, "core/tools/test_b.py::test_two[x]", fixed + 2.5),
        ),
    )

    lines = guard.refusal_text(refusal, fixed).splitlines()

    assert (
        f"core/tools/test_a.py::test_one — limit {fixed + 1} seconds, fixed value {fixed} seconds"
        in lines
    )
    assert (
        f"core/tools/test_b.py::test_two[x] — limit {fixed + 2.5} seconds, "
        f"fixed value {fixed} seconds"
    ) in lines


def test_the_refusal_text_writes_none_for_a_test_with_no_limit():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    refusal = guard.Refusal(
        failed=(guard.Condition(2),),
        differing=(_item(guard, "core/tools/test_a.py::test_one", None),),
    )

    lines = guard.refusal_text(refusal, fixed).splitlines()

    assert f"core/tools/test_a.py::test_one — limit none, fixed value {fixed} seconds" in lines


def test_the_refusal_text_gives_the_remedy_only_when_the_plugin_was_loaded():
    guard = _guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    differing = (_item(guard, "core/tools/test_a.py::test_one", None),)
    plugin_loaded = guard.Refusal(failed=(guard.Condition(2),), differing=differing)
    plugin_missing = guard.Refusal(
        failed=(guard.Condition(1), guard.Condition(2)), differing=differing
    )

    with_remedy = guard.refusal_text(plugin_loaded, fixed)
    without_remedy = guard.refusal_text(plugin_missing, fixed)

    assert "PYTEST_TIMEOUT" in with_remedy
    assert "PYTEST_TIMEOUT" not in without_remedy
    assert "with the plugin not loaded" in without_remedy


# What the proof tests below start a run over: a small, fast file of this folder that starts no
# pytest run of its own (a target that did would recurse wherever the guard is absent), and one
# launcher test.
_TOOLS_FOLDER = Path(__file__).resolve().parent
COMPANION_FILE = _TOOLS_FOLDER / "test_companion_items.py"
LAUNCHER_TEST_ID = (
    f"{_TOOLS_FOLDER.parent / 'launchers' / 'test_conftest_guards.py'}"
    "::test_the_launcher_suites_inherit_the_telemetry_guard"
)
_RUN_WAIT_SECONDS = 120
_GUARD_MODULE = "hang_limit_guard"
_COLLECTED_ID = re.compile(r"^\S+\.py::\S")

# A `-p` module that gives every collected test a `timeout` marker, after every other plugin has
# run its own collection hook, as a marker added late is the one the guard must still see.
MARKER_ON_EVERY_TEST = '''\
import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.timeout({limit}))
'''

# One test carries a marker equal to the fixed value, another a marker that names only a method
# and so leaves the limit to the shared config.
_MARKER_EQUAL_OR_WITHOUT_A_VALUE = '''\
import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    items[0].add_marker(pytest.mark.timeout({fixed}))
    items[1].add_marker(pytest.mark.timeout(method="signal"))
'''


@dataclass(frozen=True)
class PytestRun:
    """A pytest run a proof test started: how it ended, what it printed, and its junit file."""

    returncode: int
    output: str
    junit_file: Path

    def executed_cases(self) -> list[str]:
        """Every test case the run's junit file holds, as `classname::name`."""
        root = ElementTree.parse(self.junit_file).getroot()
        return [f"{case.get('classname')}::{case.get('name')}" for case in root.iter("testcase")]


def run_pytest(tmp_path, *arguments, label, plugin_source=None):
    """Start `sys.executable -m pytest <arguments>` in a folder of its own under `tmp_path`.

    The run gets a built environment, `-p no:cacheprovider`, and its junit file under `tmp_path`,
    so it writes nothing inside the repository's tree. `plugin_source`, when given, is a module
    the run loads with `-p`.
    """
    folder = tmp_path / label
    folder.mkdir()
    environment = _child_environment(tmp_path)
    plugin_arguments = []
    if plugin_source is not None:
        plugin_folder = folder / "plugin"
        plugin_folder.mkdir()
        (plugin_folder / "marker_plugin.py").write_text(plugin_source)
        environment["PYTHONPATH"] = str(plugin_folder)
        plugin_arguments = ["-p", "marker_plugin"]
    junit_file = folder / "run.xml"
    process = subprocess.Popen(
        [
            sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
            f"--junitxml={junit_file}", *plugin_arguments, *arguments,
        ],
        cwd=folder,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=_RUN_WAIT_SECONDS)
    finally:
        _end_process_group(process)
    return PytestRun(process.returncode, output, junit_file)


def collected_ids(tmp_path, target, *, label="collect"):
    """The ids pytest prints for the tests of `target`, read from a run that only collects."""
    run = run_pytest(tmp_path, "--collect-only", "-q", "-n", "0", str(target), label=label)
    assert run.returncode == 0, run.output
    ids = [line for line in run.output.splitlines() if _COLLECTED_ID.match(line)]
    assert ids, run.output
    return ids


def loaded_guard():
    """The guard module this run's own bootstrap loaded, or a failure saying it did not."""
    assert _GUARD_MODULE in sys.modules, (
        "the hang-limit guard is not loaded in this run: no conftest of this suite imported it"
    )
    return sys.modules[_GUARD_MODULE]


def assert_guard_is_active_in(request):
    """The guard's hook is registered in `request`'s own session, and this test's own effective
    limit equals the fixed value."""
    guard = loaded_guard()
    hook_function = getattr(guard, "pytest_collection_modifyitems", None)
    registered = request.config.pluginmanager.hook.pytest_collection_modifyitems.get_hookimpls()
    assert hook_function is not None and any(
        implementation.function is hook_function for implementation in registered
    ), "the guard's hook is not among this session's collection hooks"
    timeout_plugin = request.config.pluginmanager.get_plugin("timeout")
    assert timeout_plugin is not None, "the pytest-timeout plugin is not loaded in this session"
    assert timeout_plugin._get_item_settings(request.node).timeout == guard.FIXED_LIMIT_SECONDS


def assert_refused_before_any_test(run, *, target_name, named, not_named=()):
    """`run` was refused: non-zero exit, none of `target_name`'s tests in its own junit file, each
    condition in `named` named in its output and none in `not_named`."""
    assert run.returncode != 0, run.output
    assert not [case for case in run.executed_cases() if target_name in case], run.output
    for number in named:
        assert f"condition {number}" in run.output, run.output
    for number in not_named:
        assert f"condition {number}" not in run.output, run.output


def assert_rows_name_each_test(run, ids, *, limit, fixed):
    """Every id of `ids` is named in `run`'s output beside `limit` and the fixed value."""
    for node_id in ids:
        row = f"{node_id} — limit {limit} seconds, fixed value {fixed} seconds"
        assert row in run.output, run.output


def test_the_guard_is_active_in_a_run_of_core_tools(request):
    assert_guard_is_active_in(request)


def test_a_marker_that_differs_from_the_fixed_value_refuses_a_run_of_core_tools(tmp_path):
    guard = loaded_guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    ids = collected_ids(tmp_path, COMPANION_FILE)

    run = run_pytest(
        tmp_path, "-n", "2", str(COMPANION_FILE), label="marker",
        plugin_source=MARKER_ON_EVERY_TEST.format(limit=fixed + 1),
    )

    assert_refused_before_any_test(
        run, target_name="test_companion_items", named=(2,), not_named=(1, 3)
    )
    assert_rows_name_each_test(run, ids, limit=fixed + 1, fixed=fixed)


def test_a_run_without_the_timeout_plugin_is_refused_naming_condition_one(tmp_path):
    loaded_guard()

    run = run_pytest(
        tmp_path, "-p", "no:timeout", "-n", "0", str(COMPANION_FILE), label="no_plugin"
    )

    assert_refused_before_any_test(run, target_name="test_companion_items", named=(1,))


def test_a_run_with_a_different_limit_is_refused_naming_condition_two_and_each_test(tmp_path):
    guard = loaded_guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    ids = collected_ids(tmp_path, COMPANION_FILE)

    run = run_pytest(
        tmp_path, "-o", f"timeout={fixed + 1}", "-n", "0", str(COMPANION_FILE), label="other_limit"
    )

    assert_refused_before_any_test(
        run, target_name="test_companion_items", named=(2,), not_named=(1, 3)
    )
    assert_rows_name_each_test(run, ids, limit=fixed + 1, fixed=fixed)


def test_a_run_with_func_only_on_is_refused_naming_condition_three(tmp_path):
    loaded_guard()

    run = run_pytest(
        tmp_path, "-o", "timeout_func_only=true", "-n", "0", str(COMPANION_FILE),
        label="func_only",
    )

    assert_refused_before_any_test(
        run, target_name="test_companion_items", named=(3,), not_named=(1, 2)
    )


def test_a_marker_equal_to_the_fixed_value_or_with_no_value_is_not_refused(tmp_path):
    guard = loaded_guard()

    run = run_pytest(
        tmp_path, "--collect-only", "-n", "0", str(COMPANION_FILE), label="accepted",
        plugin_source=_MARKER_EQUAL_OR_WITHOUT_A_VALUE.format(fixed=guard.FIXED_LIMIT_SECONDS),
    )

    assert run.returncode == 0, run.output
    assert guard.GUARD_REPORT_ID not in run.output, run.output


def _checked_item(node_id):
    """A checked mock of one collected test, built from `pytest.Item`, carrying `node_id`."""
    item = create_autospec(pytest.Item, spec_set=True, instance=True)
    item.nodeid = node_id
    return item


def _checked_timeout_plugin():
    """A checked mock of the pytest-timeout plugin, built from the plugin module itself, and the
    plugin's own settings type. Imported inside the test that uses it: where the plugin is not
    installed, that test fails here and the file still collects."""
    import pytest_timeout

    return create_autospec(pytest_timeout, spec_set=True), pytest_timeout.Settings


def _settings(settings_type, *, timeout, func_only):
    return settings_type(
        timeout=timeout, method="signal", func_only=func_only, disable_debugger_detection=False
    )


def test_a_limit_of_zero_is_read_as_no_limit():
    guard = _guard()
    plugin, settings_type = _checked_timeout_plugin()
    plugin._get_item_settings.return_value = _settings(settings_type, timeout=0.0, func_only=False)
    item = _checked_item("tools/test_a.py::test_one")

    limits = guard.effective_limits([item], plugin)

    assert limits == [guard.ItemLimit("tools/test_a.py::test_one", None, False)]
    assert plugin._get_item_settings.mock_calls == [call(item)]


def test_each_limit_and_func_only_flag_is_read_from_the_plugins_own_resolver():
    guard = _guard()
    plugin, settings_type = _checked_timeout_plugin()
    plugin._get_item_settings.side_effect = [
        _settings(settings_type, timeout=301.0, func_only=True),
        _settings(settings_type, timeout=5.0, func_only=False),
    ]
    items = [_checked_item("tools/test_a.py::test_one"), _checked_item("tools/test_b.py::test_two")]

    limits = guard.effective_limits(items, plugin)

    assert limits == [
        guard.ItemLimit("tools/test_a.py::test_one", 301.0, True),
        guard.ItemLimit("tools/test_b.py::test_two", 5.0, False),
    ]
    assert plugin._get_item_settings.mock_calls == [call(items[0]), call(items[1])]


def test_with_no_plugin_every_test_has_no_limit_and_no_func_only_flag():
    guard = _guard()
    items = [_checked_item("tools/test_a.py::test_one")]

    assert guard.effective_limits(items, None) == [
        guard.ItemLimit("tools/test_a.py::test_one", None, False)
    ]
