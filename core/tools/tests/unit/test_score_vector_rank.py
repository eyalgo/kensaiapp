"""Layer 1: the rule that turns an advisory's score vectors into one rank, or refuses them."""

from __future__ import annotations

import pytest

from kensai.domain.bookkeeping_shared import BookkeepingRefusal
from kensai.domain.score_vector_rank import base_score_of, rank_of_score_vectors

ADVISORY = "RUSTSEC-2021-0003"
NOT_CVSS_V3 = (
    f"the published data rates {ADVISORY} only by a score vector that is not CVSS_V3, the one "
    "type the tool turns into Critical, High, Medium or Low."
)
UNREADABLE = (
    f"the published data rates {ADVISORY} by a CVSS_V3 vector the tool cannot read, so the tool "
    f"cannot place {ADVISORY} on Critical, High, Medium or Low."
)

CRITICAL_VECTOR = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
MEDIUM_VECTOR = "CVSS:3.0/AV:N/AC:L/PR:N/UI:R/S:U/C:L/I:L/A:N"
SHORT_VECTOR = "CVSS:3.1/AV:N/AC:L"

SCORED_VECTORS = [
    (CRITICAL_VECTOR, 9.8, "Critical"),
    ("CVSS:3.1/AV:N/AC:L/PR:L/UI:R/S:C/C:H/I:H/A:H", 9.0, "Critical"),
    ("CVSS:3.1/AV:N/AC:L/PR:L/UI:R/S:C/C:H/I:H/A:L", 8.9, "High"),
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N/E:U/CR:L", 7.5, "High"),
    ("CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:L/A:L", 7.0, "High"),
    ("CVSS:3.1/AV:N/AC:L/PR:H/UI:R/S:C/C:H/I:L/A:N", 6.9, "Medium"),
    (MEDIUM_VECTOR, 5.4, "Medium"),
    ("CVSS:3.1/AV:N/AC:H/PR:N/UI:N/S:C/C:L/I:N/A:N", 4.0, "Medium"),
    ("CVSS:3.1/AV:N/AC:H/PR:H/UI:R/S:U/C:L/I:L/A:L", 3.9, "Low"),
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0, "Low"),
    # A changed scope can carry the sum past the top of the scale, and can have no impact at all.
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0, "Critical"),
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:N/I:N/A:N", 0.0, "Low"),
]


def cvss_v3(score):
    return {"type": "CVSS_V3", "score": score}


@pytest.mark.parametrize(("vector", "score", "rank"), SCORED_VECTORS)
def test_a_readable_vector_gets_the_rank_of_its_base_score(vector, score, rank):
    assert rank_of_score_vectors(ADVISORY, [cvss_v3(vector)]) == rank


@pytest.mark.parametrize(("vector", "score", "rank"), SCORED_VECTORS)
def test_a_readable_vector_has_the_base_score_the_spec_gives(vector, score, rank):
    assert base_score_of(vector) == score


def test_the_base_metrics_are_read_in_any_order():
    reordered = "CVSS:3.1/A:H/I:H/C:H/S:U/UI:N/PR:N/AC:L/AV:N"
    assert rank_of_score_vectors(ADVISORY, [cvss_v3(reordered)]) == "Critical"


def test_a_repeated_metric_outside_the_base_eight_is_not_read():
    vector = f"{CRITICAL_VECTOR}/E:U/E:P"
    assert rank_of_score_vectors(ADVISORY, [cvss_v3(vector)]) == "Critical"


@pytest.mark.parametrize(
    "other",
    [{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N"}, "not an object"],
    ids=["a-cvss-v4-entry", "a-non-object-item"],
)
def test_a_cvss_v3_entry_is_ranked_alone_beside_other_items(other):
    assert rank_of_score_vectors(ADVISORY, [other, cvss_v3(MEDIUM_VECTOR)]) == "Medium"
    assert rank_of_score_vectors(ADVISORY, [cvss_v3(MEDIUM_VECTOR), other]) == "Medium"


@pytest.mark.parametrize(
    "vectors",
    [[MEDIUM_VECTOR, CRITICAL_VECTOR], [CRITICAL_VECTOR, MEDIUM_VECTOR]],
    ids=["highest-last", "highest-first"],
)
def test_several_readable_vectors_take_the_highest_rank(vectors):
    assert rank_of_score_vectors(ADVISORY, [cvss_v3(v) for v in vectors]) == "Critical"


@pytest.mark.parametrize(
    "vectors",
    [
        [{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N"}],
        [{"type": "CVSS_V2", "score": "AV:N/AC:L/Au:N/C:P/I:P/A:P"}],
        [{"type": "Ubuntu", "score": "medium"}],
        ["x"],
        [{"score": CRITICAL_VECTOR}],
        [{"type": "cvss_v3", "score": CRITICAL_VECTOR}],
    ],
    ids=["cvss-v4", "cvss-v2", "ubuntu", "non-object", "no-type", "lower-case-type"],
)
def test_a_list_with_no_cvss_v3_entry_is_refused(vectors):
    with pytest.raises(BookkeepingRefusal) as refusal:
        rank_of_score_vectors(ADVISORY, vectors)
    assert str(refusal.value) == NOT_CVSS_V3


@pytest.mark.parametrize(
    "entry",
    [
        cvss_v3(SHORT_VECTOR),
        cvss_v3(f"{CRITICAL_VECTOR}/A:L"),
        cvss_v3(CRITICAL_VECTOR.replace("CVSS:3.1/", "CVSS:4.0/")),
        cvss_v3(CRITICAL_VECTOR.removeprefix("CVSS:3.1/")),
        cvss_v3("CVSS:3.1/"),
        cvss_v3(9.8),
        {"type": "CVSS_V3"},
        cvss_v3(CRITICAL_VECTOR.replace("AV:N", "av:n")),
        cvss_v3(CRITICAL_VECTOR.replace("AV:N", "AV:n")),
        cvss_v3(CRITICAL_VECTOR.replace("AV:N", "AV:X")),
        cvss_v3(CRITICAL_VECTOR.replace("/AC:L", "//AC:L")),
        cvss_v3(f"{CRITICAL_VECTOR}/"),
        cvss_v3(f"{CRITICAL_VECTOR}/E"),
        cvss_v3(f"{CRITICAL_VECTOR}/E:"),
        cvss_v3(f"{CRITICAL_VECTOR}/:H"),
        cvss_v3(f"{CRITICAL_VECTOR}/E:P:X"),
    ],
    ids=[
        "six-base-metrics-missing",
        "repeated-base-metric",
        "version-4-prefix",
        "no-prefix",
        "nothing-after-the-prefix",
        "numeric-score",
        "missing-score",
        "lower-case-metric",
        "lower-case-value",
        "value-outside-its-list",
        "empty-part",
        "trailing-slash",
        "part-with-no-colon",
        "part-with-no-value",
        "part-with-no-metric",
        "part-with-two-colons",
    ],
)
def test_an_unreadable_cvss_v3_vector_is_refused(entry):
    with pytest.raises(BookkeepingRefusal) as refusal:
        rank_of_score_vectors(ADVISORY, [entry])
    assert str(refusal.value) == UNREADABLE


@pytest.mark.parametrize(
    "vectors",
    [[CRITICAL_VECTOR, SHORT_VECTOR], [SHORT_VECTOR, CRITICAL_VECTOR]],
    ids=["unreadable-last", "unreadable-first"],
)
def test_one_unreadable_vector_refuses_a_record_that_also_has_a_readable_one(vectors):
    with pytest.raises(BookkeepingRefusal) as refusal:
        rank_of_score_vectors(ADVISORY, [cvss_v3(v) for v in vectors])
    assert str(refusal.value) == UNREADABLE
