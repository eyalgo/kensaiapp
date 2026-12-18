"""Layer-1 tests of `install_behave_starter._refusal_reason`.

The reason is read from a builder's captured output.

WHY THIS FILE EXISTS: these tests sat in `test_install_behave_starter.py`, a file over its test
file budget, which the rename of the commit builder had to touch. They moved here with every
assertion unchanged.
"""

from __future__ import annotations

import subprocess

import install_behave_starter as installer


def _builder_result(*, returncode=1, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def test_the_refusal_reason_is_the_last_non_blank_line_of_stderr():
    result = _builder_result(stderr="noise\n  the reason  \n\n", stdout="not this\n")

    assert installer._refusal_reason(result) == "the reason"


def test_the_refusal_reason_is_read_from_stdout_when_stderr_is_blank():
    result = _builder_result(stderr=" \n", stdout="first\nthe reason\n")

    assert installer._refusal_reason(result) == "the reason"


def test_a_builder_that_printed_nothing_is_named_by_its_exit_status():
    result = _builder_result(returncode=3)

    assert installer._refusal_reason(result) == "the commit builder exited with status 3"
