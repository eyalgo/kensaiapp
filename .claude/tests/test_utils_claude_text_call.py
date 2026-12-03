"""Characterization tests for the login-based `claude -p` helper.

Deterministic: the two halves of `claude_text_call` are tested apart from the call itself. The
request builder is handed an environment and runs nothing. The result reader is handed a
`subprocess.CompletedProcess` the test builds. So there is no live model call and no network, and
nothing in `scripts.utils` is patched. One test drives the edge itself, against a stand-in
`claude` that is alone on a PATH the test sets, so the options the edge runs it with are pinned
too. These pin two things the helper must always do: hand the prompt to `claude` on stdin and
read the assistant text from the CLI's JSON ``result`` field, and fail loudly (rather than return
an empty description) when the call produces nothing usable.
"""

import json
import subprocess
import sys

import pytest

from scripts.utils import claude_text_call, claude_text_request, claude_text_result


def _finished(returncode: int, stdout: str, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["claude"], returncode, stdout, stderr)


def test_claude_text_call_extracts_result():
    """The assistant text is read from the CLI's JSON ``result`` field, and the
    prompt is handed to the subprocess on stdin (never as an argv element, which
    would risk the OS argument-length limit on a large prompt)."""
    command, options = claude_text_request("a long improvement prompt", "some-model", {})

    assert options["input"] == "a long improvement prompt"  # prompt via stdin
    assert "a long improvement prompt" not in command       # not in argv
    assert command[:2] == ["claude", "-p"]
    assert command[command.index("--model") + 1] == "some-model"

    answer = _finished(0, json.dumps({"type": "result", "result": "hello"}))
    assert claude_text_result(answer) == "hello"


def test_the_request_runs_nested_without_the_session_guard():
    """CLAUDECODE is dropped so `claude -p` can run inside a Claude Code session; every other
    variable is handed on as it was."""
    _, options = claude_text_request("p", "m", {"CLAUDECODE": "1", "HOME": "/home/someone"})

    assert options["env"] == {"HOME": "/home/someone"}


def test_claude_text_call_errors_on_empty():
    """Empty stdout or a non-zero exit raises a clear error rather than silently
    returning an empty description."""
    with pytest.raises(RuntimeError):
        claude_text_result(_finished(0, ""))

    with pytest.raises(RuntimeError, match="boom"):
        claude_text_result(_finished(1, "", "boom"))


def test_output_that_is_not_the_expected_json_raises():
    with pytest.raises(RuntimeError, match="unparseable"):
        claude_text_result(_finished(0, "not json"))

    with pytest.raises(RuntimeError, match="no 'result' text"):
        claude_text_result(_finished(0, json.dumps({"type": "result"})))


def test_the_call_runs_claude_with_the_prompt_on_stdin_and_the_guard_dropped(tmp_path, monkeypatch):
    """Layer 2, the edge: a real process, the stand-in `claude` this test writes, which answers
    with what it was handed. A call that dropped the options, or the environment, would not
    reach the stand-in with the prompt on stdin."""
    stand_in = tmp_path / "claude"
    stand_in.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "handed = {'stdin': sys.stdin.read(), 'argv': sys.argv[1:],\n"
        "          'guard': os.environ.get('CLAUDECODE'), 'kept': os.environ.get('KEPT')}\n"
        "print(json.dumps({'type': 'result', 'result': json.dumps(handed)}))\n"
    )
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("KEPT", "handed on")

    handed = json.loads(claude_text_call("the prompt", "some-model"))

    assert handed == {
        "stdin": "the prompt",
        "argv": ["-p", "--output-format", "json", "--model", "some-model"],
        "guard": None,
        "kept": "handed on",
    }
