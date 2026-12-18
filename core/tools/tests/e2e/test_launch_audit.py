"""Contract tests for `launch-audit.sh`.

Deliberately small — the guards, the round resolution delegated to `auditrun`, the fixed-prompt
guarantee, and the fail-closed handoff (chain into `launch-fix-author.sh`, or halt+notify) that
reads the round's own `audit.md` after the completion watch returns. Unlike the detach-and-return
siblings, this launcher always watches FOREGROUND — there is no `--wait` flag, because acting
after the run stops is what the launcher exists to do.

Isolation, as in `test_launch_fix_author.py`: the core-resident launcher derives its own core as
`SCRIPT_DIR/..` (Task 18) and resolves its instance root from its cwd (`$PWD`), so the fixture
copies the launcher and the pin machinery it now unconditionally reaches — `pin_enter` sources
`pin_run.sh`, which shells out to `pin.py`, and the one Claude builder `agent_run.py` (and its own
three module imports `model_assignment.py`, `task_context.py` and `env_file.py`) — into `<tmp>/example-satellite/core/tools/`,
and runs the script from there with `<tmp>/example-satellite/` as cwd, making that the instance root,
with `<tmp>/example-host/` — the host its `.env` binds — for its `--add-dir` to resolve to. `<tmp>/example-satellite/`
itself carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s `_isolated_core`
uses — so `pin_enter` finds this tree already its own pin and neither re-execs nor copies the host:
what the fixture builds is exactly what runs. A fake `claude` on PATH records the argv it was
handed — the assertion surface for the fixed-prompt guarantee. The completion watch is always
stubbed via `$LAUNCH_AUDIT_WATCHER` (a recording, instantly-terminal Python stub — there is no
"real watcher" path to test here, since the watch is unconditional). The fail-closed handoff reads
`audit.md` off disk AFTER the watch returns — a test simulating a landed audit sets
`CLAUDE_WRITES_AUDIT_AT` so the stub `claude` writes the file as its one side effect (mirroring
what the real run would produce), never pre-creating it before the resolve step, which would trip
the refuse-to-overwrite guard on an explicit version instead. `launch-fix-author.sh` is likewise
stubbed as a sibling script beside the copied launcher, recording its own argv.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails



_SCRIPT = Path(__file__).resolve().parents[2] / "launch-audit.sh"
_TOOLS_DIR = Path(__file__).resolve().parents[2]
_AUDITRUN_DIR = Path(__file__).resolve().parents[2] / "auditrun"
_SKILL_PATH_PY = Path(__file__).resolve().parents[2] / "skill_path.py"
_PIN_TOOLS = ("pin.py", "pin_run.sh", "kensai/domain/pin_arguments.sh", "locked_python.sh", "agent_run.py", "model_assignment.py", "task_context.py", "seat.py",
               "env_file.py", "hook_wiring.py")
# The provider reader, the one file it reads, and the two modules the reader imports: the launcher
# asks the reader for its `launch-audit` entry before it resolves the skill.
_PROVIDER_TOOLS = ("providers.py", "run_intelligence.py", "intelligence.py")
_ENTRY = "launch-audit"
# The delivered text is the tracked template at the instance root, which no suite leans a live
# `.providers.toml` for: that file is untracked and absent from a fresh checkout.
_DELIVERED_PROVIDERS = (_TOOLS_DIR.parents[1] / ".providers.toml.example").read_text()

CLAUDE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG"
if [ -n "${CLAUDE_WRITES_AUDIT_AT:-}" ]; then
  mkdir -p "$(dirname "$CLAUDE_WRITES_AUDIT_AT")"
  printf '# Audit\\n' > "$CLAUDE_WRITES_AUDIT_AT"
fi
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

# A watcher that records every call it gets, `--list-ids` included — `WATCH_STUB` records only the
# real watch call, which is not enough to show a launch was refused before it looked at anything.
ANY_CALL_WATCH_STUB = """import os, sys
with open(os.environ["WATCH_ANY_LOG"], "a") as fh:
    fh.write(" ".join(sys.argv[1:]) + "\\n")
sys.exit(0)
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


FIX_AUTHOR_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$FIX_AUTHOR_ARGV_LOG"
exit 0
"""

# Instantly-terminal watcher stub: answers --list-ids (the pre-launch snapshot) with nothing,
# records the real watch call's argv, and exits 0 — foreground "terminal reached" the moment
# it's invoked. What the launcher does next is driven entirely by whether `audit.md` is on disk,
# never by anything this stub says — proving the launcher reads the artifact, not agent state.
WATCH_STUB = """import os, sys
if "--list-ids" in sys.argv:
    sys.exit(0)
log = os.environ.get("WATCH_ARGV_LOG")
if log:
    with open(log, "w") as fh:
        fh.write("\\n".join(sys.argv[1:]))
sys.exit(0)
"""


@pytest.fixture
def run(tmp_path):
    """`run(*args, extra_env=None) -> CompletedProcess`, with helpers hanging off the callable.

    - `run.round(version, audit=False, skill="thing")` creates an evidence folder
    - `run.skill(name)` creates a bare skill dir with no evidence vault
    - `run.launched_argv()` is the argv the stub `claude` received (empty under --dry-run)
    - `run.fix_author_argv()` is the argv the stub `launch-fix-author.sh` received (empty if
      never invoked)
    - `run.watch_argv()` is the argv the stub watcher received on its real (non `--list-ids`) call
    """
    audit_root = tmp_path / "example-satellite"
    audit_root.mkdir()
    # The host whose core the satellite binds — named by the satellite's own `.env`, the way a
    # real satellite names it, so the --add-dir resolves to it wherever it sits.
    host_root = tmp_path / "example-host"
    (host_root / "core").mkdir(parents=True)
    (audit_root / ".env").write_text(f"CORE={host_root / 'core'}\n")

    # The pin root is its OWN tree, distinct from `audit_root` (the instance root this launcher's
    # cwd resolves to) — the shape a real pin always has (`~/.kensaiapp/pins/<id>/`, never the
    # live host itself). Keeping them distinct is what lets `test_the_instance_repo_is_not_added_
    # to_itself`-shaped assertions stay meaningful: a pin root that coincided with the instance
    # root would make the adapter's own trailing `--add-dir <pin root>` (Task 7) indistinguishable
    # from the very add-dir a test is asserting THIS launcher's own logic did or didn't add.
    pin_root_dir = tmp_path / "pin"
    test_support_instance_root.give_python(pin_root_dir)
    tools_dir = pin_root_dir / "core" / "tools"   # this script lives in <CORE>/tools (Task 18)
    tools_dir.mkdir(parents=True)

    script_dst = tools_dir / "launch-audit.sh"
    shutil.copy2(_SCRIPT, script_dst)
    script_dst.chmod(0o755)

    shutil.copytree(_AUDITRUN_DIR, tools_dir / "auditrun",
                     ignore=shutil.ignore_patterns("__pycache__"))

    resolver_dst = tools_dir / "skill_path.py"
    shutil.copy2(_SKILL_PATH_PY, resolver_dst)

    fix_author_dst = tools_dir / "launch-fix-author.sh"
    fix_author_dst.write_text(FIX_AUTHOR_STUB)
    fix_author_dst.chmod(0o755)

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
        json.dumps({"id": "isolated-audit", "source_host_root": str(pin_root_dir),
                    "created": "1970-01-01T00:00:00+00:00"})
        + "\n"
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_stub = bin_dir / "claude"
    claude_stub.write_text(CLAUDE_STUB)
    claude_stub.chmod(0o755)

    watcher = tmp_path / "watch_rec.py"
    watcher.write_text(WATCH_STUB)

    argv_log = tmp_path / "claude_argv.log"
    fix_author_argv_log = tmp_path / "fix_author_argv.log"
    watch_argv_log = tmp_path / "watch_argv.log"
    adapter_log = tmp_path / "adapter_argv.log"

    env = dict(os.environ)
    env.pop("KENSAIAPP_NOTIFIER", None)   # never let a host-set real notifier leak into a test
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["CLAUDE_ARGV_LOG"] = str(argv_log)
    env["FIX_AUTHOR_ARGV_LOG"] = str(fix_author_argv_log)
    env["WATCH_ARGV_LOG"] = str(watch_argv_log)
    env["ADAPTER_ARGV_LOG"] = str(adapter_log)
    env["LAUNCH_AUDIT_NOTIFIER"] = str(tmp_path / "nope" / "missing.sh")   # notifier off by default
    env["LAUNCH_AUDIT_WATCHER"] = str(watcher)

    def _run(*args, extra_env=None, cwd=None):
        e = dict(env)
        if extra_env:
            e.update(extra_env)
        return subprocess.run(
            [str(script_dst), *args], cwd=str(cwd or audit_root),
            capture_output=True, text=True, env=e,
        )

    def _round(version, audit=False, skill="thing"):
        d = audit_root / ".claude" / "skills" / skill / "evidence" / f"v{version}"
        d.mkdir(parents=True)
        if audit:
            (d / "audit.md").write_text(f"# Audit — thing v{version}\n")
        return d

    def _skill(name="thing"):
        d = audit_root / ".claude" / "skills" / name
        d.mkdir(parents=True)
        return d

    def _launched_argv():
        return argv_log.read_text().splitlines() if argv_log.exists() else []

    def _fix_author_argv():
        return fix_author_argv_log.read_text().splitlines() if fix_author_argv_log.exists() else []

    def _watch_argv():
        return watch_argv_log.read_text().splitlines() if watch_argv_log.exists() else []

    def _grouped_round(version, group="g", audit=False, skill="thing"):
        d = audit_root / "skills" / group / ".claude" / "skills" / skill / "evidence" / f"v{version}"
        d.mkdir(parents=True)
        if audit:
            (d / "audit.md").write_text(f"# Audit — thing v{version}\n")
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
    _run.tmp = tmp_path
    _run.round = _round
    _run.skill = _skill
    _run.launched_argv = _launched_argv
    _run.fix_author_argv = _fix_author_argv
    _run.watch_argv = _watch_argv
    _run.grouped_round = _grouped_round
    _run.grouped_skill = _grouped_skill
    _run.remove_resolver = _remove_resolver
    return _run
