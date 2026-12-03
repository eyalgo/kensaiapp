"""The depth case of the change-step reader: a state file nested past the JSON parser's depth.

The file is 100000 opening brackets and then 100000 closing ones. `json.loads` of its text raises
RecursionError on the Python the product's test command runs, and the first test asserts that of
its own fixture, so no case here can pass on a file the parser reads. The reader answers it as
unreadable. That the server passes the answer on as a tool result, and not as a protocol error, is
checked through a started server in `e2e/test_change_step_depth_e2e.py`.
"""

from __future__ import annotations

import json

import pytest
from kensai_mcp.adapters.journey import DiskChangeStateFiles
from kensai_mcp.domain.journey import change_step_reading
from kensai_mcp.domain.journey.change_step_reading import ChangeStatus, ChangeStepReader
from server_test_support import PROJECT, too_deep_instance


def test_the_fixture_is_deep_enough_that_the_parser_itself_fails(too_deep_instance):
    text = DiskChangeStateFiles().read_text(
        too_deep_instance / "system" / "logs" / f"chain-change-{PROJECT}-state.json"
    )

    with pytest.raises(RecursionError):
        json.loads(text)


def test_read_answers_a_too_deeply_nested_file_as_unreadable(too_deep_instance):
    reading = ChangeStepReader(DiskChangeStateFiles()).read(too_deep_instance, PROJECT)

    assert reading.status is ChangeStatus.UNREADABLE
    assert reading.steps == ()


def test_the_docstring_rule_for_unreadable_names_a_file_nested_past_the_depth():
    rules = change_step_reading.__doc__.split("\n- ")
    unreadable_rule = next(rule for rule in rules if " unreadable" in rule)

    assert "nested" in unreadable_rule
