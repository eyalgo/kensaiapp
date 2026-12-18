"""Contract tests for `launch-skill-evals/launcher.sh`.

The shared half — the fixed-prompt guarantee, the `--permission-mode auto` requirement, the
watcher wiring, the CORE_DIR-resolved watcher default — is pinned the way every launcher suite
pins it, and for the same reasons. What is specific to this launcher, and why each is worth
a test:

- **The serialisation guard.** This launcher's reason to exist beyond pollution control: it
  refuses to start a round while another is live. On 2026-07-26 two rounds were launched in
  parallel and both died on the account session limit, losing the reasoning as well as the
  benchmark. A guard that can be forgotten is prose; these tests pin it as behaviour — that it
  fires across skills and across directories (the incident was two worktrees of one repo), that
  it does NOT fire on a finished or vanished round, and that `--force` and `--dry-run` pass.
  It identifies by the recorded agent id, never by the agent's name: Claude Code renames a
  background agent shortly after launch, so a name-matching guard reports a clear field about a
  minute into every round. The lock protocol itself is `<CORE>/tools/evals_round_lock.py`'s,
  tested there; these tests pin only what this launcher does with it.
- **The round report derives from the HIGHEST iteration, not the count.** The two differ the
  moment the sequence has a gap, and `evals/workspace/` is gitignored, so a miscount points a
  round at a directory it would overwrite unrecoverably. The fixture deliberately builds a
  gapped sequence, which is the only shape where a counting bug is visible.
- **A Sonnet driver and no `--agent`.** `model_assignment.md` § Runs with no standing slot puts
  an autonomous tool loop at the worker tier; § Eval runs explains why a role slot must not be
  injected into a measurement. Both are silent regressions if lost — the run still works, it
  just costs the wrong amount or carries a posture it should not.
- **No host-global archive default.** `kensaiapp_structure.md` § core/tools forbids a shared
  tool baking in a machine-local path, so the archive destination comes from
  `KENSAIAPP_EVAL_HISTORY` and its absence is reported rather than guessed.

Isolation: the fixture runs the real script with `tmp_path` as cwd (which the launcher resolves
as its instance root, `$PWD`). A fake `claude` on PATH records the argv it was handed and also
answers `claude agents --json --all` from a test-controlled file, so the serialisation guard can
be driven without any real agent. The watcher and notifier are stubbed via
`LAUNCH_EVALS_WATCHER` / `LAUNCH_EVALS_NOTIFIER`, except the one default-path test which unsets
the watcher override on purpose.
"""


from __future__ import annotations
import json
import os
import re
import subprocess
import time
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from provenance_test_support import assert_provenance_stamped
from test_skill_launcher_telemetry import install_telemetry_command
from kensaiapp_launchers_conftest import _granted_dirs, _plugin_skills



_SCRIPT = (Path(__file__).resolve().parents[2] / 'launch-skill-evals') / "launcher.sh"
# The delivered provider file: the tracked template at the instance root, copied into the instance
# a case runs for. No suite leans on a live `.providers.toml`, which is untracked.
_PROVIDER_EXAMPLE = Path(__file__).resolve().parents[4] / ".providers.toml.example"

# The prefix the launcher's fixed prompt must start with. The serialisation guard matches on it,
# so it is a contract between the launcher and itself across two runs: change it in one place and
# every already-running round becomes invisible to the next launch.
PROMPT_PREFIX = "run the skill-evals benchmark for the "

CLAUDE_STUB = """#!/usr/bin/env bash
# Two jobs. `claude agents ...` answers the launcher's serialisation guard from a file the test
# controls; anything else is the real launch, whose argv we record. The launch branch also prints
# the "backgrounded · <id>" line the real CLI prints, with the same ANSI colour, because the
# launcher parses that line to learn which agent it just started.
if [ "${1:-}" = "agents" ]; then
  if [ -n "${AGENTS_JSON:-}" ] && [ -f "$AGENTS_JSON" ]; then cat "$AGENTS_JSON"; else echo '[]'; fi
  exit 0
fi
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG"
printf 'backgrounded \\xc2\\xb7 \\033[36m%s\\033[39m\\n' "${STUB_AGENT_ID:-newid00}"
"""

WATCHER_STUB = """import sys
# Stands in for watch_agent.py. --list-ids answers the launcher's pre-launch snapshot; any other
# invocation is the real spawn, whose argv we record. The spawn branch also writes stdout+stderr —
# the real watcher does too, and the launcher must keep that in a log — so a regression to
# /dev/null is catchable.
if "--list-ids" in sys.argv:
    print("pre1,pre2")
else:
    print("watcher-stub: stdout line")
    print("watcher-stub: stderr line", file=sys.stderr)
    # Written beside the record and renamed onto it, so the record exists only once it is whole:
    # a reader that saw it the moment `open` made it read an empty file under a loaded run.
    record = __import__("os").environ["WATCHER_ARGV_LOG"]
    with open(record + ".partial", "w") as fh:
        fh.write("\\n".join(sys.argv[1:]))
    __import__("os").replace(record + ".partial", record)
"""

NOTIFIER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$NOTIFIER_ARGV_LOG"
"""


@pytest.fixture
def run(tmp_path):
    """`run(*cli_args) -> CompletedProcess`, invoking the real launcher with `tmp_path` as its
    cwd — which is how the core tool resolves its instance root ($PWD).

    Helpers hang off the callable: `run.skill(name, iterations=…)` creates a skill with an
    evals.json and an optional set of iteration directories; `run.agents([...])` seeds what
    `claude agents` reports; `run.launched_argv()` / `run.watcher_argv()` return recorded argv;
    `run.no_notifier()` points at a missing notifier; `run.default_watcher()` unsets the watcher
    override so the launcher's CORE_DIR-resolved default is exercised; `run.history(path)` sets
    KENSAIAPP_EVAL_HISTORY.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_stub = bin_dir / "claude"
    claude_stub.write_text(CLAUDE_STUB)
    claude_stub.chmod(0o755)

    watcher_stub = tmp_path / "watch_agent_stub.py"
    watcher_stub.write_text(WATCHER_STUB)

    notifier_stub = tmp_path / "notify_stub.sh"
    notifier_stub.write_text(NOTIFIER_STUB)
    notifier_stub.chmod(0o755)

    argv_log = tmp_path / "claude_argv.log"
    watcher_log = tmp_path / "watcher_argv.log"
    agents_json = tmp_path / "agents.json"

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # Points at a path nothing occupies, so this fixture never reads this machine's real
    # published telemetry endpoint (`a-launcher-tags-its-own-run`) — a launcher's own suite
    # is isolated from real machine state exactly like the watcher and the notifier above.
    env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(tmp_path / "no-instrument-endpoint")
    # Explicitly unconfigured: absent would let the source host's own setting answer, and a case
    # that is not about the telemetry command must not depend on this machine's package.
    env[support.COMMAND_VARIABLE] = ""
    env["CLAUDE_ARGV_LOG"] = str(argv_log)
    env["WATCHER_ARGV_LOG"] = str(watcher_log)
    env["AGENTS_JSON"] = str(agents_json)
    env["KENSAIAPP_EVALS_LOCK"] = str(tmp_path / "round.lock.json")
    env["LAUNCH_EVALS_WATCHER"] = str(watcher_stub)
    env["LAUNCH_EVALS_NOTIFIER"] = str(notifier_stub)
    # The instance's own provider file: an unforced launch reads it at the instance root.
    (tmp_path / ".providers.toml").write_text(_PROVIDER_EXAMPLE.read_text(encoding="utf-8"))
    env["HOME"] = str(tmp_path / "home")
    env.pop("KENSAIAPP_EVAL_HISTORY", None)
    (tmp_path / "home").mkdir()

    def _run(*cli_args, cwd=None):
        return subprocess.run(
            [str(_SCRIPT), *cli_args],
            cwd=cwd or str(tmp_path),
            capture_output=True,
            text=True,
            env=env,
        )

    def _skill(name="demo-skill", iterations=(), evals=True):
        skill_dir = tmp_path / ".claude" / "skills" / name
        (skill_dir / "evals").mkdir(parents=True)
        if evals:
            (skill_dir / "evals" / "evals.json").write_text('{"skill_name": "%s", "evals": []}' % name)
        for n in iterations:
            (skill_dir / "evals" / "workspace" / f"iteration-{n}").mkdir(parents=True)
        return skill_dir

    def _agents(entries):
        agents_json.write_text(json.dumps(entries))

    def _launched_argv():
        return argv_log.read_text().splitlines() if argv_log.exists() else []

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

    def _no_notifier():
        env["LAUNCH_EVALS_NOTIFIER"] = str(tmp_path / "nope" / "missing.sh")

    def _default_watcher():
        env.pop("LAUNCH_EVALS_WATCHER", None)

    def _history(path):
        env["KENSAIAPP_EVAL_HISTORY"] = str(path)

    def _hold(agent_id="held01", state="working", skill="other-skill", cwd="/elsewhere"):
        """Seed a round lock naming `agent_id`, and report that agent in the given state.

        Both halves matter: the lock says which round is held, the agent list says whether it is
        still alive. The guard refuses only when both agree it is working.
        """
        lock.write_text(json.dumps({"agent_id": agent_id, "skill": skill, "cwd": cwd, "iteration": 9}))
        if state is not None:
            _agents([{"id": agent_id, "kind": "background", "cwd": cwd,
                      "state": state, "name": "some renamed thing"}])

    def _lock_body():
        return json.loads(lock.read_text()) if lock.exists() else None

    def _stub_id(value):
        env["STUB_AGENT_ID"] = value

    def _grouped_skill(group="g", name="demo-skill", iterations=(), evals=True):
        skill_dir = tmp_path / "skills" / group / ".claude" / "skills" / name
        (skill_dir / "evals").mkdir(parents=True)
        if evals:
            (skill_dir / "evals" / "evals.json").write_text('{"skill_name": "%s", "evals": []}' % name)
        for n in iterations:
            (skill_dir / "evals" / "workspace" / f"iteration-{n}").mkdir(parents=True)
        return skill_dir

    def _bare_grouped_skill(group="g", name="demo-skill"):
        d = tmp_path / "skills" / group / ".claude" / "skills" / name
        d.mkdir(parents=True)
        return d

    lock = tmp_path / "round.lock.json"

    _run.root = tmp_path
    _run.env = env
    _run.skill = _skill
    _run.agents = _agents
    _run.hold = _hold
    _run.lock_body = _lock_body
    _run.lock_path = lock
    _run.stub_id = _stub_id
    _run.launched_argv = _launched_argv
    _run.watcher_argv = _watcher_argv
    _run.no_notifier = _no_notifier
    _run.default_watcher = _default_watcher
    _run.history = _history
    _run.grouped_skill = _grouped_skill
    _run.bare_grouped_skill = _bare_grouped_skill
    return _run
