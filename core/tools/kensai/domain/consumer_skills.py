"""Names the entries of a consumer's skills folder that are no journey seat's skill."""

from __future__ import annotations

from collections.abc import Iterable

__all__ = ["consumer_skills_extras"]


def consumer_skills_extras(
    entry_names: Iterable[str], seat_skill_names: Iterable[str]
) -> tuple[str, ...]:
    """The entries a consumer's `.claude/skills/` holds that are no journey seat's skill, in byte
    order of name. A name starting with a dot is not read."""
    seat_names = set(seat_skill_names)
    extras = {name for name in entry_names if not name.startswith(".") and name not in seat_names}
    return tuple(sorted(extras, key=lambda name: name.encode("utf-8")))
