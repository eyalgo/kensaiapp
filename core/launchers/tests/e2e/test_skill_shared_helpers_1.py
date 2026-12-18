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



_SCRIPT = (Path(__file__).resolve().parents[2] / 'skill') / "launcher.sh"
_LAUNCHERS_DIR = _SCRIPT.parent.parent
_CORE_DIR = _LAUNCHERS_DIR.parent
_REPO = _CORE_DIR.parent
_TOBIISHI_OPEN_LAUNCHER_MD = _REPO / "skills" / "pm" / ".claude" / "skills" / "tobiishi-open" / "launcher.md"
_SEED_PICK_LAUNCHER_MD = _REPO / "skills" / "pm" / ".claude" / "skills" / "seed-pick" / "launcher.md"
_STATIONS_FROM_SEED_LAUNCHER_MD = (
    _REPO / "skills" / "pm" / ".claude" / "skills" / "stations-from-seed" / "launcher.md"
)
_NEMAWASHI_UNPICK_LAUNCHER_MD = _REPO / "skills" / "pm" / ".claude" / "skills" / "nemawashi-unpick" / "launcher.md"
_SHUKUBA_RETIRE_LAUNCHER_MD = (
    _REPO / "skills" / "scrum-master" / ".claude" / "skills" / "shukuba-retire" / "launcher.md"
)
_TOBIISHI_DROP_LAUNCHER_MD = (
    _REPO / "skills" / "pm" / ".claude" / "skills" / "tobiishi-drop" / "launcher.md"
)


def _group_agent(name):
    """The agent `name` where the shipped tree holds it: its own group, `skills/<name>/`."""
    return _REPO / "skills" / name / ".claude" / "agents" / f"{name}.md"


_SCRUM_MASTER_AGENT_MD = _group_agent("scrum-master")
_PM_AGENT_MD = _group_agent("pm")
_DEVELOPMENT_IMPLEMENTATION_LAUNCHER_MD = (
    _REPO / "skills" / "developer" / ".claude" / "skills" / "development-implementation" / "launcher.md"
)

# A provider stub writes its argv beside the record and renames it on, as WATCHER_STUB does: the run
# is detached, the poll reads the record the moment it holds text, and a long argv written straight
# into it can be read half-written under a loaded suite (2026-12-02: a model with no effort).
CLAUDE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG.partial" && mv -f "$CLAUDE_ARGV_LOG.partial" "$CLAUDE_ARGV_LOG"
printf '%s\\n' '{"type":"result","subtype":"success","is_error":false,"result":"ok"}'
"""

GEMINI_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$GEMINI_ARGV_LOG.partial" && mv -f "$GEMINI_ARGV_LOG.partial" "$GEMINI_ARGV_LOG"
printf '%s\\n' '{"type":"result","subtype":"success","is_error":false,"result":"ok"}'
"""

WATCHER_STUB = """import sys
if "--list-ids" in sys.argv:
    print("pre1,pre2")
else:
    # Written beside the record and renamed onto it, so the record exists only once it is whole:
    # a reader that saw it the moment `open` made it read an empty file under a loaded run.
    record = __import__("os").environ["WATCHER_ARGV_LOG"]
    with open(record + ".partial", "w") as fh:
        fh.write("\\n".join(sys.argv[1:]))
    __import__("os").replace(record + ".partial", record)
    # Held only for a case that asserts keep-awake PRESENCE. The watcher's exit is what releases
    # caffeinate, so a watcher that exits before the caffeinate stub has recorded makes that record
    # depend on a race. The hold ends on the record or at the case's teardown, never on a clock.
    import os, time
    hold_until = os.environ.get("WATCHER_STUB_HOLD_UNTIL")
    release = os.environ.get("WATCHER_STUB_RELEASE")
    while hold_until and not os.path.exists(release):
        if os.path.exists(hold_until) and open(hold_until).read().strip():
            break
        time.sleep(0.05)
"""

NOTIFIER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$NOTIFIER_ARGV_LOG"
"""

# The keep-awake bind is detached, so its caffeinate lands after the launcher returns. A presence
# check waits for the record with no deadline of this file's own — the suite's per-test timeout
# (`core/pytest.ini`) bounds it — because under a loaded parallel run the stub's first exec can queue
# for longer than any fixed budget. An absence check passes `wait=2.5`, a short settle.

CAFFEINATE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$CAFFEINATE_ARGV_LOG"
"""


def _md(
    *,
    agent="pm",
    model=None,
    effort=None,
    arguments="<project>",
    prompt="invoke the demo skill for the {project} project.",
    reporter=None,
    reads=None,
    requires=None,
    settings=None,
):
    """A launcher.md with prose around its field lines — the prose mentions a label mid-line, which
    the launcher must never read as a field."""
    lines = [
        "# demo — unattended launch",
        "",
        "Prose for a reader. A **Prompt:** written mid-line like this one is never a field.",
        "",
    ]
    if agent is not None:
        lines.append(f"**Agent:** {agent}")
    if model is not None:
        lines.append(f"**Model:** {model}")
    if effort is not None:
        lines.append(f"**Effort:** {effort}")
    if arguments is not None:
        lines.append(f"**Arguments:** {arguments}")
    if prompt is not None:
        lines.append(f"**Prompt:** {prompt}")
    if reporter is not None:
        lines.append(f"**Reporter:** {reporter}")
    if reads is not None:
        lines.append(f"**Reads:** {reads}")
    if requires is not None:
        lines.append(f"**Requires:** {requires}")
    if settings is not None:
        lines.append(f"**Settings:** {settings}")
    lines += ["", "More prose after the fields."]
    return "\n".join(lines) + "\n"


# The run is a detached process: its stub records after the launcher returns, and under the
# suite's parallel load its first exec can queue behind other workers for longer than any fixed
# budget. So a presence check waits with no deadline of this file's own, and the suite's per-test
# timeout bounds it. A launch that was refused, or only dry-run, spawned nothing and never will, so
# its absence is read after `_ABSENT_WAIT`, a short settle.
_ABSENT_WAIT = 0.5


@pytest.fixture
def run(tmp_path, warm_executables, _session_pin):
    """`run(*cli_args) -> CompletedProcess`, invoking the real launcher with `tmp_path` as its cwd —
    how the launcher resolves its instance root. `run.skill(name, md, group=None)` writes a skill
    directory, flat or under `skills/<group>/` (with a launcher.md unless `md` is None); `run.project(name, …)` writes a project; the
    `*_argv()` helpers read back what the stubs recorded. `run.core_dir` is the session pin's own
    `core/` — every `<CORE>`-derived path in a real (non-isolated) launch resolves there, since
    the launcher enters that pin before anything else reads `CORE_DIR` (Task 12). `run.pin_root`
    is that pin's own top directory — a Claude launch's own trailing `--add-dir <pin root>`
    (Task 13)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, content in (
        ("claude", CLAUDE_STUB),
        ("caffeinate", CAFFEINATE_STUB),
    ):
        warm_executables.link(bin_dir / name, content)
    codex_stub = bin_dir / "codex"
    codex_stub.write_text(CODEX_STUB)
    codex_stub.chmod(0o755)
    gemini_stub = bin_dir / "agy"
    gemini_stub.write_text(GEMINI_STUB)
    gemini_stub.chmod(0o755)

    watcher_stub = tmp_path / "watch_agent_stub.py"
    watcher_stub.write_text(WATCHER_STUB)
    notifier_stub = warm_executables.link(tmp_path / "notify_stub.sh", NOTIFIER_STUB)

    argv_log = tmp_path / "claude_argv.log"
    codex_argv_log = tmp_path / "codex_argv.log"
    gemini_argv_log = tmp_path / "gemini_argv.log"
    watcher_log = tmp_path / "watcher_argv.log"
    caffeinate_log = tmp_path / "caffeinate_argv.log"
    watcher_release = tmp_path / "watcher_release"

    home = tmp_path / "home"
    home.mkdir()
    # The instance's own provider file: an unforced launch reads it at the instance root.
    (tmp_path / ".providers.toml").write_text(_DELIVERED_PROVIDERS)
    agents = tmp_path / ".claude" / "agents"
    agents.mkdir(parents=True)
    # No `model:` — an agent file carries none (CP-180), and a run's intelligence is its skill's.
    (agents / "pm.md").write_text("---\nname: pm\n---\n")

    env = dict(os.environ)
    # The no-flag cases assert the `launchers.skill` entry's provider (`claude` as delivered). A
    # session that exports KENSAIAPP_AGENT_PROVIDER would otherwise rewrite every one of them.
    env.pop("KENSAIAPP_AGENT_PROVIDER", None)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # A path nothing occupies, so the suite never reads this machine's real telemetry endpoint.
    env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(tmp_path / "no-instrument-endpoint")
    env["CLAUDE_ARGV_LOG"] = str(argv_log)
    env["CODEX_ARGV_LOG"] = str(codex_argv_log)
    env["GEMINI_ARGV_LOG"] = str(gemini_argv_log)
    env["WATCHER_ARGV_LOG"] = str(watcher_log)
    env["NOTIFIER_ARGV_LOG"] = str(tmp_path / "notifier_argv.log")
    env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)
    env["WATCHER_STUB_RELEASE"] = str(watcher_release)
    env["LAUNCH_SKILL_WATCHER"] = str(watcher_stub)
    env["LAUNCH_SKILL_NOTIFIER"] = str(notifier_stub)
    # The skills are looked up under the host root; here the host and the instance are one tree.
    env["LAUNCH_SKILL_SKILLS_ROOT"] = str(tmp_path)
    env["HOME"] = str(home)
    env.pop("KENSAIAPP_NOTIFIER", None)
    # The telemetry helper reaches the package command only through the case's own HOME, and the
    # settings and cap it reads come from the case, never from the session that runs the suite.
    for name in ("INSTRUMENT_RUN_SETTINGS", "KENSAIAPP_CONTEXT_CAP", "KENSAIAPP_SERVED_SKILLS",
                 FIXTURE_MODE_VARIABLE):
        env.pop(name, None)
    install_telemetry_command(home, env)

    def _run(*cli_args, script=_SCRIPT, cwd=None):
        return subprocess.run(
            [str(script), *cli_args],
            cwd=cwd or str(tmp_path),
            capture_output=True,
            text=True,
            env=env,
        )

    def _skill(name, md, group=None):
        base = tmp_path / "skills" / group if group else tmp_path
        skill_dir = base / ".claude" / "skills" / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        if md is not None:
            (skill_dir / "launcher.md").write_text(md)
        return skill_dir

    def _project(name, product_path=None, card=True):
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True)
        if card:
            text = f"# {name}\n"
            if product_path is not None:
                text += f"\n**Product path:** {product_path}   <!-- where the product lives -->\n**Behave:** none — a test card\n"
            (project_dir / "project.md").write_text(text)
        return project_dir

    def _hold_watcher_until_kept_awake():
        env["WATCHER_STUB_HOLD_UNTIL"] = str(caffeinate_log)

    def _launched_argv(wait=None):
        # The run is a detached process, so what its stub recorded lands after the launcher returns.
        return _poll(argv_log, wait)

    def _codex_argv(wait=None):
        return _poll(codex_argv_log, wait)

    def _gemini_argv(wait=None):
        return _poll(gemini_argv_log, wait)

    def _watcher_argv(wait=None):
        # A watcher that was started records once it runs, so its record is waited for with no
        # deadline of this file's own — the suite's per-test timeout bounds it. A launch that
        # started no watcher never will, so its absence is read after `wait`, a short settle.
        while wait is None or wait > 0:
            if watcher_log.exists():
                return watcher_log.read_text().splitlines()
            time.sleep(0.05)
            wait = None if wait is None else wait - 0.05
        return []

    def _poll(log, wait=None):
        # `wait=None` waits until the record exists; a number is an absence check's settle.
        while wait is None or wait > 0:
            if log.exists() and log.read_text():
                return log.read_text().splitlines()
            time.sleep(0.05)
            wait = None if wait is None else wait - 0.05
        return []

    _run.root = tmp_path
    _run.home = home
    _run.env = env
    _run.core_dir = _session_pin.core
    _run.pin_root = _session_pin.root
    _run.hold_watcher_until_kept_awake = _hold_watcher_until_kept_awake
    _run.skill = _skill
    _run.project = _project
    _run.launched_argv = _launched_argv
    _run.launched_prompt = lambda: _prompt_of(_launched_argv())
    _run.codex_argv = _codex_argv
    _run.gemini_argv = _gemini_argv
    _run.watcher_argv = _watcher_argv
    _run.caffeinate_argv = lambda wait=None: _poll(caffeinate_log, wait)
    yield _run
    watcher_release.touch()


@pytest.fixture
def demo(run):
    """The common case: a `demo` skill taking `<project>`, and a project `some-project` to take."""
    run.skill("demo", _md())
    run.project("some-project")
    return run


def _dry_run_argv(stdout):
    """The provider argv a dry run printed, from the provider's own name on."""
    for line in stdout.splitlines():
        tokens = _provider_argv(shlex.split(line.strip())) if line.strip() else []
        if tokens[:1] in (["claude"], ["codex"], ["codex-skill"], ["agy"]):
            return tokens
    raise AssertionError(f"no provider command in:\n{stdout}")


def _registered_reporter_names():
    registry = _CORE_DIR / "tools" / "reporters.py"
    tree = ast.parse(registry.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "REGISTRY" for t in node.targets
        ):
            return {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    raise AssertionError(f"no REGISTRY mapping found in {registry}")


def _isolated_core(tmp_path_factory, *tools):
    """A copy of the launcher at `<tmp>/core/launchers/skill/`, beside a `<tmp>/core/tools/` holding
    only the named real tools plus the machinery every launcher and every Claude launch now
    unconditionally reaches: the pin (`pin_enter` sources `pin_run.sh`, which shells out to
    `pin.py`) and the one Claude builder (`agent_run.py`, and its own three module imports
    `model_assignment.py`, `task_context.py` and `env_file.py`) and the provider reader — how an
    absent shared home is simulated without editing the launcher. `<tmp>` itself carries a
    `pin.json`, so `pin_enter` finds this tree already
    its own pin and neither re-execs nor copies anything: what the test built is exactly what runs."""
    isolated = tmp_path_factory.mktemp("isolated_core")
    test_support_instance_root.give_python(isolated)
    core_root = isolated / "core"
    launcher_dir = core_root / "launchers" / "skill"
    launcher_dir.mkdir(parents=True)
    copied = launcher_dir / "launcher.sh"
    copied.write_text(_SCRIPT.read_text())
    copied.chmod(0o755)
    tools_dir = core_root / "tools"
    tools_dir.mkdir()
    always = ("pin.py", "pin_run.sh", "kensai/domain/pin_arguments.sh", "locked_python.sh", "agent_run.py", "codex_skill_run.py", "model_assignment.py", "task_context.py", "seat.py",
              "hook_wiring.py",
              "env_file.py", "detached_run.sh", "intelligence.py", "run_intelligence.py",
              "providers.py")
    for tool in dict.fromkeys((*always, *tools)):
        (tools_dir / tool).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_CORE_DIR / "tools" / tool, tools_dir / tool)
    # The two libraries the launcher sources, and the command it adds the run's ledger with, sit where
    # it looks for them, beside the tools.
    skill_launch = Path("kensai") / "entrypoints" / "skill_launch"
    shutil.copytree(_CORE_DIR / "tools" / skill_launch, tools_dir / skill_launch)
    run_settings = Path("kensai") / "entrypoints" / "run_settings.py"
    shutil.copy(_CORE_DIR / "tools" / run_settings, tools_dir / run_settings)
    (isolated / "pin.json").write_text(
        json.dumps({"id": "isolated", "source_host_root": str(isolated), "created": "1970-01-01T00:00:00+00:00"})
        + "\n"
    )
    return copied


# --- the provider: the flag, else the variable, else the launcher's entry in .providers.toml -----

# The delivered text is the tracked template at the instance root, which no suite leans a live
# `.providers.toml` for: that file is untracked and absent from a fresh checkout.
_DELIVERED_PROVIDERS = (_CORE_DIR.parent / ".providers.toml.example").read_text()


def _instance_provider_file(run, text):
    """The instance's own `.providers.toml` — the launcher's cwd is the instance — holding
    `text` (removed when `None`). The launcher is the real one, so the file the reader reads is
    the instance's and nothing in a core copy."""
    file = run.root / ".providers.toml"
    if text is None:
        file.unlink(missing_ok=True)
    else:
        file.write_text(text)
    return _SCRIPT


def _skill_entry(value):
    """The delivered file with only `launchers.skill` changed to `value`."""
    assert '\nskill = "claude"\n' in _DELIVERED_PROVIDERS
    return _DELIVERED_PROVIDERS.replace('\nskill = "claude"\n', f'\nskill = "{value}"\n', 1)


def _publish_endpoint(run):
    """A published telemetry endpoint, so a dry run prints its `Telemetry:` line."""
    endpoint = run.root / "published-endpoint"
    endpoint.write_text("http://127.0.0.1:4318\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint)
