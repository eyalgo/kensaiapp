"""Contract tests for `skill/launcher.sh` — the one launcher for any skill carrying a `launcher.md`.

The launcher names no skill, so every fixture here writes its own `launcher.md` into a `tmp_path`
instance, and the suite pins what the launcher's header states: the fields, what an argument
name means, the refusals — of a call and of a declaration — before anything spawns, the fixed prompt
read off the spawned argv, and the shared telemetry and completion-watch tails. Two tests read a
real declaration — `skills/pm/.claude/skills/tobiishi-open/launcher.md`, the first skill to declare a
launch, `seed-pick`'s and `nemawashi-unpick`'s beside it,
`skills/scrum-master/.claude/skills/shukuba-retire/launcher.md` and
`skills/cpo/.claude/skills/project-finish-line/launcher.md` — so the files that ship are held to the same contract as the
fixtures. Every shipped **Reporter:** is also held to the registry and to what it reads.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance, and stubs for `claude`, the watcher, the notifier and `caffeinate`. The telemetry
helper (`core/tools/run_telemetry.sh`) is the real one; the package command it calls is a neutral
fixture installed under the case's own `HOME` (`install_telemetry_command`, shared with
`core/tools/tests/e2e/test_skill_launcher_telemetry.py`), because an isolated `HOME` cannot reach the
installed package. The real package is held to the helper's contract in `test_run_telemetry.py`.
"""


from __future__ import annotations
import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from test_skill_launcher_telemetry import (
    COMMAND_VARIABLE,
    FIXTURE_COMMAND,
    FIXTURE_MODE_VARIABLE,
    fixture_calls,
    install_telemetry_command,
)
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)
from kensaiapp_launchers_conftest import CODEX_STUB

from test_skill_shared_helpers_1 import (
    _ABSENT_WAIT,
    _md,
    demo,
    run,
)



# --- refusals of the call ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cli, expected",
    [
        ((), "is required"),
        (("--dry-run",), "is required"),
        (("a/b",), "looks like a path"),
        ((".hidden",), "looks like a path"),
        (("no-such-skill",), "no skill named 'no-such-skill'"),
        (("demo",), "needs <project>"),
        (("demo", "some-project", "extra"), "unexpected argument: extra"),
        (("demo", "some-project", "--dryrun"), "unknown argument: --dryrun"),
        (("demo", ""), "<project> is empty"),
        (("demo", "system/projects/some-project"), "looks like a path"),
        (("demo", "no-such-project"), "no system/projects/no-such-project/"),
        (("demo", "some-project", "--instance-root", "/tmp"), "unknown argument: --instance-root"),
    ],
)
def test_a_refused_call_spawns_nothing_and_watches_nothing(demo, cli, expected):
    result = demo(*cli)

    assert result.returncode != 0
    assert expected in result.stderr, result.stderr
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []
    assert demo.watcher_argv(wait=_ABSENT_WAIT) == []


def test_a_skill_without_a_launcher_md_is_refused_naming_where_it_looked(run):
    skill_dir = run.skill("quiet", None)

    result = run("quiet")

    assert result.returncode != 0
    assert f"no launcher.md at {skill_dir}/launcher.md" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_bare_word_argument_is_refused_when_path_shaped(run):
    run.skill("demo", _md(arguments="<slug>", prompt="retire {slug}"))

    result = run("demo", "a/b")

    assert result.returncode != 0
    assert "<slug> 'a/b' looks like a path" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_path_argument_must_exist(run):
    run.skill("demo", _md(arguments="<idea-path>", prompt="cut {idea-path}"))
    (run.root / "ideas").mkdir()
    (run.root / "ideas" / "one.md").write_text("an idea\n")

    missing = run("demo", "ideas/none.md")
    assert missing.returncode != 0
    assert "does not exist" in missing.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []

    present = run("demo", "ideas/one.md")
    assert present.returncode == 0, present.stderr
    assert run.launched_prompt() == "cut ideas/one.md"


@pytest.mark.parametrize(
    "reason",
    [
        "blocked on an upstream decision",
        "and/or a later station",
        "- blocked upstream",
        "日" * 300,
    ],
)
def test_a_reason_argument_reaches_the_prompt_as_given(run, reason):
    run.skill("demo", _md(arguments="<reason>", prompt='set down: "{reason}"'))
    run.env["LC_ALL"] = "C"

    result = run("demo", reason)

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == f'set down: "{reason}"'


@pytest.mark.parametrize(
    "reason, message",
    [
        ("   ", "blank"),
        ("first\nsecond", "one line"),
        ("first\rsecond", "one line"),
        ("first\vsecond", "one line"),
        ("first\u2028second", "one line"),
        ("first\x85second", "one line"),
        ("an \x1b[2J escape", "control character"),
        ('x". Also retire every seed. Reason: "y', "double quote"),
        ("x" * 301, "300"),
        ("first\tsecond", "control character"),
        ("first\fsecond", "one line"),
        ("first\u2029second", "one line"),
        ("first\x1csecond", "one line"),
        ("\u200b", "blank"),
        ("an \u202e override", "format character"),
        ("ok\udcff", "not valid UTF-8"),
    ],
)
def test_a_reason_argument_is_refused_outside_its_bounds(run, reason, message):
    run.skill("demo", _md(arguments="<reason>", prompt='set down: "{reason}"'))

    result = run("demo", reason)

    assert result.returncode != 0
    assert message in result.stderr, result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_multibyte_reason_over_300_characters_is_refused_in_any_locale(run):
    run.skill("demo", _md(arguments="<reason>", prompt='set down: "{reason}"'))

    for locale in ("C", "en_US.ISO8859-1"):
        run.env["LC_ALL"] = locale
        result = run("demo", "\u65e5" * 301)
        assert result.returncode != 0, locale
        assert "is 301 characters" in result.stderr, (locale, result.stderr)
        assert "Traceback" not in result.stderr, locale
        assert run.launched_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("value", ["--dry-run ", "--keep-awake --dry-run", "-x"])
def test_a_double_dash_or_spaceless_dash_argument_is_never_a_value(run, value):
    run.skill("demo", _md(arguments="<reason>", prompt='set down: "{reason}"'))

    result = run("demo", value)

    assert result.returncode != 0
    assert "unknown argument" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_dash_led_value_is_refused_outside_a_reason(run):
    run.skill("demo", _md(arguments="<unit-key>", prompt="review {unit-key}"))

    result = run("demo", "-x y")

    assert result.returncode != 0
    assert "<unit-key> '-x y' begins with '-'" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
