"""The one place a published score vector becomes a rank on Critical, High, Medium or Low.

Only a `CVSS_V3` vector is ranked, by its base score: FIRST, Common Vulnerability Scoring System
v3.1 Specification Document, the equations of section 7.1, the weights of section 7.4 and the
Roundup of Appendix A (https://www.first.org/cvss/v3.1/specification-document). A `CVSS:3.0/`
vector is scored by the same equations. A vector the rule cannot rank is refused rather than
listed as unrated, because it may be the Critical one.
"""

from __future__ import annotations

from kensai.domain.bookkeeping_shared import BookkeepingRefusal

__all__ = ["rank_of_score_vectors"]

_RANKED_TYPE = "CVSS_V3"
_PREFIXES = ("CVSS:3.0/", "CVSS:3.1/")

# Each base metric with the weight of each value it may take.
_IMPACT_WEIGHTS = {"H": 0.56, "L": 0.22, "N": 0.0}
_WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "PR": {"N": 0.85, "L": 0.62, "H": 0.27},
    "UI": {"N": 0.85, "R": 0.62},
    "S": {"U": None, "C": None},
    "C": _IMPACT_WEIGHTS,
    "I": _IMPACT_WEIGHTS,
    "A": _IMPACT_WEIGHTS,
}
# Privileges weigh more when the vulnerability reaches past its own scope.
_PRIVILEGES_WHEN_SCOPE_CHANGES = {"N": 0.85, "L": 0.68, "H": 0.5}
_SCOPE_CHANGED = "C"

# The lowest base score of each rank, highest first; a score under all of them is `Low`.
_RANK_FLOORS = ((9.0, "Critical"), (7.0, "High"), (4.0, "Medium"))
_LOWEST_RANK = "Low"


def rank_of_score_vectors(advisory: str, vectors: list) -> str:
    """The rank of a record that has no named rating, from the non-empty `severity` list it
    publishes: the highest its `CVSS_V3` vectors give. Entries of other types are not read.
    Raises `BookkeepingRefusal`, naming the advisory, where the list holds no `CVSS_V3` entry
    or any `CVSS_V3` vector cannot be read."""
    published = [
        entry.get("score")
        for entry in vectors
        if isinstance(entry, dict) and entry.get("type") == _RANKED_TYPE
    ]
    if not published:
        raise BookkeepingRefusal(
            f"the published data rates {advisory} only by a score vector that is not CVSS_V3, "
            "the one type the tool turns into Critical, High, Medium or Low."
        )
    readings = [_base_metrics_of(vector) for vector in published]
    if None in readings:
        raise BookkeepingRefusal(
            f"the published data rates {advisory} by a CVSS_V3 vector the tool cannot read, so "
            f"the tool cannot place {advisory} on Critical, High, Medium or Low."
        )
    return _rank_of_score(max(_score_of(metrics) for metrics in readings))


def base_score_of(vector: object) -> float | None:
    """The CVSS base score of a published vector, or None where it cannot be read."""
    metrics = _base_metrics_of(vector)
    return None if metrics is None else _score_of(metrics)


def _base_metrics_of(vector: object) -> dict[str, str] | None:
    """The eight base metrics of a vector with their values, or None where it cannot be read: a
    string with a version 3 prefix, every part `<metric>:<value>`, and each base metric in
    exactly one part with a value from its list. Parts naming other metrics are not read."""
    if not isinstance(vector, str) or not vector.startswith(_PREFIXES):
        return None
    metrics: dict[str, str] = {}
    for part in vector.split("/")[1:]:
        name, _, value = part.partition(":")
        if part.count(":") != 1 or not name or not value:
            return None
        if name not in _WEIGHTS:
            continue
        if name in metrics or value not in _WEIGHTS[name]:
            return None
        metrics[name] = value
    return metrics if len(metrics) == len(_WEIGHTS) else None


def _score_of(metrics: dict[str, str]) -> float:
    """The base score of the eight base metrics."""
    changed = metrics["S"] == _SCOPE_CHANGED
    privileges = _PRIVILEGES_WHEN_SCOPE_CHANGES if changed else _WEIGHTS["PR"]
    exploitability = (
        8.22
        * _WEIGHTS["AV"][metrics["AV"]]
        * _WEIGHTS["AC"][metrics["AC"]]
        * privileges[metrics["PR"]]
        * _WEIGHTS["UI"][metrics["UI"]]
    )
    impact = _impact_of(metrics, changed)
    if impact <= 0:
        return 0.0
    scale = 1.08 if changed else 1.0
    return _round_up(min(scale * (impact + exploitability), 10.0))


def _impact_of(metrics: dict[str, str], changed: bool) -> float:
    """The impact sub-score, which a changed scope computes by its own equation."""
    kept = 1.0
    for name in ("C", "I", "A"):
        kept *= 1.0 - _IMPACT_WEIGHTS[metrics[name]]
    lost = 1.0 - kept
    if changed:
        return 7.52 * (lost - 0.029) - 3.25 * (lost - 0.02) ** 15
    return 6.42 * lost


def _round_up(value: float) -> float:
    """The smallest number with one decimal that is not under `value`, worked in integers so a
    float error cannot push a score up a tenth."""
    scaled = round(value * 100_000)
    if scaled % 10_000 == 0:
        return scaled / 100_000
    return (scaled // 10_000 + 1) / 10


def _rank_of_score(score: float) -> str:
    return next((rank for floor, rank in _RANK_FLOORS if score >= floor), _LOWEST_RANK)
