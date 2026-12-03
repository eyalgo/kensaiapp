"""The hang-limit guard — every test under `core/tools/`, `core/launchers/` and `core/mcp/` runs
under one time limit, and a run that would not is stopped before any test runs.

A test that hangs would otherwise hang the whole run. pytest-timeout gives each test a time limit,
and the suites' shared pytest config sets that limit once. This guard keeps it one limit. After
collection, once every other plugin has finished changing the collected tests, the guard reads the
limit each test would actually run under and stops the run unless three conditions hold:

1. the pytest-timeout plugin is loaded in the run;
2. every collected test's limit equals the fixed value written below;
3. `timeout_func_only` is off for every test, so the limit covers setup and teardown as well as
   the test function.

The guard asks the plugin for each test's limit, the same way the plugin asks when it arms the
timer, so every input that can set a limit is already applied: the config, `addopts`, a `-o`
override, the `PYTEST_TIMEOUT` variable and a test's own timeout marker. A marker is judged by
condition 2 like any other input, with no check of its own. The plugin's way of answering is private
to it, so the exact pin in the instance root's `pyproject.toml` is what keeps it in place. Whoever
changes that pin checks again that the plugin still answers the same way.

The fixed value is written once, below, and nowhere else. The shared pytest config's limit is a
separate line, and the two must be equal. Raising the limit for every test means changing both. The
limit is never set for one test and never raised to make a test pass.

A stopped run executes no test and exits with a non-zero status. The refusal travels as a failed
collection report, not as an exception, because under pytest-xdist an exception on a worker ends the
run with an internal error that drops the reason (measured 2026-11-19).

The guard checks the effective state and nothing beyond it, and it does not hunt other ways round
the limit, such as a hook that replaces the plugin's timer. A run that collects no test under any
of those three folders, such as a small run a test starts in a temporary folder of its own, does
not load the guard.
"""

from __future__ import annotations

from collections.abc import Generator, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from types import ModuleType

import pytest

__version__ = "1.1.0"

FIXED_LIMIT_SECONDS = 300

GUARD_REPORT_ID = "hang_limit_guard"


class Condition(Enum):
    """The three conditions a run must meet, numbered as the refusal names them."""

    PLUGIN_LOADED = 1
    EVERY_LIMIT_EQUALS_THE_FIXED_VALUE = 2
    FUNC_ONLY_IS_OFF = 3


@dataclass(frozen=True)
class ItemLimit:
    """One collected test's effective state. `limit_seconds` is `None` for no limit."""

    node_id: str
    limit_seconds: float | None
    func_only: bool


@dataclass(frozen=True)
class Refusal:
    """Why a run is refused: the conditions it fails, in condition order, and the tests that
    fail condition 2."""

    failed: tuple[Condition, ...]
    differing: tuple[ItemLimit, ...]


def judge(
    *, plugin_loaded: bool, items: Sequence[ItemLimit], fixed_seconds: float
) -> Refusal | None:
    """The refusal a run earns, or `None` when all three conditions hold.

    With the plugin not loaded, no test has a limit, so every item's limit is taken as `None`.
    """
    effective = items if plugin_loaded else [replace(item, limit_seconds=None) for item in items]
    differing = tuple(item for item in effective if item.limit_seconds != fixed_seconds)
    failed = []
    if not plugin_loaded:
        failed.append(Condition.PLUGIN_LOADED)
    if differing:
        failed.append(Condition.EVERY_LIMIT_EQUALS_THE_FIXED_VALUE)
    if any(item.func_only for item in items):
        failed.append(Condition.FUNC_ONLY_IS_OFF)
    if not failed:
        return None
    return Refusal(failed=tuple(failed), differing=differing)


_HEADING = (
    "The hang-limit guard stopped this run before any test ran. "
    "Every test under core/tools/, core/launchers/ and core/mcp/ runs under one time limit of "
    "{fixed} seconds. The lines below say what this run fails."
)
_PLUGIN_NOT_LOADED = (
    "This run fails condition 1: the pytest-timeout plugin is not loaded, so no test would have "
    "a time limit. Run the suite through `uv run --locked`, which installs the pinned plugin, "
    "and do not pass `-p no:timeout`."
)
_LIMIT_DIFFERS = (
    "This run fails condition 2: each test listed below would run under a time limit other "
    "than {fixed} seconds."
)
_NO_LIMIT_WITHOUT_THE_PLUGIN = (
    "This run fails condition 2: with the plugin not loaded, no test listed below has a time "
    "limit."
)
_ROW_WITH_A_LIMIT = "{node_id} — limit {limit} seconds, fixed value {fixed} seconds"
_ROW_WITH_NO_LIMIT = "{node_id} — limit none, fixed value {fixed} seconds"
_REMEDY = (
    "Whatever set those limits — a test's own timeout marker, a `-o timeout=` override, the "
    "`PYTEST_TIMEOUT` variable or a change to the shared pytest config — remove it. The limit is "
    "one number for every test: it is never set for one test and never raised to make a test "
    "pass. Raising it for every test means changing the guard's fixed value and the shared pytest "
    "config's limit together."
)
_FUNC_ONLY_IS_ON = (
    "This run fails condition 3: `timeout_func_only` is on, so the time limit would cover only "
    "the test function and leave its setup and teardown with no limit. Turn `timeout_func_only` "
    "off wherever it is set: the shared pytest config, a `-o` override or a test's own timeout "
    "marker."
)


def _seconds(value: float) -> str:
    """A number of seconds as a whole number when it is one, with its decimals otherwise."""
    return str(int(value)) if float(value).is_integer() else str(value)


def _condition_two_lines(refusal: Refusal, fixed: str) -> list[str]:
    plugin_missing = Condition.PLUGIN_LOADED in refusal.failed
    lines = [_NO_LIMIT_WITHOUT_THE_PLUGIN if plugin_missing else _LIMIT_DIFFERS.format(fixed=fixed)]
    for item in refusal.differing:
        if item.limit_seconds is None:
            lines.append(_ROW_WITH_NO_LIMIT.format(node_id=item.node_id, fixed=fixed))
        else:
            lines.append(
                _ROW_WITH_A_LIMIT.format(
                    node_id=item.node_id, limit=_seconds(item.limit_seconds), fixed=fixed
                )
            )
    if not plugin_missing:
        lines.append(_REMEDY)
    return lines


def refusal_text(refusal: Refusal, fixed_seconds: float) -> str:
    """The text a refused run prints: the heading, then one block for each failed condition in
    order, each after one blank line."""
    fixed = _seconds(fixed_seconds)
    lines = [_HEADING.format(fixed=fixed)]
    for condition in refusal.failed:
        lines.append("")
        if condition is Condition.PLUGIN_LOADED:
            lines.append(_PLUGIN_NOT_LOADED)
        elif condition is Condition.EVERY_LIMIT_EQUALS_THE_FIXED_VALUE:
            lines.extend(_condition_two_lines(refusal, fixed))
        else:
            lines.append(_FUNC_ONLY_IS_ON)
    return "\n".join(lines)


# Set on a run's config once the guard has refused it, so that a second registration of the hook
# in the same run, one from each suite's conftest, reports nothing more.
_REFUSED = pytest.StashKey[bool]()


def effective_limits(
    items: Sequence[pytest.Item], timeout_plugin: ModuleType | None
) -> list[ItemLimit]:
    """The limit each of `items` would run under, asked of the plugin's own per-item resolver,
    the function it calls to arm the timer. `timeout_plugin` is `None` when no plugin is loaded.

    A limit of zero or less arms no timer, so it is read as no limit. The resolver is private to
    the plugin, which the exact pin in `pyproject.toml` keeps in place.
    """
    limits = []
    for item in items:
        if timeout_plugin is None:
            limits.append(ItemLimit(node_id=item.nodeid, limit_seconds=None, func_only=False))
            continue
        settings = timeout_plugin._get_item_settings(item)
        armed = settings.timeout is not None and settings.timeout > 0
        limits.append(
            ItemLimit(
                node_id=item.nodeid,
                limit_seconds=settings.timeout if armed else None,
                func_only=bool(settings.func_only),
            )
        )
    return limits


@pytest.hookimpl(wrapper=True)
def pytest_collection_modifyitems(
    session: pytest.Session, config: pytest.Config, items: list[pytest.Item]
) -> Generator[None, object, object]:
    """Judge the run once every other collection hook has changed the tests, and refuse it.

    A refusal is not an exception and not `pytest.exit`: under pytest-xdist both lose the reason.
    It empties the collected list and sends one failed collection report carrying the text.
    """
    result = yield
    if config.stash.get(_REFUSED, False):
        return result
    timeout_plugin = config.pluginmanager.get_plugin("timeout")
    refusal = judge(
        plugin_loaded=timeout_plugin is not None,
        items=effective_limits(items, timeout_plugin),
        fixed_seconds=FIXED_LIMIT_SECONDS,
    )
    if refusal is None:
        return result
    config.stash[_REFUSED] = True
    items[:] = []
    config.hook.pytest_collectreport(
        report=pytest.CollectReport(
            nodeid=GUARD_REPORT_ID,
            outcome="failed",
            longrepr=refusal_text(refusal, FIXED_LIMIT_SECONDS),
            result=[],
        )
    )
    return result
