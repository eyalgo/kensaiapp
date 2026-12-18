"""Pure source-selection tests; inventory is handed in through a checked port."""
from dataclasses import replace
from unittest.mock import create_autospec

import pytest

from kensai.domain.code_quality.model import (
    Population, QualityConfig, ScopeError, SizeBudget,
)
from kensai.ports.code_quality import Inventory
from kensai.domain.code_quality.scope import (
    EXTENSIONS, TEST_PATTERNS, classify, config_from_json, select_sources,
)


def configuration():
    return QualityConfig(tuple((language, ("src", "tests")) for language in EXTENSIONS),
                         ("**/generated/**",), ("src/**",), ("tests/**",), "tools.json")


def inventory(paths):
    port = create_autospec(Inventory, instance=True, spec_set=True)
    port.tracked_files.return_value = tuple(paths)
    port.read_source.side_effect = lambda path: b"source\n"
    port.canonical_path.side_effect = lambda path: path
    return port


def test_every_registry_extension_is_selectable():
    paths = [f"src/example{extension}" for values in EXTENSIONS.values() for extension in values]
    port = inventory(paths)
    selected = select_sources(configuration(), port)
    assert [source.path for source in selected.files] == sorted(paths)
    assert {source.language for source in selected.files} == set(EXTENSIONS)
    assert all(source.population is Population.PRODUCTION for source in selected.files)
    assert port.read_source.call_count == len(paths)
    port.tracked_files.assert_called_once_with()


def test_overlapping_roots_count_each_file_once():
    config = replace(configuration(), language_roots=(("Python", ("src", "src/pkg")),))
    port = inventory(("src/pkg/a.py", "src/pkg/a.py", "src/b.py", "outside.py"))
    selected = select_sources(config, port)
    assert [source.path for source in selected.files] == ["src/b.py", "src/pkg/a.py"]
    assert port.read_source.call_count == 2
    assert [(item.path, item.reason) for item in selected.excluded] == [
        ("outside.py", "outside configured roots")]


def test_scope_reports_exclusions_and_rejects_escape_or_ambiguity():
    port = inventory(("src/generated/a.py", "tests/test_a.py", "src/a.py", "notes.txt"))
    selected = select_sources(configuration(), port)
    assert [(source.path, source.population) for source in selected.files] == [
        ("src/a.py", Population.PRODUCTION), ("tests/test_a.py", Population.TEST)]
    assert [(item.path, item.reason) for item in selected.excluded] == [
        ("src/generated/a.py", "excluded by **/generated/**")]
    port.read_source.assert_any_call("tests/test_a.py")
    for path in ("../escape.py", "/absolute.py", "src/../escape.py", "src//a.py"):
        with pytest.raises(ScopeError, match="scope"):
            select_sources(configuration(), inventory((path,)))
    port = inventory(("src/a.py",))
    port.canonical_path.return_value = "../outside.py"
    port.canonical_path.side_effect = None
    with pytest.raises(ScopeError, match="scope"):
        select_sources(configuration(), port)
    for config in (replace(configuration(), test_patterns=("src/**",)),
                   replace(configuration(), production_patterns=())):
        with pytest.raises(ScopeError, match="classif"):
            select_sources(config, inventory(("src/a.py",)))


def test_unreadable_source_and_unsupported_language_are_not_omitted():
    port = inventory(("src/a.py",))
    port.read_source.side_effect = PermissionError("denied")
    with pytest.raises(ScopeError, match="denied"):
        select_sources(configuration(), port)
    with pytest.raises(ScopeError, match="unsupported"):
        select_sources(replace(configuration(), language_roots=(("Unknown", ("src",)),)),
                       inventory(()))


def test_root_validation_and_symlink_alias_do_not_hide_source():
    for root in ("../src", "/src", "src/../other", ""):
        with pytest.raises(ScopeError, match="scope"):
            select_sources(replace(configuration(), language_roots=(("Python", (root,)),)),
                           inventory(()))
    port = inventory(("src/a.py",))
    port.canonical_path.side_effect = None
    port.canonical_path.return_value = "tests/real.py"
    with pytest.raises(ScopeError, match="scope"):
        select_sources(configuration(), port)


def test_empty_groups_are_reported_without_claiming_analysis():
    selected = select_sources(configuration(), inventory(()))
    assert selected.files == ()
    assert selected.empty_languages == tuple(sorted(EXTENSIONS))


@pytest.mark.parametrize("pattern", ["../**", "/src/**", "src//**", ""])
def test_invalid_patterns_are_rejected_before_inventory_is_read(pattern):
    port = inventory(())
    with pytest.raises(ScopeError, match="scope"):
        select_sources(replace(configuration(), exclusions=(pattern,)), port)
    port.tracked_files.assert_not_called()


def test_all_registry_rows_and_extensions_are_covered():
    # Layer 6: the registry is the owner, so enumerate its committed rows independently.
    from pathlib import Path
    import re

    registry = Path(__file__).parents[4] / "doctrine/engineering/languages/README.md"
    rows = re.findall(r"^\| (\w+) \| \w+ \| (.+) \|$", registry.read_text(), re.MULTILINE)
    expected = {
        name: tuple(re.findall(r"`(\.[a-z]+)`", cell))
        for name, cell in rows if cell.startswith("`")
    }
    assert dict(EXTENSIONS) == expected


def test_excluded_source_is_not_read_and_root_dot_includes_nested_files():
    config = replace(configuration(), language_roots=(("Python", (".",)),))
    port = inventory(("src/generated/a.py", "src/pkg/a.py"))
    selected = select_sources(config, port)
    assert [item.path for item in selected.files] == ["src/pkg/a.py"]
    port.read_source.assert_called_once_with("src/pkg/a.py")


def test_explicit_negative_population_patterns_keep_tests_separate():
    from kensai.domain.code_quality.scope import _population
    configuration = QualityConfig((("Python", (".",)),), (),
        ("*", "!tests/**", "!**/test_*.py"), ("tests/**", "**/test_*.py"), "tools.json")
    assert _population("src/a.py", configuration) is Population.PRODUCTION
    assert _population("tests/a.py", configuration) is Population.TEST
    assert _population("src/test_a.py", configuration) is Population.TEST


def test_classify_names_language_and_population():
    assert classify("src/x.py", configuration()) == ("Python", Population.PRODUCTION)
    assert classify("tests/test_x.py", configuration()) == ("Python", Population.TEST)


def test_classify_returns_none_for_no_registered_language():
    assert classify("README.md", configuration()) is None
    assert classify("code-quality.json", configuration()) is None


def test_classify_returns_none_for_an_excluded_path():
    config = replace(configuration(), exclusions=("core/templates/skeleton-templates/**",))
    assert classify("core/templates/skeleton-templates/a.py", config) is None


def test_classify_refuses_an_ambiguous_path():
    config = replace(configuration(), test_patterns=("src/**",))
    with pytest.raises(ScopeError, match="classif"):
        classify("src/a.py", config)


def test_config_from_json_reads_every_field():
    raw = {"language_roots": {"Python": ["b", "a"], "Go": ["."]},
           "exclusions": ["x/**"], "production_patterns": ["*"],
           "test_patterns": ["t/**"], "tools_manifest": "tools.json"}
    assert config_from_json(raw) == QualityConfig(
        (("Go", (".",)), ("Python", ("b", "a"))), ("x/**",), ("*",), ("t/**",), "tools.json")


def conventional():
    return QualityConfig(tuple((language, (".",)) for language in EXTENSIONS), (),
                         ("*", *("!" + pattern for pattern in TEST_PATTERNS)),
                         TEST_PATTERNS, "tools.json")


@pytest.mark.parametrize("path", [
    "crates/a/src/domain/desk/tests.rs", "app/conftest.py", "conftest.py", "web/a.spec.ts",
    "web/a.test.tsx", "web/a.spec.tsx", "src/a.test.mjs", "src/a.test.cjs", "pkg/tests/x.sh",
    "Tests/AppTests/a.swift", "test_a.py", "tests.rs", "a.test.js", "web/a.test.ts"])
def test_every_conventional_test_file_is_a_test(path):
    assert classify(path, conventional())[1] is Population.TEST


@pytest.mark.parametrize("path", ["src/tests_helper.rs", "src/contest.py", "web/spec.ts"])
def test_a_production_file_is_not_caught_by_the_patterns(path):
    assert classify(path, conventional())[1] is Population.PRODUCTION


def _raw(**extra):
    return {"language_roots": {"Python": ["."]}, "exclusions": [], "production_patterns": ["*"],
            "test_patterns": ["t/**"], "tools_manifest": "tools.json", **extra}


@pytest.mark.parametrize("value", ["fail", "report"])
def test_config_from_json_reads_each_setting(value):
    assert config_from_json(_raw(size_budget=value)).size_budget is SizeBudget(value)


def test_config_from_json_without_a_setting_reads_none():
    assert config_from_json(_raw()).size_budget is None


@pytest.mark.parametrize("value", ["warn", "", None, True, 1])
def test_config_from_json_refuses_another_setting(value):
    with pytest.raises(ScopeError, match="size_budget"):
        config_from_json(_raw(size_budget=value))


def test_config_from_json_names_the_refused_value():
    with pytest.raises(ScopeError) as refused:
        config_from_json(_raw(size_budget="warn"))
    assert '"warn"' in str(refused.value)
