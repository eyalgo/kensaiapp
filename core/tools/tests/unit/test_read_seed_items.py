"""Tests of the program that writes a seed's items as the item grammar reads them.

`run` is handed in-memory streams, so no process starts and no real stream is read.
"""

from __future__ import annotations

import io
import json

import pytest

from kensai.entrypoints.read_seed_items import main, run
from testing.seed_item_lines import SHARED_ITEMS


def _seed(*item_texts: str) -> bytes:
    """A seed whose route section holds the items given, one after another."""
    return ("\n".join(["## Stations", *item_texts]) + "\n").encode("utf-8")


def _run(incoming: bytes) -> tuple[int, str, str]:
    outgoing, diagnostics = io.StringIO(), io.StringIO()
    status = run(io.BytesIO(incoming), outgoing, diagnostics)
    return status, outgoing.getvalue(), diagnostics.getvalue()


@pytest.mark.parametrize("entry", SHARED_ITEMS, ids=[entry.name for entry in SHARED_ITEMS])
def test_each_shared_item_is_written_as_the_one_object_its_own_fields_give(entry):
    status, written, diagnostics = _run(_seed(entry.text))

    assert status == 0
    assert diagnostics == ""
    assert json.loads(written) == [
        {
            "tick": None if entry.tick is None else entry.tick.name.lower(),
            "name": entry.name,
            "slug": entry.slug,
        }
    ]


def test_a_text_with_no_stations_line_writes_an_empty_array_and_returns_0():
    status, written, diagnostics = _run(b"- [ ] one \xe2\x80\x94 clause\n")

    assert status == 0
    assert json.loads(written) == []
    assert diagnostics == ""


def test_non_utf8_input_returns_1_writes_one_line_to_diagnostics_and_nothing_to_output():
    status, written, diagnostics = _run(b"## Stations\n- [ ] \xff\xfe \xe2\x80\x94 clause\n")

    assert status == 1
    assert written == ""
    assert len(diagnostics.splitlines()) == 1
    assert diagnostics.startswith("error: ")


def test_two_items_come_out_in_text_order():
    status, written, _ = _run(_seed("- [x] first-one — a clause", "- [ ] second-one — a clause"))

    assert status == 0
    assert [item["slug"] for item in json.loads(written)] == ["first-one", "second-one"]


def test_a_non_ascii_name_is_written_ascii_escaped():
    status, written, _ = _run(_seed("- [ ] caf\u00e9 \u2014 a clause"))

    assert status == 0
    assert written.isascii()
    assert json.loads(written)[0]["name"] == "caf\u00e9"


def test_an_argument_exits_2():
    with pytest.raises(SystemExit) as refused:
        main(["unexpected"])

    assert refused.value.code == 2
