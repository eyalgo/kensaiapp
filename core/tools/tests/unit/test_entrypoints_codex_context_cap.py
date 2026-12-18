"""Bounded interpreter handoff with checked collaborators and no real resources."""
from pathlib import Path
from unittest.mock import create_autospec
import json
import pytest
from kensai.entrypoints.codex_context_cap import Mode, run
from kensai.domain.codex_context_cap import pause_notice
from kensai.ports.process_runner import ProcessRunner, Completed
from telemetry_gateway import Telemetry, TelemetryUnavailable, build_telemetry

STDIN = b'{"transcript_path": "/transcript.jsonl", "tool_name": "Bash"}'
ENV = {"KENSAIAPP_CONTEXT_CAP": "1000", "OTHER": "kept"}


def inputs(mode):
    telemetry = create_autospec(
        Telemetry(backend=None, files=object(), processes=object()), spec_set=True
    )
    telemetry.codex_context.return_value = 1001
    factory = create_autospec(build_telemetry, spec_set=True)
    factory.return_value = telemetry
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run.return_value = Completed(0, "", "")
    return dict(build_telemetry=factory, runner=runner, script=Path("/tools/hook.py"),
                locked_runner=Path("/tools/locked_python.sh"),
                package_python=Path("/package/bin/python"), cwd=Path("/work"), mode=mode)


@pytest.mark.parametrize("mode", list(Mode))
@pytest.mark.parametrize("stdin,cap", [(b"{", "1000"), (STDIN, ""), (STDIN, "0"),
    (b"{}", "1000"), (b"null", "1000"), (STDIN, "٣")])
def test_invalid_request_starts_nothing_in_every_mode(mode, stdin, cap):
    args = inputs(mode)
    assert run(stdin, {**ENV, "KENSAIAPP_CONTEXT_CAP": cap}, **args) == ""
    args["build_telemetry"].assert_not_called()
    args["runner"].run.assert_not_called()


def test_bootstrap_hands_input_to_locked_reader():
    args = inputs(Mode.BOOTSTRAP)
    assert run(STDIN, ENV, **args) == ""
    args["runner"].run.assert_called_once_with(
        ["/tools/locked_python.sh", "/tools/hook.py", "--read"],
        cwd=Path("/work"), env=ENV, input=STDIN.decode(),
    )
    args["build_telemetry"].assert_not_called()


@pytest.mark.parametrize("mode", [Mode.READ, Mode.READ_PACKAGE])
@pytest.mark.parametrize("size", [1001, 1000, 999, 0, None])
def test_read_uses_codex_gateway_once(mode, size):
    args = inputs(mode)
    facade = args["build_telemetry"].return_value
    facade.codex_context.return_value = size
    assert run(STDIN, ENV, **args) == (pause_notice(size, 1000) or "")
    args["build_telemetry"].assert_called_once_with()
    facade.codex_context.assert_called_once_with(Path("/transcript.jsonl"), facade.files)
    facade.current_context.assert_not_called()
    args["runner"].run.assert_not_called()


def test_unavailable_factory_retries_package_once():
    args = inputs(Mode.READ)
    args["build_telemetry"].side_effect = TelemetryUnavailable()
    args["runner"].run.return_value = Completed(0, pause_notice(1001, 1000), "")
    assert run(STDIN, ENV, **args) == pause_notice(1001, 1000)
    args["runner"].run.assert_called_once_with(
        ["/package/bin/python", "/tools/hook.py", "--read-package"],
        cwd=Path("/work"), env=ENV, input=STDIN.decode(),
    )


@pytest.mark.parametrize("mode,package", [(Mode.READ_PACKAGE, Path("/python")), (Mode.READ, None)])
def test_read_package_never_retries(mode, package):
    args = inputs(mode)
    args["package_python"] = package
    args["build_telemetry"].side_effect = TelemetryUnavailable()
    assert run(STDIN, ENV, **args) == ""
    args["runner"].run.assert_not_called()


@pytest.mark.parametrize("failure", ["factory", "read", "start", "unavailable-read"])
def test_unrelated_failures_propagate_without_retry(failure):
    args = inputs(Mode.BOOTSTRAP if failure == "start" else Mode.READ)
    error = TelemetryUnavailable() if failure == "unavailable-read" else OSError("failed")
    if failure == "factory":
        args["build_telemetry"].side_effect = error
    elif failure == "start":
        args["runner"].run.side_effect = error
    else:
        args["build_telemetry"].return_value.codex_context.side_effect = error
    with pytest.raises(type(error)) as raised:
        run(STDIN, ENV, **args)
    assert raised.value is error
    assert args["runner"].run.call_count == (1 if failure == "start" else 0)


@pytest.mark.parametrize("child", [Completed(0, "", ""),
    Completed(1, pause_notice(1001, 1000), ""), Completed(0, pause_notice(1001, 1000), "warning"),
    Completed(0, "bad", ""), Completed(0, "{}{}", ""), Completed(0, "null", ""),
    Completed(0, json.dumps({"hookSpecificOutput": {
        "hookEventName": "Wrong", "additionalContext": "x",
    }}), ""),
    Completed(0, json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": "x",
    }}), ""),
    Completed(0, pause_notice(1001, 999), "")])
def test_child_output_is_validated_before_forwarding(child):
    args = inputs(Mode.BOOTSTRAP)
    args["runner"].run.return_value = child
    assert run(STDIN, ENV, **args) == ""
    args["runner"].run.assert_called_once()


def test_child_success_forwards_one_envelope():
    args = inputs(Mode.BOOTSTRAP)
    args["runner"].run.return_value = Completed(0, pause_notice(1001, 1000), "")
    assert run(STDIN, ENV, **args) == pause_notice(1001, 1000)


@pytest.mark.parametrize("mode", [Mode.BOOTSTRAP, Mode.READ])
@pytest.mark.parametrize("defect", ["equal", "below", "instructions", "event", "extra-field"])
def test_child_notice_requires_exact_above_cap_contract(mode, defect):
    args = inputs(mode)
    if mode is Mode.READ:
        args["build_telemetry"].side_effect = TelemetryUnavailable()
    message = (
        "Context is 1001 tokens, over the 1000-token cap this run was given. "
        "Finish the task in progress through its last commit, then make the pause commit "
        "— subject `developer: <key> — implementation paused after task <N>`, "
        "N being the last task you committed — on the instance worktree, and end the run. "
        "A fresh developer resumes from the next task."
    )
    output = {"hookEventName": "PostToolUse", "additionalContext": message}
    envelope = {"hookSpecificOutput": output}
    if defect in {"equal", "below"}:
        size = "1000" if defect == "equal" else "999"
        output["additionalContext"] = message.replace("1001 tokens", f"{size} tokens")
    elif defect == "instructions":
        output["additionalContext"] = message.replace("Finish the task", "Abandon the task")
    elif defect == "event":
        output["hookEventName"] = "PreToolUse"
    else:
        envelope["unexpected"] = True
    args["runner"].run.return_value = Completed(0, json.dumps(envelope) + "\n", "")
    assert run(STDIN, ENV, **args) == ""
    args["runner"].run.assert_called_once()


def test_invalid_private_mode_fails_open():
    args = inputs("--unknown")
    assert run(STDIN, ENV, **args) == ""
    args["runner"].run.assert_not_called()
    args["build_telemetry"].assert_not_called()
