"""The skill launcher preserves the telemetry package contract."""

import json
import os
import re
from pathlib import Path

import pytest

from test_skill_launcher_telemetry import (
    COMMAND_VARIABLE,
    FIXTURE_COMMAND,
    FIXTURE_MODE_VARIABLE,
    _DRY_RUN_HEADING,
    _ENDPOINT,
    _PROJECT,
    _SKILL,
    _TELEMETRY_KEYS,
    _command_resource_attributes,
    _dry_run,
    _flag_value,
    _intelligence_of,
    _launch_dry,
    _printed_command,
    _printed_run_id,
    _provenance,
    _published_endpoint,
    _scratch_instance,
    _telemetry_pairs,
    fixture_calls,
)


_PROVIDERS = ("claude", "codex", "gemini")
_FIXED_REFUSED_MODEL = (
    "          (kensai.model 'a,b' contains a character OTEL_RESOURCE_ATTRIBUTES cannot carry"
    " — not attached)"
)
_UNINSTRUMENTED = " — run uninstrumented)"


def _claude_settings(result):
    """The `env` of the merged settings document the dry-run Claude command names."""
    command = _printed_command(result.stdout)
    assert command.count("--settings") == 1, command
    return json.loads(Path(_flag_value(command, "--settings")).read_text()).get("env", {})


def _uninstrumented_lines(stdout):
    return [line for line in stdout.splitlines() if line.endswith(_UNINSTRUMENTED)]


def _carried_attributes(result, provider):
    """The attribute pairs the provider's printed command carries: the settings document for
    Claude, the `OTEL_RESOURCE_ATTRIBUTES` assignment for the two that take an `env` prefix."""
    if provider == "claude":
        return _claude_settings(result)["OTEL_RESOURCE_ATTRIBUTES"].split(",")
    return _command_resource_attributes(_printed_command(result.stdout))


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_the_helper_runs_the_package_command_once_before_the_dry_run_split(tmp_path, provider):
    result = _dry_run(tmp_path, provider, _published_endpoint(tmp_path))

    assert result.returncode == 0, result.stderr
    calls = fixture_calls(tmp_path)
    assert len(calls) == 1, calls
    argv = calls[0]["argv"]
    assert argv[:2] == ["turn-on", "--print"], argv
    assert argv[argv.index("--prefix") + 1] == "kensai"
    assert argv[argv.index("--endpoint-file") + 1] == str(tmp_path / "endpoint")
    labels = dict(argv[i + 1].split("=", 1) for i, word in enumerate(argv) if word == "--label")
    assert labels["skill"] == _SKILL and labels["project"] == _PROJECT
    assert labels["provider"] == provider and labels["source"] == "intelligence"
    assert labels["model"] == _intelligence_of(provider, "Model")
    assert labels["effort"] == _intelligence_of(provider, "Effort")
    assert os.path.realpath(calls[0]["cwd"]) == os.path.realpath(_scratch_instance(tmp_path))


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_each_provider_hands_over_one_normalized_settings_document(tmp_path, provider):
    result = _dry_run(tmp_path, provider, _published_endpoint(tmp_path))

    assert result.returncode == 0, result.stderr
    run_id = _printed_run_id(result.stdout)
    attributes = _carried_attributes(result, provider)
    assert attributes == _telemetry_pairs(result.stdout)
    assert attributes.count(f"kensai.run_id={run_id}") == 1
    assert [pair.partition("=")[0] for pair in attributes[:3]] == [
        "kensai.arm",
        "kensai.run_id",
        "kensai.instance",
    ]
    if provider == "claude":
        env = _claude_settings(result)
        assert set(_TELEMETRY_KEYS) <= env.keys(), env
        assert env["OTEL_EXPORTER_OTLP_ENDPOINT"] == _ENDPOINT
    else:
        assert "--settings" not in _printed_command(result.stdout)


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_instrumented_launch_prints_one_stdout_telemetry_line(tmp_path, provider):
    result = _dry_run(tmp_path, provider, _published_endpoint(tmp_path))

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    printed = [line for line in lines if "Telemetry:" in line]
    assert len(printed) == 1, result.stdout
    match = re.fullmatch(r" {10}Telemetry: {4}(\S+) → (\S+)", printed[0])
    assert match, repr(printed[0])
    assert match.group(1).split(",") == _carried_attributes(result, provider)
    assert match.group(2) == _ENDPOINT
    assert lines.index(printed[0]) < lines.index(_DRY_RUN_HEADING)
    assert "Telemetry:" not in result.stderr
    assert "uninstrumented" not in result.stdout


def test_refused_model_keeps_the_fixed_notice_and_other_tags(tmp_path):
    skill_dir = tmp_path / "host" / ".claude" / "skills" / "comma-model-demo"
    (skill_dir / "intelligence").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: comma-model-demo\n---\n")
    (skill_dir / "launcher.md").write_text(
        "**Agent:** pm\n**Arguments:** <project>\n**Prompt:** demo for {project}.\n"
    )
    (skill_dir / "intelligence" / "codex.md").write_text("**Model:** a,b\n**Effort:** high\n")

    result = _launch_dry(
        tmp_path, "comma-model-demo", _PROJECT, "--provider", "codex",
        skills_root=tmp_path / "host",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines().count(_FIXED_REFUSED_MODEL) == 1, result.stdout
    assert "kensai.model" not in result.stderr
    pairs = _telemetry_pairs(result.stdout)
    assert not any(pair.startswith("kensai.model=") for pair in pairs), pairs
    assert _provenance(pairs) == {
        "kensai.provider": "codex",
        "kensai.effort": "high",
        "kensai.source": "intelligence",
    }
    labels = [word for call in fixture_calls(tmp_path) for word in call["argv"]]
    assert not any(word.startswith("model=") for word in labels), labels


_ENDPOINT_FAILURES = (
    ("absent", None, "no published telemetry endpoint at {file}"),
    ("malformed", "not-a-url\n", "telemetry endpoint at {file} is unreadable or malformed"),
    (
        "remote",
        "http://example.com:4318\n",
        "telemetry endpoint at {file} is not on this machine (loopback only)",
    ),
)


@pytest.mark.parametrize(("kind", "content", "cause"), _ENDPOINT_FAILURES)
@pytest.mark.parametrize("cap", [None, "250000"])
def test_endpoint_failures_keep_the_launch_successful(tmp_path, kind, content, cause, cap):
    endpoint_file = tmp_path / "endpoint"
    if content is not None:
        endpoint_file.write_text(content)

    result = _dry_run(tmp_path, "claude", endpoint_file, KENSAIAPP_CONTEXT_CAP=cap)

    assert result.returncode == 0, result.stderr
    expected = f"          ({cause.format(file=endpoint_file)}{_UNINSTRUMENTED}"
    assert _uninstrumented_lines(result.stdout) == [expected], result.stdout
    assert "Telemetry:" not in result.stdout
    env = _claude_settings(result)
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in env and "OTEL_RESOURCE_ATTRIBUTES" not in env
    assert env.get("KENSAIAPP_CONTEXT_CAP") == cap


def _package_failure(tmp_path, kind):
    """The environment changes that make the package command fail one way, and the cause line the
    launcher prints for it."""
    command = tmp_path / ".kensaiapp" / "venv" / "bin" / "absent-command"
    present = tmp_path / ".kensaiapp" / "venv" / "bin" / FIXTURE_COMMAND
    return {
        "unconfigured": (
            {COMMAND_VARIABLE: ""},
            f"no telemetry command configured in {COMMAND_VARIABLE}",
        ),
        "unavailable": (
            {COMMAND_VARIABLE: "absent-command"},
            f"no runnable telemetry command at {command}",
        ),
        "nonzero": (
            {FIXTURE_MODE_VARIABLE: "exit-3"},
            f"telemetry command at {present} exited with status 3",
        ),
        "invalid-document": (
            {FIXTURE_MODE_VARIABLE: "garbage"},
            f"telemetry command at {present} did not print a usable settings document",
        ),
        "incomplete-document": (
            {FIXTURE_MODE_VARIABLE: "incomplete"},
            f"telemetry command at {present} did not print a usable settings document",
        ),
    }[kind]


_SENTINEL = json.dumps({"env": {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://sentinel.invalid/v1"}})


@pytest.mark.parametrize(
    "kind", ["unconfigured", "unavailable", "nonzero", "invalid-document", "incomplete-document"]
)
def test_package_failures_keep_the_launch_successful(tmp_path, kind):
    changes, cause = _package_failure(tmp_path, kind)

    result = _dry_run(
        tmp_path, "claude", _published_endpoint(tmp_path), INSTRUMENT_RUN_SETTINGS=_SENTINEL,
        **changes,
    )

    assert result.returncode == 0, result.stderr
    assert _uninstrumented_lines(result.stdout) == [f"          ({cause}{_UNINSTRUMENTED}"]
    assert "Telemetry:" not in result.stdout
    env = _claude_settings(result)
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in env and "OTEL_RESOURCE_ATTRIBUTES" not in env
    command = _printed_command(result.stdout)
    assert "sentinel" not in Path(_flag_value(command, "--settings")).read_text()
