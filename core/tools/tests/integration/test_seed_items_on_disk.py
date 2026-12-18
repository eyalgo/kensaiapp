"""The item grammar over every seed git tracks in this repository."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from kensai.domain.seed_item_judgment import judge_seed, stamped_items
from kensai.domain.seed_items import check_items, parse_items
from kensai.domain.seed_positions import SEEDBED_FOLDERS, seed_name
from kensai.entrypoints.check_seed_items import SETUP_TEMPLATES

REPO = Path(__file__).resolve().parents[4]

# This test's own count of the lines that start an item. No module reads items through it.
_STARTS_AN_ITEM = re.compile(r"[ \t]*[-*+][ \t]+\[.\]")


@pytest.fixture(scope="module")
def seeds():
    """Every tracked seed's text by its path."""
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--", *SEEDBED_FOLDERS],
        capture_output=True, check=True,
    ).stdout.decode("utf-8")
    found = {
        path: (REPO / path).read_bytes().decode("utf-8")
        for path in listed.split("\0")
        if seed_name(path) is not None
    }
    assert found, "no tracked seed was found, so nothing would be proved"
    return found


def _item_starting_lines(text):
    numbers, inside = [], False
    for number, line in enumerate(text.split("\n"), start=1):
        if inside and line.startswith("## "):
            break
        if inside and _STARTS_AN_ITEM.match(line):
            numbers.append(number)
        inside = inside or line.startswith("## Stations")
    return numbers


def test_every_tracked_seed_is_read_item_for_item(seeds):
    differing = {
        path: (read, counted)
        for path, text in seeds.items()
        if (read := [item.line for item in parse_items(text)])
        != (counted := _item_starting_lines(text))
    }

    assert differing == {}
    assert any(_item_starting_lines(text) for text in seeds.values())


def test_no_item_on_disk_is_malformed(seeds):
    malformed = [
        (path, item.line, item.malformations)
        for path, text in seeds.items()
        for item in check_items(text)
    ]

    assert malformed == []


def test_every_setup_template_item_is_well_formed_and_matches_itself_as_stamped():
    texts = [(REPO / "core" / path).read_text(encoding="utf-8") for path in SETUP_TEMPLATES]
    stamped = stamped_items(texts)

    for text in texts:
        assert parse_items(text)
        assert check_items(text) == []
        assert judge_seed(text, [], stamped) == []
