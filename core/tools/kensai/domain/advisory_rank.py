"""Ranking and dating an advisory from the record the service published for it."""

from __future__ import annotations

import datetime

from kensai.domain.bookkeeping_shared import BookkeepingRefusal, calendar_date
from kensai.domain.score_vector_rank import rank_of_score_vectors

__all__ = [
    "PUBLISHED_DATE_LENGTH",
    "RATING_RANKS",
    "UNRATED",
    "published_date_of_record",
    "rank_of_record",
]

RATING_RANKS = {
    "critical": "Critical", "high": "High", "moderate": "Medium", "medium": "Medium", "low": "Low",
}
UNRATED = "unscored"
PUBLISHED_DATE_LENGTH = 10


def rank_of_record(advisory: str, record: dict) -> str:
    """The advisory's own severity from its published data: the named rating first, then a
    non-empty `severity` list as `rank_of_score_vectors` ranks or refuses it, and no rating at
    all `unscored`."""
    specific = record.get("database_specific")
    rating = specific.get("severity") if isinstance(specific, dict) else None
    if rating is not None:
        rank = RATING_RANKS.get(rating.lower()) if isinstance(rating, str) else None
        if rank is None:
            raise BookkeepingRefusal(
                f'the published data rates {advisory} "{rating}", which the tool cannot place '
                "on Critical, High, Medium or Low."
            )
        return rank
    vectors = record.get("severity")
    if isinstance(vectors, list) and vectors:
        return rank_of_score_vectors(advisory, vectors)
    return UNRATED


def published_date_of_record(advisory: str, record: dict) -> datetime.date:
    """The day the advisory's data says it was published, or a refusal naming the advisory."""
    value = record.get("published")
    day = calendar_date(value[:PUBLISHED_DATE_LENGTH]) if isinstance(value, str) else None
    if day is None:
        raise BookkeepingRefusal(
            f"the published data for {advisory} carries no publication date the tool can read."
        )
    return day
