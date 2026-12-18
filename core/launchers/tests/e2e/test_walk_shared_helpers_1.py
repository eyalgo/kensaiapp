"""Contract tests for `walk/launcher.sh`.

**Named for the identity, `test_walk.py`** (`kensaiapp_structure.md` § Owner-run launcher
folder).

**The engine is stubbed, never run for real, except where a test says otherwise.** A real `--start`
would open a station and launch a real `claude --bg` run. What the engine does with its argv is
`core/tools/test_chain_development.py`'s to pin; this suite pins the argv this launcher builds.

**No test invokes a real notifier.** `KENSAIAPP_NOTIFIER` is cleared on every call — to a spy when a
test asks for one, to nothing otherwise.
"""


from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails



_SCRIPT = (Path(__file__).resolve().parents[2] / 'walk') / "launcher.sh"
_EXAMPLE = Path(__file__).resolve().parents[4] / ".providers.toml.example"
_CORE = _SCRIPT.parent.parent.parent

ENGINE_STUB = """#!/usr/bin/env python3
import json, os, sys
if "--describe" in sys.argv:
    with open(os.environ["DESCRIBE_ARGV_LOG"], "w") as fh:
        fh.write("\\n".join(sys.argv[1:]))
    refusal = os.environ.get("DESCRIBE_REFUSE")
    if refusal:
        print("chain_development: " + refusal, file=sys.stderr)
        sys.exit(3)
    sys.stdout.write(os.environ.get("DESCRIBE_STDOUT", "key=2026-09-15_stub\\nentry=design\\n"))
    sys.exit(0)
with open(os.environ["ENGINE_ARGV_LOG"], "w") as fh:
    fh.write("\\n".join(sys.argv[1:]))
if os.environ.get("ENGINE_HISTORY_LOG"):
    with open(os.environ["ENGINE_HISTORY_LOG"], "a") as fh:
        fh.write(json.dumps(sys.argv[1:]) + "\\n")
print(os.environ.get("ENGINE_STUB_LINE", "engine-stub: started"))
sys.exit(int(os.environ.get("ENGINE_STUB_EXIT", "0")))
"""

# The definition engine stub stands in for `chain.py` behind `product-docs` and `prd-and-finish-line`,
# which run for real. It records its argv, and on request it refuses (non-zero, reason on stderr)
# or fires its `--on-end` value the way `run_end_hook` does: `shlex.split` plus the end, cwd the
# root. The hook's own return code and output are written to a log the tests read.
DEFINITION_STUB = """#!/usr/bin/env python3
import json, os, shlex, subprocess, sys
with open("__CALLS__", "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
if int(os.environ.get("DEF_STUB_EXIT", "0")):
    print(os.environ.get("DEF_STUB_REFUSAL", "refused"), file=sys.stderr)
    sys.exit(int(os.environ["DEF_STUB_EXIT"]))
for end in filter(None, os.environ.get("DEF_STUB_FIRE", "").split(",")):
    hook = sys.argv[1:][sys.argv[1:].index("--on-end") + 1]
    done = subprocess.run(shlex.split(hook) + [end], cwd=os.getcwd(), capture_output=True,
                          text=True)
    with open("__HOOKS__", "a") as fh:
        fh.write(json.dumps([done.returncode, done.stdout, done.stderr]) + "\\n")
"""

NOTIFIER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$NOTIFIER_ARGV_LOG"
"""


@pytest.fixture
def run(tmp_path, _session_pin):
    """`run(*cli_args) -> CompletedProcess`, invoking the real launcher with `tmp_path` as its
    cwd — the launcher's own instance root. `run.core_dir` is the session pin's own `core/` —
    every `<CORE>`-derived value the launcher hands the engine resolves there, since the launcher
    enters that pin before anything else reads `CORE_DIR` (Task 20)."""
    engine_stub = tmp_path / "engine_stub.py"
    engine_stub.write_text(ENGINE_STUB)
    engine_stub.chmod(0o755)
    argv_log = tmp_path / "engine_argv.log"
    describe_log = tmp_path / "describe_argv.log"

    history_log = tmp_path / "engine_history.log"
    hooks_log = tmp_path / "definition_hooks.log"
    definition_logs = {}
    env = dict(os.environ)
    env.pop("KENSAIAPP_NOTIFIER", None)
    for name in ("ENGINE_STUB_LINE", "ENGINE_STUB_EXIT"):
        env.pop(name, None)
    for name in ("DESCRIBE_REFUSE", "DESCRIBE_STDOUT"):
        env.pop(name, None)
    for name in ("DEF_STUB_EXIT", "DEF_STUB_REFUSAL", "DEF_STUB_FIRE", "KENSAIAPP_DEFINITION"):
        env.pop(name, None)
    env["LAUNCH_WALK_SCRIPT"] = str(engine_stub)
    env["ENGINE_ARGV_LOG"] = str(argv_log)
    env["ENGINE_HISTORY_LOG"] = str(history_log)
    env["DESCRIBE_ARGV_LOG"] = str(describe_log)
    # One definition-engine stub per sibling, each with its own call log: the siblings run for real
    # and reach their stub through the override each already has for its engine.
    for kind, variable in (("product", "LAUNCH_CHAIN_PRODUCT_SCRIPT"),
                           ("finish-line", "LAUNCH_CHAIN_FINISH_LINE_SCRIPT")):
        definition_logs[kind] = tmp_path / f"definition_{kind}_calls.log"
        stub_path = tmp_path / f"definition_{kind}_stub.py"
        stub_path.write_text(DEFINITION_STUB.replace("__CALLS__", str(definition_logs[kind]))
                             .replace("__HOOKS__", str(hooks_log)))
        stub_path.chmod(0o755)
        env[variable] = str(stub_path)
    env["HOME"] = str(tmp_path / "home")
    (tmp_path / "home").mkdir()

    def _run(*cli_args):
        return subprocess.run([str(_SCRIPT), *cli_args], cwd=str(tmp_path),
                              capture_output=True, text=True, env=env)

    def _project(name, product_path="products/thing", card=None, definition="none"):
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True)
        if card is None:
            card = f"# {name}\n\n**Product path:** {product_path}\n**Behave:** none — a test card\n"
            if definition is not None:
                card += f"**Definition:** {definition}\n"
        (project_dir / "project.md").write_text(card)

    def _card(name):
        return tmp_path / "system" / "projects" / name / "project.md"

    def _rewrite_card(name, old, new):
        card = _card(name)
        text = card.read_text()
        assert old in text
        card.write_text(text.replace(old, new))

    def _engine_argv():
        return argv_log.read_text().splitlines() if argv_log.exists() else []

    def _describe_argv():
        return describe_log.read_text().splitlines() if describe_log.exists() else []

    def _value(flag):
        argv = _engine_argv()
        return argv[argv.index(flag) + 1]

    def _json_lines(path):
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def _change_calls():
        return _json_lines(history_log)

    def _change_starts():
        return [call for call in _change_calls() if call[0] == "--start"]

    def _definition_calls(kind):
        return _json_lines(definition_logs[kind])

    def _hook_results():
        return _json_lines(hooks_log)

    def _pending(project=None):
        logs = tmp_path / "system" / "logs"
        pattern = f"chain-walk-{project or '*'}-pending.*"
        return sorted(path.name for path in logs.glob(pattern)) if logs.exists() else []

    def _hook_of(call):
        return shlex.split(call[call.index("--on-end") + 1])

    def _fire(call, end, env=None):
        """Run a definition walk's recorded end hook the way the engine does."""
        return subprocess.run(_hook_of(call) + [end], cwd=str(tmp_path), capture_output=True,
                              text=True, env=env or dict(_run.env))

    def _forget_engine_calls():
        history_log.unlink(missing_ok=True)
        argv_log.unlink(missing_ok=True)

    _run.root = tmp_path
    _run.env = env
    _run.core_dir = _session_pin.core
    _run.pin_root = _session_pin.root
    _run.project = _project
    _run.engine_argv = _engine_argv
    _run.describe_argv = _describe_argv
    _run.value = _value
    _run.card = _card
    _run.rewrite_card = _rewrite_card
    _run.change_calls = _change_calls
    _run.change_starts = _change_starts
    _run.definition_calls = _definition_calls
    _run.hook_results = _hook_results
    _run.pending = _pending
    _run.hook_of = _hook_of
    _run.fire = _fire
    _run.forget_engine_calls = _forget_engine_calls
    return _run


# --- the card's Definition line: what it is, and what runs before the change (CP-433 to CP-453) ---
#
# The sibling definition launchers (`product-docs`, `prd-and-finish-line`) run for real; only the engine
# behind each is a recording stub. The change engine is a stub too, so a "change started" is a line
# in its history and never a real walk.

_DEFINITION_LINES = {
    "full": "walk: definition=full — the product-docs walk runs first, then the change",
    "prd-and-finish-line": ("walk: definition=prd-and-finish-line — the prd-and-finish-line walk runs first, then the "
                  "change"),
    "none": "walk: definition=none — the walk alone",
}
_SIBLING_OF = {"full": "product", "prd-and-finish-line": "finish-line"}
_PRODUCT_SPINE = "PRD,FINISH_LINE,SRS,UXD,DESIGN,CONTENT,SDD,FDR,ADR,NFDR"
_NO_LINE = ("walk: no 'Definition:' line in {card} — add **Definition:** full, prd-and-finish-line "
            "or none")
_BAD_VALUE = ("walk: 'Definition:' in {card} reads '{value}' — it must be full, prd-and-finish-line "
              "or none")
_DUPLICATE = "walk: {card} carries {n} 'Definition:' lines — it must carry one"
_WHOLE_SPINE_ENDS = ("settled", "left_for_the_owner")
_STOP_NOTICE = ("walk: no walk waiting on a definition walk will start now. This "
                "stop leaves the definition walk alone. The product-docs or prd-and-finish-line launcher's own "
                "--stop ends it.")
_DEFINITION_REFUSED = ("walk: the definition walk did not start, so the walk will "
                       "not start either")


def _card(*lines, product_path="products/thing"):
    return "\n".join(["# example-product", "", f"**Product path:** {product_path}", "**Behave:** none — a test card", *lines, ""])


def _after_product_path(stdout):
    lines = stdout.splitlines()
    index = next(i for i, line in enumerate(lines)
                 if line.startswith("walk: product path="))
    return lines[index + 1]


def _flag_value(argv, flag):
    return argv[argv.index(flag) + 1] if flag in argv else None


def _start_and_baseline(run, definition, *cli_args):
    """The walk a `none` launch with these options starts, and a `definition` launch of the
    same project and options (not yet ended): `(baseline_argv, launch_result)`."""
    assert run("example-product", *cli_args).returncode == 0
    baseline = run.change_starts()[-1]
    run.forget_engine_calls()
    run.rewrite_card("example-product", "**Definition:** none", f"**Definition:** {definition}")
    return baseline, run("example-product", *cli_args)
