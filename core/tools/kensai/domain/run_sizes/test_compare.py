"""The answer over a set of records: groups by file size, medians per class, the cap's share."""
import json

from kensai.domain.code_quality.model import Population
from kensai.domain.run_sizes.compare import compare, render_json, render_text
from kensai.domain.run_sizes.model import (
    Access, Cost, CostGap, FileSize, NotSized, RunRecord,
)


def sized(lines, access=Access.READ, population=Population.PRODUCTION):
    return FileSize(f"f{lines}.py", access, "Python", population, lines, None)


def unsized(access=Access.READ):
    return FileSize("u.py", access, None, None, None, NotSized.NO_REVISION)


def run(run_id, files, *, provider="claude", classes=(("m", "input", 100),), peak=1000, gap=None):
    cost = Cost((), None, gap) if gap else Cost(classes, peak)
    return RunRecord(run_id, None, "p", "k", "s", provider, "m", None, None, tuple(files), 0, 0,
                     cost)


def half(comparison, provider="claude", access="read"):
    [result] = [item for item in comparison.providers if item.provider == provider]
    return getattr(result, access)


def test_runs_split_by_their_largest_production_file():
    result = compare([run("a", [sized(401)]), run("b", [sized(400)]),
                      run("c", [sized(10), sized(500)])])
    assert (half(result).over.runs, half(result).within.runs) == (2, 1)


def test_read_and_changed_are_compared_apart():
    record = run("a", [sized(500, Access.READ), sized(10, Access.CHANGED)])
    result = compare([record])
    assert (half(result).over.runs, half(result, access="changed").within.runs) == (1, 1)
    assert half(result).within.runs == 0 and half(result, access="changed").over.runs == 0


def test_medians_are_per_class_never_summed():
    records = [run(str(n), [sized(10)], classes=(("m", "input", n), ("m", "output", 1)))
               for n in (10, 20, 40)]
    medians = dict(half(compare(records)).within.medians)
    assert medians["input"] == 20 and medians["output"] == 1
    assert medians["thinking"] is None


def test_over_cap_count_and_share():
    peaks = (100_000, 250_000, 250_001, 90_000)
    group = half(compare([run(str(i), [sized(10)], peak=p) for i, p in enumerate(peaks)])).within
    assert (group.over_cap, group.measured) == (1, 4)
    assert "Peak context over 250,000 tokens: 1 of 4 runs (25%)" in render_text(
        compare([run(str(i), [sized(10)], peak=p) for i, p in enumerate(peaks)]), "records")


def test_an_unsized_production_file_leaves_the_run_out_counted():
    result = compare([run("a", [sized(500), unsized()]), run("b", [sized(10)])])
    assert (half(result).over.runs, half(result).within.runs, half(result).unsized) == (0, 1, 1)


def test_a_run_with_a_cost_gap_is_left_out_counted():
    result = compare([run("a", [sized(10)]), run("b", [sized(10)], gap=CostGap.NO_USAGE)])
    group = half(result).within
    assert (group.runs, group.no_cost) == (2, 1)
    assert dict(group.medians)["input"] == 100


def test_providers_are_compared_apart():
    result = compare([run("a", [sized(10)]),
                      run("b", [sized(10)], provider="codex", classes=(("m", "cached_input", 5),))])
    assert [item.provider for item in result.providers] == ["claude", "codex"]
    assert [name for name, _ in half(result, "codex").within.medians] == [
        "input", "cached_input", "cache_write_input", "output", "reasoning_output"]


def test_test_files_do_not_decide_the_group():
    result = compare([run("a", [sized(10), sized(900, population=Population.TEST)])])
    assert (half(result).within.runs, half(result).over.runs, half(result).none) == (1, 0, 0)
    only_tests = compare([run("b", [sized(900, population=Population.TEST)])])
    assert half(only_tests).none == 1


def test_json_carries_the_same_figures():
    result = compare([run("a", [sized(500)], peak=300_000), run("b", [sized(10)])])
    data = json.loads(render_json(result, "recs"))
    group = data["providers"]["claude"]["read"]["over_budget"]
    assert (data["records"], data["records_dir"], data["budget_lines"], data["cap_tokens"]) == (
        2, "recs", 400, 250000)
    assert group["runs"] == 1 and group["over_cap"] == 1 and group["over_cap_percent"] == 100
    assert group["median_tokens"]["thinking"] is None
    empty = json.loads(render_json(compare([]), "recs"))
    assert empty == {"records": 0, "records_dir": "recs", "budget_lines": 400,
                     "cap_tokens": 250000, "providers": {}}


def test_text_follows_the_fixed_words():
    text = render_text(compare([run("a", [sized(500)], provider="codex",
                                    classes=(("m", "input", 7), ("m", "output", 3)))]), "recs")
    assert text.splitlines()[:5] == [
        "Run size against cost: 1 run-size records from recs.",
        "A production file is over budget when it has more than 400 counted lines.",
        "",
        "Provider codex",
        "  Codex counts its cached input inside input as well as in cached_input."]
    assert "    Runs whose largest production file read is over budget: 1" in text
    assert ("      Median tokens: input=7 cached_input=not reported cache_write_input=not reported "
            "output=3 reasoning_output=not reported") in text
    assert ("    Runs whose production files read are all within budget: 0\n"
            "      No runs in this group.") in text
    assert render_text(compare([]), "recs") == "No run-size records in recs."
