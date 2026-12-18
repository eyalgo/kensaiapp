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

from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
    _intelligence,
    _skill_declaration,
)
from test_companion_self_answer_shared_helpers_3 import (
    _dry_run_argv,
    run,
)



# --- the run's model is the producing skill's (CP-176, CP-177) ------------------------------------

_PROVIDERS = ["claude", "codex", "gemini"]


def _models(argv):
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--model"]


def _effort_levels(argv, provider):
    if provider == "codex":
        return [a.split('"')[1] for a in argv if a.startswith("model_reasoning_effort=")]
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--effort"]


def _producer(run, provider_files=("claude", "codex", "gemini"), effort=None):
    """A `example-product` FDR companion whose producer `product-fdr` declares its seat and carries an
    intelligence file for each named provider. Returns the producer's skill dir."""
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    declaration = _skill_declaration(run, "product-fdr", agent="principal-pm", group="principal-pm")
    run.agent_file("principal-pm")
    for provider in provider_files:
        _intelligence(declaration.parent, provider, "claude-m-1", effort)
    return declaration.parent


def _no_companion(run, product):
    pass


def _companion_with_no_rerun_line(run, product):
    run.companion(product, "fdr", skill=None)


def _companion_naming_a_skill_that_resolves_nowhere(run, product):
    run.companion(product, "fdr", skill="nobody-launches-this")


def _seat_with_no_agent_file(run, product):
    run.companion(product, "fdr", skill="some-skill")
    run.skill_launcher("some-skill", agent="principal-architect")


_UNDERIVABLE = [
    _no_companion,
    _companion_with_no_rerun_line,
    _companion_naming_a_skill_that_resolves_nowhere,
    _seat_with_no_agent_file,
]


def _producer_with_no_intelligence_folder(run, product):
    run.companion(product, "fdr", skill="product-fdr")
    _skill_declaration(run, "product-fdr", agent="principal-pm", group="principal-pm")
    run.agent_file("principal-pm")


_FALLBACKS = _UNDERIVABLE + [_producer_with_no_intelligence_folder]


# --- a companion answered seat by seat — items group by the seat their `Seat:` tag resolves to --
#   Each open item may carry `- **Seat:** <seat>`. The launcher reads the open items through
#   `core/tools/companion_items.py`, resolves every tag with the checks it already holds for the
#   producer's seat, and starts one run per distinct seat, one after another. A single group is
#   today's launch.

_SLOT_HEADER = (
    "> Companion to `fdr.md`.\n"
    ">\n"
    "> **Answer inline** — fill each **Answer** / **Your call** slot — **commit this file**, then\n"
    "> re-run `product-fdr`.\n"
)
_OPEN_SLOT = "<the owner fills this in>"


def _items_text(items):
    """`items`: (number, tag or None, filled) — a companion body, one `### ` block per item."""
    blocks = []
    for number, tag, filled in items:
        block = f"### {number} A question\n"
        if tag is not None:
            block += f"- **Seat:** {tag}\n"
        block += f"- **Answer:** {'confirm' if filled else _OPEN_SLOT}\n"
        blocks.append(block)
    return (f"# fdr open issues\n\n{_SLOT_HEADER}\n---\n\n## 1. Open issues\n\n"
            + "\n".join(blocks))


def _seat_fixture(run, items, producer="cto", agents=("cpo", "cdo"), product_path="products/thing"):
    """A `example-product` FDR whose companion carries `items`, produced by `product-fdr` in the `producer`
    seat, with an agent file and loader for the producer and for each of `agents`, and an
    intelligence file for every provider. Returns the companion's path."""
    _codex_fixture(run)
    product = run.project("example-product", product_path)
    run.document(product, "fdr")
    companion = product / "docs" / "fdr_open_issues.md"
    companion.write_text(_items_text(items))
    declaration = _skill_declaration(run, "product-fdr", agent=producer, group="producer")
    for seat in (producer, *agents):
        run.agent_file(seat)
    for provider in _PROVIDERS:
        _intelligence(declaration.parent, provider, "claude-m-1")
    return companion


def _run_entries(stdout):
    """The per-run entries of a multi-run dry run, in the order printed: each opens with
    `Run <k> of <n>: seat <seat> — items <n>, <n>`, then a `Why:` line, then the provider
    command."""
    entries, current = [], None
    for line in stdout.splitlines():
        opened = re.match(r"Run (\d+) of (\d+): seat (\S+) — items (.+)$", line)
        if opened:
            current = {"index": int(opened[1]), "of": int(opened[2]), "seat": opened[3],
                       "items": opened[4].split(", "), "reason": "", "lines": []}
            entries.append(current)
        elif current is not None and line.startswith("  Why: "):
            current["reason"] = line[len("  Why: "):]
        elif current is not None:
            current["lines"].append(line)
    for entry in entries:
        entry["argv"] = _dry_run_argv("\n".join(entry["lines"]))
    return entries


def _agent_of(argv):
    return argv[argv.index("--agent") + 1] if "--agent" in argv else None


def _prompt_in(argv):
    """The prompt a dry-run command carries: the one argument holding the fixed task sentence."""
    return next(a for a in argv if "invoke the companion-self-answer skill" in a)


def _one_run_dry(run, *flags):
    result = run("example-product", "fdr", "--dry-run", *flags)
    assert result.returncode == 0, result.stderr
    assert "Run 1 of" not in result.stdout, result.stdout
    return result, _dry_run_argv(result.stdout)


# What the launcher printed for an untagged companion before this change — captured from the
# launcher at `main` (329a26a5b) on the fixture below: a producer `principal-pm`, a document
# and a companion holding two open items and no `Seat:` field. Only what varies between runs is
# a placeholder: the fixture root, the pin directory and its instance hash, and the session id.
# The provider command carries this repository's whole agent set as one `--agents` JSON value,
# which is not the launcher's to pin, so that value alone is compared by shape.
_MAIN_UNTAGGED_DRY_RUN_HEAD = (
    "Pin: <PIN> (inherited)\n"
    "Document:  <ROOT>/products/thing/docs/fdr.md\n"
    "Companion: present — <ROOT>/products/thing/docs/fdr_open_issues.md\n"
    "Intelligence: none — no producing skill derivable; provider default model\n"
    "Seat:      principal-pm (from <ROOT>/fixture_launchers/product-fdr/launcher.sh)\n"
    "          (no published telemetry endpoint at <ROOT>/no-instrument-endpoint — run "
    "uninstrumented)\n"
    "DRY RUN — would launch:\n"
    "  env CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 BASH_DEFAULT_TIMEOUT_MS=600000 "
    "BASH_MAX_TIMEOUT_MS=21600000 CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude --print "
    "--output-format stream-json --verbose --session-id <SESSION> --agent principal-pm "
    "--effort high --permission-mode auto --permission-prompts none 'invoke the "
    "companion-self-answer skill for the companion at "
    "<ROOT>/products/thing/docs/fdr_open_issues.md. Pass `--reasoning-effort \"high\"` to the "
    "builder; the launch already resolved this value.' --setting-sources user --plugin-dir "
    "<PIN>/instances/<HASH>/plugins/c989edf18246e9c8 --settings "
    "<PIN>/instances/<HASH>/settings-<DIGEST>.json"
)
