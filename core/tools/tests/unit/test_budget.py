"""Unit contracts for the file budget and the verdict a measurement is judged by."""
import pytest

from kensai.domain.code_quality.budget import (
    FILE_BUDGET, TEST_FILE_BUDGET, judge, over_budget_paths,
)
from kensai.domain.code_quality.model import (
    AnalysisResult, BaseSide, Breach, FileSize, FunctionMetric, GateReason, InvalidOutput,
    MeasurementStatus, Population, SizeBudget, Unmeasured,
)
from kensai.domain.code_quality.scope import EXTENSIONS
from kensai.domain.size_guard import TouchedFile
from kensai.domain.size_guard import judge as guard_judge


def size(path, lines, *, language="Python", population=Population.PRODUCTION,
         measure="physical lines", status=MeasurementStatus.MEASURED, rows=None, reason=""):
    if rows is None:
        rows = (FileSize(path, measure, lines),)
    return AnalysisResult("scc", "3.5.0", language, population, "file size", (path,), status,
                          rows, reason)


def not_installed(path, *, analyzer="scc", measure="file size", language="Python",
                  population=Population.PRODUCTION):
    return AnalysisResult(analyzer, "1.0.0", language, population, measure, (path,),
                          MeasurementStatus.NOT_INSTALLED, (), f"{analyzer} is not installed.")


def test_every_registered_language_has_a_budget_of_400():
    assert set(FILE_BUDGET) == set(EXTENSIONS)
    assert set(FILE_BUDGET.values()) == {400}
    with pytest.raises(TypeError):
        FILE_BUDGET["Python"] = 1


def test_a_file_at_the_budget_is_within_it():
    verdict = judge((size("a.py", 400),), SizeBudget.FAIL, owners_mac=False)
    assert verdict.breaches == ()
    assert not verdict.fails


def test_a_file_one_line_over_breaches():
    verdict = judge((size("a.py", 401),), SizeBudget.FAIL, owners_mac=False)
    assert verdict.breaches == (Breach("a.py", "Python", 401, 400, Population.PRODUCTION),)


def test_a_breach_fails_only_where_the_setting_is_fail():
    results = (size("a.py", 401),)
    assert GateReason.BREACH in judge(results, SizeBudget.FAIL, owners_mac=False).reasons
    reporting = judge(results, SizeBudget.REPORT, owners_mac=False)
    assert reporting.breaches == (
        Breach("a.py", "Python", 401, 400, Population.PRODUCTION, fails=False),)
    assert reporting.reasons == ()
    assert not reporting.fails


def test_only_physical_lines_count():
    rows = (FileSize("a.py", "code lines", 900), FileSize("a.py", "bytes", 90000),
            FileSize("a.py", "physical lines", 10))
    verdict = judge((size("a.py", 0, rows=rows),), SizeBudget.FAIL, owners_mac=False)
    assert verdict.breaches == ()


def test_the_test_budget_is_800_for_each_registered_language():
    assert set(TEST_FILE_BUDGET) == set(EXTENSIONS)
    assert set(TEST_FILE_BUDGET.values()) == {800}


def test_the_test_budget_cannot_be_changed():
    with pytest.raises(TypeError):
        TEST_FILE_BUDGET["Python"] = 1


def _test_size(path, lines, **fields):
    return size(path, lines, population=Population.TEST, **fields)


def test_a_test_file_at_800_is_within_and_801_is_a_breach_naming_its_population():
    within = judge((_test_size("tests/t.py", 800),), SizeBudget.FAIL, owners_mac=False)
    assert within.breaches == ()
    over = judge((_test_size("tests/t.py", 801),), SizeBudget.FAIL, owners_mac=False)
    assert over.breaches == (Breach("tests/t.py", "Python", 801, 800, Population.TEST),)


def test_a_production_file_is_still_judged_against_400():
    verdict = judge((size("a.py", 401),), SizeBudget.FAIL, owners_mac=False)
    assert verdict.breaches == (Breach("a.py", "Python", 401, 400, Population.PRODUCTION),)


def test_one_measurement_judges_each_file_by_its_populations_budget():
    results = (size("a.py", 500), _test_size("tests/t.py", 500),
               _test_size("tests/big.py", 900))
    verdict = judge(results, SizeBudget.FAIL, owners_mac=False)
    assert [(item.path, item.budget) for item in verdict.breaches] == [
        ("a.py", 400), ("tests/big.py", 800)]


def test_fail_fails_on_a_test_file_over_budget():
    result = _test_size("tests/t.rs", 1165, language="Rust")
    verdict = judge((result,), SizeBudget.FAIL, owners_mac=False)
    assert verdict.reasons == (GateReason.BREACH,)
    assert verdict.fails


def test_report_lists_a_test_file_over_budget_without_failing():
    verdict = judge((_test_size("tests/t.py", 801),), SizeBudget.REPORT, owners_mac=False)
    assert [item.path for item in verdict.breaches] == ["tests/t.py"]
    assert not verdict.fails


def test_a_test_file_whose_size_was_not_measured_fails_nothing():
    invalid = InvalidOutput("scc", "3.5.0", "tests/t.py", "file size", "negative Lines -1")
    verdict = judge((_test_size("tests/t.py", 0, rows=(invalid,)),), SizeBudget.FAIL,
                    owners_mac=False)
    assert verdict.unmeasured == ()
    assert not verdict.fails


def test_the_verdict_carries_both_budget_tables():
    verdict = judge((), SizeBudget.FAIL, owners_mac=False)
    assert verdict.budgets == tuple(sorted((name, 400) for name in EXTENSIONS))
    assert verdict.test_budgets == tuple(sorted((name, 800) for name in EXTENSIONS))


def test_a_function_over_budget_never_breaches():
    function = FunctionMetric("a.py", "f", 1, 200, 200, 1, "rust-code-analysis", "lines", "cc")
    result = AnalysisResult("rust-code-analysis", "0.0.26", "Python", Population.PRODUCTION,
                            "functions", ("a.py",), MeasurementStatus.MEASURED, (function,))
    verdict = judge((result,), SizeBudget.FAIL, owners_mac=False)
    assert verdict.breaches == ()
    assert not verdict.fails


def test_a_size_not_installed_leaves_each_production_file_unmeasured():
    result = AnalysisResult("scc", "3.5.0", "Python", Population.PRODUCTION, "file size",
                            ("a.py", "b.py"), MeasurementStatus.NOT_INSTALLED, (),
                            "scc is not installed.")
    verdict = judge((result,), SizeBudget.FAIL, owners_mac=False)
    assert verdict.unmeasured == (Unmeasured("a.py", "Python", "scc is not installed."),
                                  Unmeasured("b.py", "Python", "scc is not installed."))


def test_a_test_source_of_a_missing_size_analyzer_is_not_unmeasured():
    result = not_installed("tests/t.py", population=Population.TEST)
    verdict = judge((result,), SizeBudget.FAIL, owners_mac=False)
    assert verdict.unmeasured == ()
    assert verdict.missing == ("scc",)


def test_invalid_size_output_leaves_that_file_unmeasured():
    invalid = InvalidOutput("scc", "3.5.0", "a.py", "file size", "negative Lines -1")
    result = size("a.py", 0, rows=(invalid,))
    verdict = judge((result,), SizeBudget.FAIL, owners_mac=False)
    assert verdict.unmeasured == (Unmeasured(
        "a.py", "Python",
        "The output from scc 3.5.0 for this file is invalid: negative Lines -1"),)
    assert verdict.missing == ()


def test_an_unmeasured_file_fails_where_the_setting_is_fail():
    results = (not_installed("a.py"),)
    assert GateReason.UNMEASURED in judge(results, SizeBudget.FAIL, owners_mac=False).reasons
    reporting = judge(results, SizeBudget.REPORT, owners_mac=False)
    assert GateReason.UNMEASURED not in reporting.reasons
    assert reporting.unmeasured != ()


@pytest.mark.parametrize("setting", [SizeBudget.FAIL, SizeBudget.REPORT])
def test_a_missing_analyzer_fails_whatever_the_setting(setting):
    results = (not_installed("a.py", analyzer="jscpd", measure="duplication",
                             population=Population.TEST),)
    verdict = judge(results, setting, owners_mac=False)
    assert verdict.missing == ("jscpd",)
    assert GateReason.MISSING_ANALYZER in verdict.reasons
    assert verdict.fails


def test_the_owners_mac_ask_lifts_missing_and_unmeasured_but_not_a_breach():
    results = (size("big.py", 401), not_installed("b.py", analyzer="jscpd", measure="duplication"),
               not_installed("c.py"))
    verdict = judge(results, SizeBudget.FAIL, owners_mac=True)
    assert verdict.owners_mac is True
    assert verdict.reasons == (GateReason.BREACH,)
    assert verdict.missing == ("jscpd", "scc")
    assert verdict.unmeasured != ()


def test_reasons_keep_their_order():
    results = (size("big.py", 401), not_installed("c.py"))
    verdict = judge(results, SizeBudget.FAIL, owners_mac=False)
    assert verdict.reasons == (GateReason.MISSING_ANALYZER, GateReason.BREACH,
                               GateReason.UNMEASURED)


def test_the_verdict_names_the_setting_and_each_languages_budget():
    verdict = judge((), SizeBudget.REPORT, owners_mac=False)
    assert verdict.setting is SizeBudget.REPORT
    assert verdict.budgets == tuple(sorted((name, 400) for name in EXTENSIONS))


def _judged(lines, *, base_lines, touched=True, setting=SizeBudget.FAIL):
    return judge((size("a.py", lines),), setting, owners_mac=False,
                 base={"a.py": BaseSide(touched=touched, lines=base_lines)})


@pytest.mark.parametrize("base_lines", [0, 399, 400, 401, 500])
@pytest.mark.parametrize("lines", [399, 400, 401, 499, 500, 501])
def test_the_guard_and_the_measurement_call_one_rule(lines, base_lines):
    refused = bool(guard_judge(
        [TouchedFile("a.py", "Python", Population.PRODUCTION, base_lines, lines)]))

    assert _judged(lines, base_lines=base_lines).fails is refused


def test_a_touched_file_that_shrank_but_stays_over_budget_is_listed_not_failed():
    verdict = judge((_test_size("tests/t.rs", 844, language="Rust"),), SizeBudget.FAIL,
                    owners_mac=False,
                    base={"tests/t.rs": BaseSide(touched=True, lines=1411)})

    assert verdict.breaches == (
        Breach("tests/t.rs", "Rust", 844, 800, Population.TEST, base_lines=1411, fails=False,
               held_at_base=True),)
    assert verdict.reasons == ()
    assert not verdict.fails


@pytest.mark.parametrize("base_lines", [500, 499, 0])
def test_a_touched_file_over_budget_no_smaller_than_at_the_base_fails(base_lines):
    verdict = _judged(500, base_lines=base_lines)

    assert verdict.breaches == (
        Breach("a.py", "Python", 500, 400, Population.PRODUCTION,
               base_lines=base_lines, fails=True, held_at_base=True),)
    assert verdict.reasons == (GateReason.BREACH,)


def test_an_untouched_file_over_budget_is_listed_not_failed():
    verdict = _judged(500, base_lines=500, touched=False)

    assert verdict.breaches == (
        Breach("a.py", "Python", 500, 400, Population.PRODUCTION, base_lines=500, fails=False,
               held_at_base=True),)
    assert not verdict.fails


def test_one_failing_file_fails_beside_a_listed_one():
    base = {"a.py": BaseSide(touched=False, lines=500), "b.py": BaseSide(touched=True, lines=0)}
    verdict = judge((size("a.py", 500), size("b.py", 401)), SizeBudget.FAIL, owners_mac=False,
                    base=base)

    assert [(item.path, item.fails) for item in verdict.breaches] == [
        ("a.py", False), ("b.py", True)]
    assert verdict.reasons == (GateReason.BREACH,)


def test_with_no_base_every_file_over_budget_fails_under_fail():
    verdict = judge((size("a.py", 401), _test_size("tests/t.py", 801)), SizeBudget.FAIL,
                    owners_mac=False)

    assert [(item.base_lines, item.fails) for item in verdict.breaches] == [(0, True), (0, True)]
    assert verdict.fails


@pytest.mark.parametrize("base", [None, {"a.py": BaseSide(touched=True, lines=0)}])
def test_under_report_nothing_fails_for_size_with_or_without_a_base(base):
    verdict = judge((size("a.py", 500),), SizeBudget.REPORT, owners_mac=False, base=base)

    assert [item.fails for item in verdict.breaches] == [False]
    assert not verdict.fails


def test_a_file_at_its_budget_is_within_it():
    assert _judged(400, base_lines=0).breaches == ()


def test_the_paths_over_budget_are_the_ones_a_base_is_needed_for():
    results = (size("a.py", 401), size("b.py", 400), _test_size("tests/t.py", 801),
               not_installed("c.py"))

    assert over_budget_paths(results) == ("a.py", "tests/t.py")
