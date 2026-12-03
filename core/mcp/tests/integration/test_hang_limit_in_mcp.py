"""Proof that the hang-limit guard refuses a run of `core/mcp/` whose time limit differs from the
fixed value.

The runs and the checks are the ones `core/tools/test_hang_limit_guard.py` makes over its own
folder, imported from there. The run is a real pytest run in a temporary folder of its own. The
file has a name of its own because two test files of one name stop a run with a collection error.
"""

from __future__ import annotations

from server_test_support import MCP_DIR
from test_hang_limit_guard import (
    MARKER_ON_EVERY_TEST,
    assert_refused_before_any_test,
    assert_rows_name_each_test,
    collected_ids,
    loaded_guard,
    run_pytest,
)

MCP_TEST_ID = (
    f"{MCP_DIR / 'tests' / 'unit' / 'test_mcp_bootstrap.py'}"
    "::test_the_hang_limit_guard_is_active_in_a_run_of_core_mcp"
)


def test_a_marker_that_differs_from_the_fixed_value_refuses_a_run_of_core_mcp(tmp_path):
    guard = loaded_guard()
    fixed = guard.FIXED_LIMIT_SECONDS
    ids = collected_ids(tmp_path, MCP_TEST_ID)

    run = run_pytest(
        tmp_path, "-n", "2", MCP_TEST_ID, label="marker",
        plugin_source=MARKER_ON_EVERY_TEST.format(limit=fixed + 1),
    )

    assert_refused_before_any_test(
        run, target_name="test_mcp_bootstrap", named=(2,), not_named=(1, 3)
    )
    assert_rows_name_each_test(run, ids, limit=fixed + 1, fixed=fixed)
