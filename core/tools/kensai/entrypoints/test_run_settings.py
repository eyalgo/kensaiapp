"""Tests of the command that adds environment entries to a run's settings document."""

from __future__ import annotations

import json

import pytest
from kensai.entrypoints.run_settings import main


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """Run the command; its exit status, what it printed on stdout and on stderr."""
    status = main(list(argv))
    captured = capsys.readouterr()
    return status, captured.out, captured.err


def test_an_empty_document_gets_an_env_of_the_pairs(capsys):
    status, out, err = _run(capsys, "--settings", "", "A=1")

    assert (status, err) == (0, "")
    assert out == '{"env": {"A": "1"}}\n'


def test_a_document_of_only_whitespace_counts_as_empty(capsys):
    status, out, _ = _run(capsys, "--settings", "  \n", "A=1")

    assert status == 0
    assert json.loads(out) == {"env": {"A": "1"}}


def test_existing_env_entries_and_other_keys_are_kept(capsys):
    document = json.dumps({"env": {"KEPT": "yes"}, "hooks": {"PreToolUse": []}})

    status, out, _ = _run(capsys, "--settings", document, "A=1")

    assert status == 0
    assert json.loads(out) == {"env": {"KEPT": "yes", "A": "1"}, "hooks": {"PreToolUse": []}}


def test_a_document_with_no_env_gets_one_beside_its_other_keys(capsys):
    status, out, _ = _run(capsys, "--settings", '{"model": "m"}', "A=1")

    assert status == 0
    assert json.loads(out) == {"model": "m", "env": {"A": "1"}}


def test_a_later_pair_of_the_same_name_wins(capsys):
    status, out, _ = _run(capsys, "--settings", "", "A=1", "B=2", "A=3")

    assert status == 0
    assert json.loads(out) == {"env": {"A": "3", "B": "2"}}


def test_a_pair_replaces_the_same_name_already_in_env(capsys):
    status, out, _ = _run(capsys, "--settings", '{"env": {"A": "old"}}', "A=new")

    assert status == 0
    assert json.loads(out) == {"env": {"A": "new"}}


def test_a_value_may_hold_an_equals_sign_and_slashes(capsys):
    status, out, _ = _run(capsys, "--settings", "", "PATH_X=/a/b=c/d.jsonl")

    assert status == 0
    assert json.loads(out) == {"env": {"PATH_X": "/a/b=c/d.jsonl"}}


def test_a_pair_may_have_an_empty_value(capsys):
    status, out, _ = _run(capsys, "--settings", "", "A=")

    assert status == 0
    assert json.loads(out) == {"env": {"A": ""}}


def test_no_pairs_leaves_the_document_as_it_was(capsys):
    status, out, _ = _run(capsys, "--settings", '{"model": "m"}')

    assert status == 0
    assert json.loads(out) == {"model": "m"}


@pytest.mark.parametrize(
    ("argv", "naming"),
    [
        (["--settings", "{not json", "A=1"], "not valid JSON"),
        (["--settings", "[1, 2]", "A=1"], "not a JSON object"),
        (["--settings", '{"env": "text"}', "A=1"], "env is not a JSON object"),
        (["--settings", "", "NOEQUALS"], "NOEQUALS"),
        (["--settings", "", "=value"], "=value"),
        (["A=1"], "--settings"),
        (["--settings"], "--settings"),
    ],
)
def test_each_bad_input_exits_2_naming_it(capsys, argv, naming):
    status, out, err = _run(capsys, *argv)

    assert status == 2
    assert out == ""
    assert err.startswith("run_settings: ")
    assert err.count("\n") == 1
    assert naming in err
