"""Contract tests for `companion-self-answer/launcher.sh` (rebuilt v2).

**v1 is deleted (`b68d56de`) and is not the model.** It addressed a bare `<target>` — a
`REFERENCE_ROOT/../<target>` guess that could not reach a satellite living elsewhere, could not
take `<satellite>/<project>` addressing, and could not be told which companion to answer at all
(its prompt was fixed at "scoped to the target"). This suite proves none of that comes back.

**The model was the product document launchers', `product-fdr`'s first.** This launcher takes `<project> <document>`, resolves
the project card exactly as every `product-*` sibling does (`Product path:`, stripped through its
trailing HTML comment, external-vs-internal `--add-dir`), and resolves `<document>` against the
`docs/` **directory entry** — matched case-insensitively, used at the case the FILE carries, and
the companion taken beside it. Never a path, never an instance, never a `case` arm naming a
document. The case is read rather than composed because six of the seven documents are upper-case
on disk and the FDR alone is lower, so no casing rule fits all seven and any that tried would
need the list this launcher may not hold.

**The one designed part, kept from v1 because it was never the defect: seat resolution.** The
seat is read at launch time from the companion the run will answer — never mapped from a table —
in this order: read the companion's `re-run \\`<skill>\\`` line, read that skill's own launcher's
`--agent` value (bare-identity folder first, then the fixed prompt-literal grep). Two fallbacks,
neither a halt: no seat derivable, or a seat whose agent file is not on disk — both launch a
seatless session. The run's model is the producing skill's own (`intelligence/<provider>.md`),
never a fallback of this launcher's.

Two env overrides beyond the usual watcher/notifier pair, kept from v1 for the same reason:
`LAUNCH_COMPANION_SELF_ANSWER_LAUNCHERS_DIR` / `_AGENT_GROUPS_DIR` stand in for `<CORE>/launchers/`
and the groups directory `skills/`, so seat resolution is proven on a fixture tree, never on
whatever this repo happens to hold that day.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance.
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
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from provenance_test_support import (
    assert_provenance_stamped,
    telemetry_pairs,
)
from test_skill_launcher_telemetry import install_telemetry_command
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)



_SCRIPT = (Path(__file__).resolve().parents[2] / 'companion-self-answer') / "launcher.sh"
_CORE_DIR = _SCRIPT.parent.parent.parent
_REPO = _CORE_DIR.parent

CLAUDE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG"
printf '%s\\n' '{"type":"result","subtype":"success","is_error":false,"result":"ok"}'
"""

WATCHER_STUB = """import sys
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

# A companion reader that raises the error a refused `read_text()` raises. The launcher reads only
# the reader's exit status, so this refusal holds for root too, which a file mode does not.
REFUSING_READER_STUB = """import errno
import sys

raise PermissionError(errno.EACCES, "Permission denied", sys.argv[-1])
"""

NOTIFIER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$NOTIFIER_ARGV_LOG"
"""

# The keep-awake bind is detached, so its caffeinate lands after the launcher returns. Under a
# loaded parallel run (`-n 32`, `core/pytest.ini`) the stub's first exec queues behind every other
# first exec on the machine — `warm_executables` (`core/launchers/conftest.py`) takes that out of
# the window — and a presence case also holds its watcher until the record exists. A presence
# check waits for the record with no deadline of this file's own — the suite's per-test timeout
# bounds it, since a loaded run can queue the exec for longer than any fixed budget. An absence
# check passes `wait=2.5`, a short settle.

CAFFEINATE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$CAFFEINATE_ARGV_LOG"
"""


# The run is a detached process: its stub records after the launcher returns, and under the
# suite's parallel load its first exec can queue behind other workers for longer than any fixed
# budget. So a presence check waits with no deadline of this file's own, and the suite's per-test
# timeout bounds it. A launch that was refused, or only dry-run, spawned nothing and never will, so
# its absence is read after `_ABSENT_WAIT`, a short settle.
_ABSENT_WAIT = 0.5


def _await_hook_result(hook_log):
    # The completion hook runs inside the detached watcher, after the launcher returns, and under
    # the suite's parallel load it can land later than any fixed budget. So, like every presence
    # check above, this waits with no deadline of this file's own — the suite's per-test timeout
    # bounds it. The shell makes the file before printf writes into it, so an empty file is not
    # yet the hook's result.
    while not (hook_log.exists() and hook_log.read_text()):
        time.sleep(0.05)


@pytest.fixture
def run(tmp_path, warm_executables):
    """`run(*cli_args) -> CompletedProcess`, invoking the real launcher with `tmp_path` as its
    cwd — which is how the launcher resolves its instance root (`$PWD`). Helpers hang off the
    callable, mirroring `product-fdr`'s fixture plus `companion-self-answer` v1's seat-resolution
    helpers (`skill_launcher` / `agent_file`), adapted for `<project> <document>` addressing.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, content in (("claude", CLAUDE_STUB), ("caffeinate", CAFFEINATE_STUB)):
        warm_executables.link(bin_dir / name, content)

    watcher_stub = tmp_path / "watch_agent_stub.py"
    watcher_stub.write_text(WATCHER_STUB)

    notifier_stub = warm_executables.link(tmp_path / "notify_stub.sh", NOTIFIER_STUB)

    argv_log = tmp_path / "claude_argv.log"
    watcher_log = tmp_path / "watcher_argv.log"
    caffeinate_log = tmp_path / "caffeinate_argv.log"
    watcher_release = tmp_path / "watcher_release"

    launchers_dir = tmp_path / "fixture_launchers"
    launchers_dir.mkdir()
    groups_dir = tmp_path / "fixture_groups"
    groups_dir.mkdir()
    loaders_dir = tmp_path / "fixture_loaders"
    loaders_dir.mkdir()

    home = tmp_path / "home"
    home.mkdir()
    # The instance's own provider file: an unforced launch reads it at the instance root.
    (tmp_path / ".providers.toml").write_text(_DELIVERED_PROVIDERS)

    env = dict(os.environ)
    env.pop("KENSAIAPP_AGENT_PROVIDER", None)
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
    env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)
    env["WATCHER_STUB_RELEASE"] = str(watcher_release)
    env["LAUNCH_COMPANION_SELF_ANSWER_WATCHER"] = str(watcher_stub)
    env["LAUNCH_COMPANION_SELF_ANSWER_NOTIFIER"] = str(notifier_stub)
    env["LAUNCH_COMPANION_SELF_ANSWER_LAUNCHERS_DIR"] = str(launchers_dir)
    env["LAUNCH_COMPANION_SELF_ANSWER_AGENT_GROUPS_DIR"] = str(groups_dir)
    env["LAUNCH_COMPANION_SELF_ANSWER_LOADERS_DIR"] = str(loaders_dir)
    env["LAUNCH_COMPANION_SELF_ANSWER_SKILLS_ROOT"] = str(tmp_path)
    env["HOME"] = str(home)

    def _run(*cli_args, script=_SCRIPT, cwd=None):
        return subprocess.run(
            [str(script), *cli_args],
            cwd=cwd or str(tmp_path),
            capture_output=True,
            text=True,
            env=env,
        )

    def _resolve_product_dir(product_path):
        if product_path.startswith("~/"):
            return home / product_path[2:]
        if product_path.startswith("/"):
            return Path(product_path)
        return tmp_path / product_path

    def _project(name, product_path="products/thing", card=None):
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True)
        if card is None:
            card = f"# {name}\n\n**Product path:** {product_path}\n**Behave:** none — a test card\n"
        (project_dir / "project.md").write_text(card)
        product_dir = _resolve_product_dir(product_path)
        (product_dir / "docs").mkdir(parents=True, exist_ok=True)
        return product_dir

    def _document(product_dir, doc, content=None):
        docs = Path(product_dir) / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        path = docs / f"{doc}.md"
        path.write_text(content or f"# {doc.upper()}\n\nSettled document.\n")
        return path

    def _companion(product_dir, doc, skill=None, extra_header=""):
        docs = Path(product_dir) / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        header = f"> Companion to `{doc}.md`.\n"
        if skill:
            header += f"> Answer inline, commit, then re-run `{skill}`.\n"
        header += extra_header
        path = docs / f"{doc}_open_issues.md"
        path.write_text(
            f"# {doc} open issues\n\n{header}\n---\n\n## 1. Open issues\n\n"
            "### 1.1 A question\n- **Answer:** <the owner fills this in>\n"
        )
        return path

    def _skill_launcher(skill, agent=None, folder=None, prompt_skill=None):
        """A fixture sibling launcher under `LAUNCHERS_DIR` — the model
        `set -- claude --bg "$prompt" --agent <agent> --permission-mode auto` line, or a bare
        seatless line when `agent` is None (a skill that names no seat)."""
        d = launchers_dir / (folder or skill)
        d.mkdir(parents=True, exist_ok=True)
        body = f'#!/usr/bin/env bash\nprompt="invoke the {prompt_skill or skill} skill for the thing."\n'
        if agent:
            body += f'set -- claude --bg "$prompt" --agent {agent} --permission-mode auto\n'
        else:
            body += 'set -- claude --bg "$prompt" --model opus --permission-mode auto\n'
        (d / "launcher.sh").write_text(body)
        return d / "launcher.sh"

    def _agent_path(seat):
        """Where a seat's agent file lives in the fixture: its own group, as in the real tree."""
        return groups_dir / seat / ".claude" / "agents" / f"{seat}.md"

    def _write_agent(seat, text):
        _agent_path(seat).parent.mkdir(parents=True, exist_ok=True)
        _agent_path(seat).write_text(text)

    def _agent_file(seat, loader=True):
        """An agent file, and by default the loader that makes the agent a SEAT.

        `loader=False` builds the other kind on purpose — a posture-free agent carrying only a
        tool grant (`delegate`). The launcher must not answer a companion
        under one of those, and the loader is the only thing on disk that tells them apart.
        """
        _write_agent(seat, f"# {seat}\n")
        if loader:
            (loaders_dir / f"{seat.replace('-', '_')}_global.md").write_text(f"# {seat} loader\n")

    def _hold_watcher_until_kept_awake():
        env["WATCHER_STUB_HOLD_UNTIL"] = str(caffeinate_log)

    def _launched_argv(wait=None):
        # The run is a detached process, so what its stub recorded lands after the launcher returns.
        # `wait=None` waits until the record exists; a number is an absence check's settle.
        while wait is None or wait > 0:
            if argv_log.exists() and argv_log.read_text():
                return argv_log.read_text().splitlines()
            time.sleep(0.05)
            wait = None if wait is None else wait - 0.05
        return []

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

    def _caffeinate_calls(wait=None):
        # `wait=None` waits until the record exists; a number is an absence check's settle.
        while wait is None or wait > 0:
            if caffeinate_log.exists() and caffeinate_log.read_text():
                return len([l for l in caffeinate_log.read_text().splitlines() if l == "-i"])
            time.sleep(0.05)
            wait = None if wait is None else wait - 0.05
        return 0

    def _no_notifier():
        env["LAUNCH_COMPANION_SELF_ANSWER_NOTIFIER"] = str(tmp_path / "nope" / "missing.sh")

    def _default_watcher():
        env.pop("LAUNCH_COMPANION_SELF_ANSWER_WATCHER", None)

    _run.root = tmp_path
    _run.home = home
    _run.launchers_dir = launchers_dir
    _run.groups_dir = groups_dir
    _run.agent_path = _agent_path
    _run.write_agent = _write_agent
    _run.loaders_dir = loaders_dir
    _run.env = env
    _run.hold_watcher_until_kept_awake = _hold_watcher_until_kept_awake
    _run.project = _project
    _run.document = _document
    _run.companion = _companion
    _run.skill_launcher = _skill_launcher
    _run.agent_file = _agent_file
    _run.launched_argv = _launched_argv
    _run.watcher_argv = _watcher_argv
    _run.caffeinate_calls = _caffeinate_calls
    _run.no_notifier = _no_notifier
    _run.default_watcher = _default_watcher
    yield _run
    watcher_release.touch()


def _telemetry_command(run):
    """A runnable telemetry command in the run's HOME, named in its environment — the neutral
    fixture command, so a case about the launcher's output has something to call."""
    install_telemetry_command(run.home, run.env)


# --- --dry-run -------------------------------------------------------------------------------


def _dry_run_argv(stdout):
    """The provider argv a dry run printed, from the provider's own name on."""
    for line in stdout.splitlines():
        tokens = _provider_argv(shlex.split(line.strip())) if line.strip() else []
        if tokens[:1] in (["claude"], ["codex"], ["codex-skill"], ["agy"]):
            return tokens
    raise AssertionError(f"no provider command in:\n{stdout}")


# --- the provider: the flag, else the variable, else this launcher's entry in .providers.toml ---

# The delivered text is the tracked template at the instance root, which no suite leans a live
# `.providers.toml` for: that file is untracked and absent from a fresh checkout.
_DELIVERED_PROVIDERS = (_CORE_DIR.parent / ".providers.toml.example").read_text()
_ENTRY = 'companion-self-answer = "claude"\n'


def _entry(value):
    """The delivered file with only `launchers.companion-self-answer` changed to `value`."""
    assert _ENTRY in _DELIVERED_PROVIDERS
    return _DELIVERED_PROVIDERS.replace(_ENTRY, f'companion-self-answer = "{value}"\n', 1)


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


def _publish_endpoint(run):
    """A published telemetry endpoint, so a dry run prints its `Telemetry:` line."""
    endpoint = run.root / "published-endpoint"
    endpoint.write_text("http://127.0.0.1:4318\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint)
    _telemetry_command(run)


def _document_to_answer(run):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    return product
