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

from test_companion_self_answer_shared_helpers_3 import (
    _ABSENT_WAIT,
    _CORE_DIR,
    _SCRIPT,
    run,
)



# --- the two <CORE>-relative paths this folder makes it easy to get wrong (fence 2) --------


def test_watcher_is_found_at_its_resolved_home_when_the_env_override_is_unset(run):
    """Pinned deliberately: this launcher sits at `<CORE>/launchers/companion-self-answer/`, one
    level deeper than the flat launchers. A wrong default does not fail the launch — the primary
    run still starts and only the completion notification never arrives — so the override is
    unset ON PURPOSE and the real `watch_process.py` has to resolve, spawn, and write its log."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.default_watcher()

    result = run("example-product", "fdr")

    assert result.returncode == 0
    assert "completion watch skipped" not in result.stdout
    assert "Completion watch:" in result.stdout
    assert len(_watcher_logs(run.root)) >= 1


def test_the_default_watcher_path_is_written_relative_not_absolute():
    text = _SCRIPT.read_text()

    assert '$CORE_DIR/tools/watch_process.py' in text
    assert '$SCRIPT_DIR/../tools/watch_process.py' not in text


def test_detach_watcher_is_found_at_its_resolved_home_when_nothing_overrides_it(run):
    """The second `<CORE>`-relative path, and the one that fails LOUDLY. There is no env override
    for `DETACH_LIB`, so every passing launch in this suite already runs against the real
    `core/tools/detach_process_watcher.sh` at its real relative depth."""
    product = run.project("example-product")
    run.document(product, "fdr")

    result = run("example-product", "fdr")

    assert result.returncode == 0
    assert "no completion-watch library at" not in result.stdout
    assert run.watcher_argv() != []


def test_a_missing_detach_watcher_is_reported_distinctly_and_does_not_block_the_launch(
    run, tmp_path_factory
):
    product = run.project("example-product")
    run.document(product, "fdr")

    isolated = tmp_path_factory.mktemp("no_detach_lib")
    core_root = isolated / "core"
    launcher_dir = core_root / "launchers" / "companion-self-answer"
    launcher_dir.mkdir(parents=True)
    copied_script = launcher_dir / "launcher.sh"
    copied_script.write_text(_SCRIPT.read_text())
    copied_script.chmod(0o755)
    tools_dir = core_root / "tools"
    tools_dir.mkdir()  # no detach_process_watcher.sh inside it
    # `isolated` carries its own pin.json, so `pin_enter` treats this tree as already its own
    # pin (rule 1) — no `pin.py` call there — but the Claude branch still shells out to
    # `agent_run.py` (Task 19) for its argv, which imports `model_assignment` / `task_context` / `env_file`.
    for tool in ("pin_run.sh", "kensai/domain/pin_arguments.sh", "locked_python.sh", "pin.py", "agent_run.py", "model_assignment.py", "task_context.py", "seat.py",
                 "hook_wiring.py",
                 "env_file.py", "detached_run.sh", "intelligence.py", "run_intelligence.py",
                 "providers.py"):
        (tools_dir / tool).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(_CORE_DIR / "tools" / tool, tools_dir / tool)
    (isolated / "pin.json").write_text(
        json.dumps({"id": "isolated", "source_host_root": str(isolated), "created": "1970-01-01T00:00:00+00:00"})
        + "\n"
    )
    test_support_instance_root.give_python(isolated)

    result = run("example-product", "fdr", script=copied_script)

    assert result.returncode == 0
    assert run.launched_argv() != []          # the primary launch still happened
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []
    assert "no completion-watch library at" in result.stdout


def test_the_detach_block_is_not_hand_copied():
    text = _SCRIPT.read_text()

    assert "detach_process_watcher.sh" in text
    assert "source" in text
    assert "nohup python3" not in text and 'nohup "python3"' not in text


def _watcher_logs(root, expect=1):
    logs_dir = root / "system" / "logs"
    last_sizes = None
    stable_reads = 0
    for _ in range(100):
        if logs_dir.exists():
            logs = sorted(p for p in logs_dir.glob("watch-*.log") if p.stat().st_size)
            if len(logs) >= expect:
                sizes = tuple(p.stat().st_size for p in logs)
                if sizes == last_sizes:
                    stable_reads += 1
                    if stable_reads >= 2:
                        return logs
                else:
                    stable_reads = 0
                last_sizes = sizes
        time.sleep(0.05)
    return sorted(logs_dir.glob("watch-*.log")) if logs_dir.exists() else []
