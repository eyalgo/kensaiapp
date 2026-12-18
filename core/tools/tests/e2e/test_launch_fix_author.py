"""Contract tests for `launch-fix-author.sh`.

Deliberately small — the guards, the fixed-prompt guarantee, and the one piece of
real logic (picking the newest version). Everything else the launcher does is
covered by its siblings' suites.

Isolation, as in `test_launch_product_prd.py`: the core-resident launcher resolves its
instance root from its cwd (`$PWD`), so the fixture runs it with `<tmp>/example-satellite/`
as cwd — making that the instance root, with `<tmp>/example-host/` — the host its `.env` binds — for its
`--add-dir` to resolve to. (The fixture runs a copy under that tree; the copy's location
is incidental — cwd is what selects the instance.) A fake `claude` on PATH records the
argv it was handed, the assertion surface for the fixed-prompt guarantee: a dry run proves
what the script *would* print, the stub proves what it *does* pass.

Fixture is local — product-prd's own `run` fixture lives in its test file (env var names
specific to it), so this suite keeps its own.

Isolation, extended for Task 18: the launcher's own core is `SCRIPT_DIR/..`, and the pin
machinery it now unconditionally reaches (`pin_enter`, `pin.py`, `agent_run.py`, and the one
Claude builder's own two module imports) lives in a THIRD tree, `<tmp>/pin/`, kept apart from
`<tmp>/example-satellite/` — the shape a real pin always has — so the adapter's own trailing
`--add-dir <pin root>` (Task 7) can never coincide with an instance path a test asserts about.
`<tmp>/pin/` carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s
`_isolated_core` uses, so `pin_enter` finds it already its own pin and neither re-execs nor
copies a host.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails



_SCRIPT = Path(__file__).resolve().parents[2] / "launch-fix-author.sh"
_SKILL_PATH_PY = Path(__file__).resolve().parents[2] / "skill_path.py"
_TOOLS_DIR = Path(__file__).resolve().parents[2]
_PIN_TOOLS = ("pin.py", "pin_run.sh", "kensai/domain/pin_arguments.sh", "locked_python.sh", "agent_run.py", "model_assignment.py", "task_context.py", "seat.py",
               "env_file.py", "hook_wiring.py")
# The provider reader, the one file it reads, and the two modules the reader imports: the launcher
# asks the reader for its `launch-fix-author` entry before it resolves the skill.
_PROVIDER_TOOLS = ("providers.py", "run_intelligence.py", "intelligence.py")
_ENTRY = "launch-fix-author"
# The delivered text is the tracked template at the instance root, which no suite leans a live
# `.providers.toml` for: that file is untracked and absent from a fresh checkout.
_DELIVERED_PROVIDERS = (_TOOLS_DIR.parents[1] / ".providers.toml.example").read_text()

# A watcher stub written to a launcher's OWN default path, for the tests that prove the walk.
# It exits immediately on every call, so a test can prove the path resolved without waiting on a
# real watcher's appear window.
DEFAULT_PATH_WATCHER_STUB = """import os, sys
if "--list-ids" in sys.argv:
    sys.exit(0)
print("watcher-at-default-path: reached", file=sys.stderr, flush=True)
sys.exit(0)
"""


CLAUDE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG"
"""

# A recording stand-in for `agent_run.py`: it logs the argv it was called with, one JSON list per
# call, and hands off to the real adapter kept beside it as `agent_run_real.py`, so a dry run still
# prints the real command. The `claude --bg` argv the adapter builds carries no provider token, so
# the adapter call is the only place `--provider` can be seen; an empty log is how a test shows the
# launcher never reached the adapter.
ADAPTER_RECORDER = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
with open(os.environ["ADAPTER_ARGV_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
real = Path(__file__).with_name("agent_run_real.py")
os.execv(sys.executable, [sys.executable, str(real), *sys.argv[1:]])
"""


def _toml_without(key):
    """The delivered file with only `launchers.<key>` removed, in the way
    `core/launchers/test_launcher_providers.py` `toml_without` does it."""
    lines = _DELIVERED_PROVIDERS.splitlines(keepends=True)
    kept = [ln for ln in lines if not re.fullmatch(rf"{re.escape(key)} = \"[a-z]+\"\n", ln)]
    assert len(kept) == len(lines) - 1, f"launchers.{key} is not one line of the delivered file"
    return "".join(kept)


def _toml_with(key, value):
    """The delivered file with `launchers.<key>` naming `value`."""
    return re.sub(rf"^{re.escape(key)} = \"[a-z]+\"$", f'{key} = "{value}"',
                  _DELIVERED_PROVIDERS, flags=re.MULTILINE)

AWAITING = "# Fix packet\n\n**State:** awaiting-owner\n\n### E1 — a thing\n### E2 — another\n"
APPROVED = "# Fix packet\n\n**State:** approved\n\n### E1 — a thing\n"
ANSWERS = "# Owner answers\n\n### A1 — the call\n- **Call:** option (a)\n"

AUDIT_BODY = """# Audit — thing v{ver}

## Skill-general findings

- **SG-A · [non-blocking · skill-general · altitude]** something. Direction: fix it.
- **SG-B · [non-blocking · skill-general · coverage]** something else. Direction: fix it.

## Change-local findings

- **CL-1 · [non-blocking · change-local · coverage]** a third. Direction: note it.
"""


@pytest.fixture
def run(tmp_path):
    """`run(*args) -> CompletedProcess`, with helpers hanging off the callable.

    - `run.round(version, audit=True, packet=None)` creates an evidence folder
    - `run.launched_argv()` is the argv the stub `claude` received (empty under --dry-run)
    """
    audit_root = tmp_path / "example-satellite"
    audit_root.mkdir()
    # The host whose core the satellite binds — named by the satellite's own `.env`, the way a
    # real satellite names it, so the --add-dir resolves to it wherever it sits.
    host_root = tmp_path / "example-host"
    (host_root / "core").mkdir(parents=True)
    (audit_root / ".env").write_text(f"CORE={host_root / 'core'}\n")

    # The pin root is its OWN tree, distinct from `audit_root` (the instance root this launcher's
    # cwd resolves to) — the shape a real pin always has, so the adapter's own trailing
    # `--add-dir <pin root>` (Task 7) can never coincide with a repo path a test asserts about.
    pin_root_dir = tmp_path / "pin"
    test_support_instance_root.give_python(pin_root_dir)
    tools_dir = pin_root_dir / "core" / "tools"   # this script lives in <CORE>/tools (Task 18)
    tools_dir.mkdir(parents=True)

    script_dst = tools_dir / "launch-fix-author.sh"
    shutil.copy2(_SCRIPT, script_dst)
    script_dst.chmod(0o755)
    resolver_dst = tools_dir / "skill_path.py"
    shutil.copy2(_SKILL_PATH_PY, resolver_dst)
    # The launcher `source`s its detach-and-return tail from `detach_watcher.sh` beside it
    # ($SCRIPT_DIR/, the flat shape). This copy of the tree is where the launcher actually
    # runs from, so the library has to be here too — a fixture that omits it is testing a
    # launcher that cannot reach its own machinery, and every keep-awake assertion below
    # would pass or fail on the wrong branch.
    shutil.copy2(_SCRIPT.parent / "detach_watcher.sh", tools_dir / "detach_watcher.sh")

    # The pin machinery every launcher and every Claude launch now unconditionally reaches
    # (`pin_enter` sources `pin_run.sh`, which shells out to `pin.py`; the Claude argv comes from
    # `agent_run.py`, and its own three module imports). `pin_root_dir` carries a `pin.json` below,
    # so `pin_enter` finds this tree already its own pin — the same trick `test_skill.py`'s
    # `_isolated_core` uses — and neither re-execs nor copies a host.
    for tool in _PIN_TOOLS + _PROVIDER_TOOLS:
        (tools_dir / tool).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_TOOLS_DIR / tool, tools_dir / tool)
    # The real adapter moves aside and the recorder takes its name (see ADAPTER_RECORDER).
    shutil.copy2(_TOOLS_DIR / "agent_run.py", tools_dir / "agent_run_real.py")
    (tools_dir / "agent_run.py").write_text(ADAPTER_RECORDER)
    (pin_root_dir / "pin.json").write_text(
        json.dumps({"id": "isolated-author", "source_host_root": str(pin_root_dir),
                    "created": "1970-01-01T00:00:00+00:00"})
        + "\n"
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_stub = bin_dir / "claude"
    claude_stub.write_text(CLAUDE_STUB)
    claude_stub.chmod(0o755)

    argv_log = tmp_path / "claude_argv.log"
    adapter_log = tmp_path / "adapter_argv.log"

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["CLAUDE_ARGV_LOG"] = str(argv_log)
    env["ADAPTER_ARGV_LOG"] = str(adapter_log)
    env["LAUNCH_AUTHOR_NOTIFIER"] = str(tmp_path / "nope" / "missing.sh")   # watcher skipped

    def _run(*args):
        return subprocess.run(
            [str(script_dst), *args], cwd=str(audit_root),
            capture_output=True, text=True, env=env,
        )

    def _round(version, audit=True, packet=None, answers=None, skill="thing"):
        d = audit_root / ".claude" / "skills" / skill / "evidence" / f"v{version}"
        d.mkdir(parents=True)
        if audit:
            (d / "audit.md").write_text(AUDIT_BODY.format(ver=version))
        if packet is not None:
            (d / "fix_packet.md").write_text(packet)
        if answers is not None:
            (d / "owner_answers.md").write_text(answers)
        return d

    def _launched_argv():
        return argv_log.read_text().splitlines() if argv_log.exists() else []

    def _grouped_round(version, group="g", audit=True, packet=None, answers=None, skill="thing"):
        d = audit_root / "skills" / group / ".claude" / "skills" / skill / "evidence" / f"v{version}"
        d.mkdir(parents=True)
        if audit:
            (d / "audit.md").write_text(AUDIT_BODY.format(ver=version))
        if packet is not None:
            (d / "fix_packet.md").write_text(packet)
        if answers is not None:
            (d / "owner_answers.md").write_text(answers)
        return d

    def _grouped_skill(group, skill="thing"):
        d = audit_root / "skills" / group / ".claude" / "skills" / skill
        d.mkdir(parents=True)
        return d

    def _remove_resolver():
        resolver_dst.unlink()

    def _adapter_calls():
        """Every call the launcher made to the adapter, as the argv list each carried."""
        if not adapter_log.exists():
            return []
        return [json.loads(line) for line in adapter_log.read_text().splitlines()]

    def _set_providers(text):
        """Replace the instance's own `.providers.toml` — the only file the launcher reads."""
        providers_file.write_text(text)

    providers_file = audit_root / ".providers.toml"
    providers_file.write_text(_DELIVERED_PROVIDERS)
    _run.providers_file = providers_file
    _run.set_providers = _set_providers
    _run.adapter_calls = _adapter_calls
    _run.script = script_dst
    _run.env = env
    _run.root = audit_root
    _run.pin_root = pin_root_dir
    _run.host = host_root
    _run.round = _round
    _run.launched_argv = _launched_argv
    _run.grouped_round = _grouped_round
    _run.grouped_skill = _grouped_skill
    _run.remove_resolver = _remove_resolver
    return _run
