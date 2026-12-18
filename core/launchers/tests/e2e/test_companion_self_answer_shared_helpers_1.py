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
    run,
)



def _intelligence(skill_dir, provider, model="claude-m-1", effort=None, text=None):
    """`<skill dir>/intelligence/<provider>.md` — the producing skill's model and effort."""
    folder = skill_dir / "intelligence"
    folder.mkdir(exist_ok=True)
    if text is None:
        text = f"# {provider} intelligence\n\n**Model:** {model}\n"
        if effort is not None:
            text += f"**Effort:** {effort}\n"
    (folder / f"{provider}.md").write_text(text)
    return folder / f"{provider}.md"


def _skill_declaration(run, skill, agent=None, model=None, group=None):
    """A producing skill's own `launcher.md`, where `<CORE>/launchers/skill/launcher.sh` reads its
    seat — flat under `.claude/skills/`, or grouped under `skills/<group>/`."""
    base = run.root / "skills" / group if group else run.root
    skill_dir = base / ".claude" / "skills" / skill
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(f"---\nname: {skill}\n---\n")
    fields = ""
    if agent:
        fields += f"**Agent:** {agent}\n"
    if model:
        fields += f"**Model:** {model}\n"
    (skill_dir / "launcher.md").write_text(
        f"# {skill} — unattended launch\n\nProse naming **Agent:** mid-line.\n\n{fields}"
        f"**Arguments:** <project>\n**Prompt:** invoke the {skill} skill for the {{project}} project.\n")
    return skill_dir / "launcher.md"


def _seat_run(run, seat):
    """A `example-product` FDR produced by `product-fdr` under `seat`."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent=seat)
    return product


# Exercise the real provider adapter with a recording executable, without paid model runs.
def _codex_fixture(run):
    skill = run.root / "skills/companion/.claude/skills/companion-self-answer"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Answer the companion\n")
    log = run.root / "codex-argv.json"
    run.env["CODEX_ARGV_LOG"] = str(log)
    stub = run.root / "bin/codex"
    from kensaiapp_launchers_conftest import CODEX_STUB
    stub.write_text(CODEX_STUB)
    stub.chmod(0o755)
    return skill, log


def _codex_args(path):
    import json

    # The recording executable runs detached, so its record waits with no deadline of this
    # file's own — the suite's per-test timeout bounds it.
    while not (path.exists() and path.read_text()):
        time.sleep(0.05)
    return json.loads(path.read_text())
