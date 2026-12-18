"""The base reader gives each file as a change's base holds it, through the process runner."""
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.base_sizes import GitBaseSizes
from kensai.domain.code_quality.model import BaseSide, Population, SourceFile
from kensai.ports.code_quality import AnalysisError
from kensai.ports.process_runner import CompletedBytes, ProcessRunner

BASE = "a" * 40
BLOB = "b" * 40
LISTED = f"100644 blob {BLOB}\ta.py\0".encode()
ROOT = Path("/product")


def source(content):
    return SourceFile("a.py", "Python", Population.PRODUCTION, content)


def reader_over(*results):
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run_bytes.side_effect = list(results)
    return GitBaseSizes(runner=runner, git="git", root=ROOT, environment={}, revision=BASE), runner


def ok(stdout):
    return CompletedBytes(0, stdout, "")


def test_a_path_the_base_holds_gives_its_counted_lines():
    reader, runner = reader_over(ok(LISTED), ok(b"one\r\ntwo\n\xff"))
    assert reader.side(source(b"one\n")) == BaseSide(touched=True, lines=3, held=True)
    assert reader.revision() == BASE
    assert [call.args[0][-2:] for call in runner.run_bytes.call_args_list] == [
        ["--", "a.py"], ["blob", BLOB]]
    assert {call.kwargs["cwd"] for call in runner.run_bytes.call_args_list} == {ROOT}


def test_a_path_the_base_does_not_hold_gives_zero():
    reader, _ = reader_over(ok(b""))
    assert reader.side(source(b"one\n")) == BaseSide(touched=True, lines=0, held=False)


def test_a_path_unchanged_from_the_base_is_untouched():
    reader, _ = reader_over(ok(LISTED), ok(b"one\ntwo\n"))
    assert reader.side(source(b"one\ntwo\n")) == BaseSide(touched=False, lines=2, held=True)


@pytest.mark.parametrize("results", [
    [CompletedBytes(128, b"", "fatal: not a tree object")],
    [ok(LISTED), CompletedBytes(128, b"", "fatal: bad object")],
    [FileNotFoundError("git")],
])
def test_a_git_that_cannot_be_read_is_an_analysis_error(results):
    reader, _ = reader_over(*results)
    with pytest.raises(AnalysisError, match=BASE):
        reader.side(source(b"one\n"))
