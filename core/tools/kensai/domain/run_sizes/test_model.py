"""A run record's types and its JSON form."""
import json

import pytest

from kensai.domain.code_quality.budget import FILE_BUDGET
from kensai.domain.code_quality.model import Population
from kensai.domain.run_sizes.model import (
    BUDGET_LINES, CAP_TOKENS, Access, Cost, CostGap, FileSize, NotSized, RunRecord,
    from_json, to_json,
)


def record(files=(), cost=None):
    return RunRecord(
        run_id="r1", walk_id="w1", project="p", key="k", skill="s", provider="claude",
        model="m", began="2026-12-09T10:00:00+00:00", ended="2026-12-09T10:05:00+00:00",
        files=tuple(files), uncounted_read=2, uncounted_changed=1,
        cost=cost or Cost(classes=(("m", "input", 10), ("m", "output", 5)), peak_context=100))


def sized(path="a.py", access=Access.READ, lines=10):
    return FileSize(path, access, "Python", Population.PRODUCTION, lines, None)


def unsized(path="/x/y.py"):
    return FileSize(path, Access.CHANGED, None, None, None, NotSized.OUTSIDE)


def test_constants_are_the_owners_figures():
    assert (CAP_TOKENS, BUDGET_LINES) == (250_000, 400)


def test_record_round_trips_through_json():
    original = record([sized(), sized("b.py", Access.CHANGED, 401), unsized()])
    assert from_json(to_json(original)) == original


def test_an_unsized_file_is_null_with_its_reason():
    data = json.loads(to_json(record([unsized()])))
    assert data["files"][0]["lines"] is None
    assert data["files"][0]["not_sized"] == NotSized.OUTSIDE.value
    assert data["schema"] == 1


def test_a_cost_gap_carries_no_figure():
    data = json.loads(to_json(record(cost=Cost(classes=(), peak_context=None,
                                               gap=CostGap.NO_RUN_LOG))))
    assert data["cost"] == {"classes": [], "gap": "run log not found", "over_cap": None,
                            "peak_context": None}
    with pytest.raises(ValueError):
        Cost(classes=(("m", "input", 1),), peak_context=None, gap=CostGap.NO_USAGE)


def test_over_cap_is_strictly_above_250000():
    assert Cost((), 250_000).over_cap is False
    assert Cost((), 250_001).over_cap is True
    assert Cost((), None).over_cap is None


def test_the_written_record_says_whether_the_peak_is_over_the_cap():
    """CP-2505: the record holds whether the peak is over 250,000, so a reader of the file finds
    it beside the peak; a run with no peak has no answer, never `false`."""
    def written(peak):
        return json.loads(to_json(record(cost=Cost((("m", "input", 1),), peak))))["cost"]

    assert written(250_001)["over_cap"] is True
    assert written(250_000)["over_cap"] is False
    assert written(None)["over_cap"] is None


def test_a_file_size_with_both_or_neither_is_refused():
    with pytest.raises(ValueError):
        FileSize("a.py", Access.READ, None, None, 3, NotSized.OUTSIDE)
    with pytest.raises(ValueError):
        FileSize("a.py", Access.READ, None, None, None, None)


def test_run_sizes_budget_is_the_file_budget():
    assert BUDGET_LINES == FILE_BUDGET["Python"]
