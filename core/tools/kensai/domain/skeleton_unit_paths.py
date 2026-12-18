"""Judging a skeleton unit's path: whether it names the product root, a root-level Rust unit or `.`.

WHY THIS EXISTS: the product-skeleton launcher's Python half refused a unit by these predicates,
and they sat in a launcher over its size budget. They are lifted out unchanged so that file can
shrink before the command it runs is renamed. The half imports them from here.

Pure: it reads only the unit path it is handed.
"""

from __future__ import annotations

# The language, lowercased as its tree is looked up, whose tree makes the product root's manifest
# a virtual one, so that no crate can be placed there.
VIRTUAL_ROOT_MANIFEST_LANGUAGE = "rust"


# Not `normpath`, which turns "" into "." and would also fold a `.` segment inside a deeper path.
def is_product_root(unit: str) -> bool:
    """True when a unit path, its leading and trailing `/` already dropped, names the product root:
    it is empty or every segment of it is `.`."""
    return not unit or set(unit.split("/")) == {"."}


def is_rust_unit_at_the_root(unit: str, language: str) -> bool:
    """True when a unit of this language, at this normalized path, sits where the language's tree
    puts a virtual manifest, so that no crate can be placed there."""
    return language.lower() == VIRTUAL_ROOT_MANIFEST_LANGUAGE and is_product_root(unit)


def ends_in_dot_segment(unit: str) -> bool:
    """True when the last `/`-separated segment of a unit path, its leading and trailing `/`
    already dropped, is `.`, which names nothing a package could be called after."""
    return unit.split("/")[-1] == "."
