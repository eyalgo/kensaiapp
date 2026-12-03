"""Proof that the hang-limit guard is active in a run of `core/launchers/`, and refuses one there.

The runs and the checks are the ones `core/tools/test_hang_limit_guard.py` makes over its own
folder; they are imported from there, which this folder's `conftest.py` puts on `sys.path`. The
file has a name of its own because two test files of one name stop a run over both folders with a
collection error: neither folder is a package.
"""

from __future__ import annotations

from test_hang_limit_guard import (
    COMPANION_FILE,
    LAUNCHER_TEST_ID,
    MARKER_ON_EVERY_TEST,
    assert_guard_is_active_in,
    assert_refused_before_any_test,
    assert_rows_name_each_test,
    collected_ids,
    loaded_guard,
    run_pytest,
)


def test_the_guard_is_active_in_a_run_of_core_launchers(request):
    assert_guard_is_active_in(request)


def test_a_marker_that_differs_from_the_fixed_value_refuses_a_run_of_core_launchers(tmp_path):
    guard = loaded_guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    ids = collected_ids(tmp_path, LAUNCHER_TEST_ID)

    run = run_pytest(
        tmp_path, "-n", "2", LAUNCHER_TEST_ID, label="marker",
        plugin_source=MARKER_ON_EVERY_TEST.format(limit=fixed + 1),
    )

    assert_refused_before_any_test(
        run, target_name="test_conftest_guards", named=(2,), not_named=(1, 3)
    )
    assert_rows_name_each_test(run, ids, limit=fixed + 1, fixed=fixed)


def test_a_run_over_both_suites_reports_a_refusal_once(tmp_path):
    guard = loaded_guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    tools_ids = collected_ids(tmp_path, COMPANION_FILE, label="collect_tools")
    launcher_ids = collected_ids(tmp_path, LAUNCHER_TEST_ID, label="collect_launchers")

    run = run_pytest(
        tmp_path, "-o", f"timeout={fixed + 1}", "-n", "0", str(COMPANION_FILE), LAUNCHER_TEST_ID,
        label="both",
    )

    assert_refused_before_any_test(run, target_name="test_companion_items", named=(2,))
    assert not [case for case in run.executed_cases() if "test_conftest_guards" in case]
    assert run.output.count("stopped this run before any test ran") == 1, run.output
    assert run.output.count("condition 2") == 1, run.output
    assert_rows_name_each_test(run, tools_ids + launcher_ids, limit=fixed + 1, fixed=fixed)


def test_a_run_over_both_suites_without_the_plugin_reports_a_refusal_once(tmp_path):
    # The run above cannot tell whether the second registration of the hook stays silent on its
    # own: once the first has emptied the list, a loaded plugin leaves it nothing to refuse. With
    # the plugin missing, an empty list still fails condition 1, so only the guard's own record
    # of having refused keeps the second registration silent.
    loaded_guard()

    run = run_pytest(
        tmp_path, "-p", "no:timeout", "-n", "0", str(COMPANION_FILE), LAUNCHER_TEST_ID,
        label="both_no_plugin",
    )

    assert_refused_before_any_test(run, target_name="test_companion_items", named=(1,))
    assert not [case for case in run.executed_cases() if "test_conftest_guards" in case]
    assert run.output.count("stopped this run before any test ran") == 1, run.output
    assert run.output.count("condition 1") == 1, run.output
