"""The suite map: the one map from instance paths to the suites that guard them.

The lookup tests run on small maps handed in, and the tests of the module's own map read nothing
but that map. The tests that hold it against this instance's tracked tree are in
`tests/integration/test_suite_map_on_disk.py`.
"""

from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from kensai.domain import suite_map
from kensai.domain.suite_map import Entry, Suite, SuiteMap, SuiteMapError

_TEMPLATES = PurePosixPath("core/templates")
# An eval's inputs are a fixture tree a skill run reads, not tests: a made-up product there may carry
# a test file of its own, and no suite runs it.
_EVAL_INPUTS = ("evals", "inputs")


def _map(*entries: Entry, suites: tuple[str, ...] = ("a", "b", "c")) -> SuiteMap:
    return SuiteMap(
        suites=tuple(Suite(name, ("run", name)) for name in suites),
        entries=entries,
    )


def _names(suites) -> list[str]:
    return [suite.name for suite in suites]


def _is_test_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return (name.startswith("test_") and name.endswith(".py")) or name.endswith(".test.js")


def _is_fixture(path: str) -> bool:
    """Whether the file sits in a stamped template or in an eval's inputs, which no suite runs."""
    file = PurePosixPath(path)
    parts = file.parts
    in_eval_inputs = any(parts[i:i + 2] == _EVAL_INPUTS for i in range(len(parts) - 1))
    return _TEMPLATES in file.parents or in_eval_inputs


# --- the lookup (CP-532) ---------------------------------------------------------------------


def test_paths_answer_the_union_of_their_entries_suites():
    sm = _map(Entry("x/**", ("a",)), Entry("y/**", ("b",)))
    assert _names(suite_map.suites_for(["x/1.py", "y/2.py"], sm)) == ["a", "b"]


def test_suites_come_in_map_order_once_each():
    sm = _map(Entry("x/**", ("c", "a")), Entry("y/**", ("b", "a")))
    answered = suite_map.suites_for(["y/2.py", "x/1.py"], sm)
    assert _names(answered) == ["a", "b", "c"]


def test_suites_follow_declaration_order_not_entry_order():
    sm = _map(Entry("x/**", ("c",)), Entry("y/**", ("a",)))
    assert _names(suite_map.suites_for(["x/1.py", "y/2.py"], sm)) == ["a", "c"]


def test_a_suite_two_entries_share_is_answered_once():
    sm = _map(Entry("x/**", ("a",)), Entry("y/**", ("a",)))
    assert _names(suite_map.suites_for(["x/1.py", "y/2.py"], sm)) == ["a"]


def test_no_paths_answer_no_suites():
    sm = _map(Entry("x/**", ("a",)))
    assert suite_map.suites_for([], sm) == []


# --- the pattern (CP-533) --------------------------------------------------------------------


def test_single_star_stays_within_one_segment():
    sm = _map(Entry("core/*", ("a",)), Entry("*", ("b",)))
    assert suite_map.unmatched(["core/a.py"], sm) == []
    assert _names(suite_map.suites_for(["core/a.py"], sm)) == ["a"]
    assert _names(suite_map.suites_for(["core/x/a.py"], sm)) == []
    assert _names(suite_map.suites_for(["README.md"], sm)) == ["b"]
    assert _names(suite_map.suites_for(["docs/a.md"], sm)) == []


def test_double_star_spans_any_depth_including_none():
    sm = _map(Entry("core/**", ("a",)))
    assert _names(suite_map.suites_for(["core/a.py"], sm)) == ["a"]
    assert _names(suite_map.suites_for(["core/x/y/a.py"], sm)) == ["a"]


def test_double_star_matches_no_segment_in_the_middle():
    sm = _map(Entry("x/**/b.py", ("a",)))
    assert _names(suite_map.suites_for(["x/b.py"], sm)) == ["a"]
    assert _names(suite_map.suites_for(["x/y/z/b.py"], sm)) == ["a"]
    assert _names(suite_map.suites_for(["x/y/c.py"], sm)) == []


def test_a_trailing_double_star_matches_no_segment():
    # CP-533: `**` matches any number of whole segments, "including none" — so `core/**` with
    # `**` taking no segment is `core` itself.
    sm = _map(Entry("core/**", ("a",)))
    assert _names(suite_map.suites_for(["core"], sm)) == ["a"]
    assert suite_map.unmatched(["core"], sm) == []
    assert suite_map.unmatched(["corex/a.py"], sm) == ["corex/a.py"]


def test_wildcards_match_names_that_begin_with_a_dot():
    # CP-533 makes no exception for a leading dot, and CP-536 has to see tracked dotfiles.
    sm = _map(Entry("*", ("a",)), Entry("core/**", ("b",)))
    assert _names(suite_map.suites_for([".gitignore"], sm)) == ["a"]
    assert _names(suite_map.suites_for(["core/.hidden/x.py"], sm)) == ["b"]


# --- the unmatched report (CP-534) -----------------------------------------------------------


def test_unmatched_paths_are_reported_once_in_input_order():
    sm = _map(Entry("known/**", ("a",)))
    assert suite_map.unmatched(["b", "known/x", "a", "b"], sm) == ["b", "a"]


def test_an_unmatched_path_is_reported_not_raised():
    sm = _map(Entry("known/**", ("a",)))
    assert suite_map.suites_for(["nowhere/x.py"], sm) == []
    assert suite_map.unmatched(["nowhere/x.py"], sm) == ["nowhere/x.py"]


def test_an_entry_may_name_no_suite():
    sm = _map(Entry("docs/**", ()))
    assert suite_map.unmatched(["docs/a.md"], sm) == []
    assert suite_map.suites_for(["docs/a.md"], sm) == []


# --- the integrity check (CP-535) ------------------------------------------------------------


def test_an_entry_naming_an_undeclared_suite_is_refused_by_name():
    sm = _map(Entry("x/**", ("a", "ghost")))
    with pytest.raises(SuiteMapError, match="ghost"):
        suite_map.check(sm)


def test_a_suite_declared_twice_is_refused_by_name():
    sm = _map(Entry("x/**", ("a",)), suites=("a", "twice", "twice"))
    with pytest.raises(SuiteMapError, match="twice"):
        suite_map.check(sm)


# --- the real map over this instance (CP-536 to CP-539) --------------------------------------


def test_the_releases_github_folder_is_matched():
    # A release adds `.github/` (its issue forms), which this instance does not track; the release's
    # own run of `test_every_tracked_path_matches_an_entry` meets it there first.
    assert suite_map.unmatched([".github/ISSUE_TEMPLATE/bug-report.yml"]) == []


def test_a_new_top_level_folder_is_unmatched():
    assert suite_map.unmatched(["a-folder-no-entry-names/x.py"]) == ["a-folder-no-entry-names/x.py"]


def test_a_test_file_in_a_fixture_tree_is_not_owed_a_suite():
    fixture = "skills/g/.claude/skills/s/evals/inputs/case/system/projects/p/tests/test_x.py"
    assert _is_fixture(fixture)
    assert _is_fixture("core/templates/t/tests/test_x.py")
    assert not _is_fixture("skills/g/.claude/skills/s/tests/test_x.py")
    assert not _is_fixture("skills/g/.claude/skills/s/evals/test_x.py")


def test_the_real_map_passes_its_integrity_check():
    suite_map.check()


def test_each_entry_answers_its_suites():
    expected = {
        "core/tools/x.py": ["tools", "mcp", "launchers", "hooks", "claude-tests", "system-readers"],
        "core/findings/x.py": [
            "tools", "mcp", "launchers", "hooks", "claude-tests", "findings", "system-readers",
        ],
        ".claude/hooks/x.py": ["tools", "mcp", "launchers", "hooks", "claude-tests", "workflows",
                               "system-readers"],
        ".codex/hooks/context_cap.py": ["system-readers"],
        "skills/g/x.md": ["tools", "mcp", "launchers", "hooks", "skill-local", "system-readers"],
        "system/projects/p/journey/x.md": ["system-readers", "journey-links"],
        "products/p/x.py": ["products"],
        "onboarding/doctor.sh": ["onboarding"],
        "README.md": ["tools", "mcp", "launchers", "hooks", "system-readers"],
        "docs/x.md": [],
        "about/x.md": [],
        ".github/x.yml": [],
    }
    for path, names in expected.items():
        assert _names(suite_map.suites_for([path])) == names, path
    # An unmatched path also answers no suites, so the empty rows prove nothing without this.
    assert suite_map.unmatched(list(expected)) == []


def test_each_entry_is_what_cp_539_names():
    # CP-539: "The map reads as follows" — the pattern table, row for row and in its order. Since
    # 2026-10-18 `core/**`, `.claude/**` and `skills/**` also run `system-readers`: the checks of
    # this instance's tree left `core/tools/` for `system/tests/`, and an edit under those roots
    # can still break them. Since 2026-11-06 `.github/**` guards no suite: a release ships it, and
    # its own suite found it unmatched. Since 2026-12-01 `onboarding/**` runs onboarding's own
    # suite: the doctor's test lives there now, and this suite found it unmatched until the map
    # gave it one (CP-23).
    expected = [
        ("core/**", ("tools", "mcp", "launchers", "hooks", "claude-tests", "system-readers")),
        ("core/findings/**", ("findings",)),
        (
            ".claude/**",
            ("tools", "mcp", "launchers", "hooks", "claude-tests", "workflows", "system-readers"),
        ),
        (".codex/hooks/context_cap.py", ("system-readers",)),
        ("skills/**", ("tools", "mcp", "launchers", "hooks", "skill-local", "system-readers")),
        ("system/**", ("system-readers", "journey-links")),
        ("products/**", ("products",)),
        ("*", ("tools", "mcp", "launchers", "hooks", "system-readers")),
        ("docs/**", ()),
        ("onboarding/**", ("onboarding",)),
        ("about/**", ()),
        (".github/**", ()),
    ]
    assert [(entry.pattern, entry.suites) for entry in suite_map.SUITE_MAP.entries] == expected
