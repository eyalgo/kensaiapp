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
    _dry_run_argv,
    _telemetry_command,
    run,
)
from test_companion_self_answer_shared_helpers_2 import (
    _PROVIDERS,
    _UNDERIVABLE,
    _effort_levels,
    _models,
    _producer,
    _producer_with_no_intelligence_folder,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
)
from test_companion_self_answer_document_homes import (
    _project_home_companion,
)



# --- the run's provenance (CP-218, CP-219, CP-225, CP-226, CP-227, CP-229, CP-230) ------------


def test_the_run_telemetry_call_carries_the_four_provenance_keys():
    support.assert_run_telemetry_call_carries_provenance(_SCRIPT)


def _stamped_dry_run(run, *flags):
    """A dry run with a runnable telemetry command and a published endpoint, so `run_telemetry`
    prints what it stamps."""
    endpoint_file = run.root / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    _telemetry_command(run)
    result = run("example-product", "fdr", *flags, "--dry-run")
    assert result.returncode == 0, result.stderr
    return result


def test_a_producer_with_a_claude_file_stamps_its_model_effort_high_and_source_intelligence(run):
    """The run goes at the producer's model and at `high` — the file's own effort, `low` here, is
    discarded (CP-225) — and the stamp carries exactly the pair the run is handed (CP-218)."""
    producer_dir = _producer(run, provider_files=("claude",), effort="low")

    result = _stamped_dry_run(run)

    assert_provenance_stamped(
        result.stdout, provider="claude", model="claude-m-1", effort="high", source="intelligence"
    )
    argv = _dry_run_argv(result.stdout)
    assert _models(argv) == ["claude-m-1"]
    assert _effort_levels(argv, "claude") == ["high"]
    assert f"Intelligence: {producer_dir}/intelligence/claude.md" in result.stdout


def test_a_producer_with_no_intelligence_folder_stamps_effort_high_source_default_and_no_model(
    run,
):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    _producer_with_no_intelligence_folder(run, product)

    result = _stamped_dry_run(run)

    assert_provenance_stamped(result.stdout, provider="claude", effort="high", source="default")
    argv = _dry_run_argv(result.stdout)
    assert "--model" not in argv
    assert _effort_levels(argv, "claude") == ["high"]
    assert (
        "Intelligence: none — product-fdr has no intelligence/ folder; provider default model"
        in result.stdout
    )


@pytest.mark.parametrize("setup", _UNDERIVABLE, ids=lambda f: f.__name__.lstrip("_"))
def test_no_derivable_producer_stamps_the_same_as_no_folder(run, setup):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    setup(run, product)

    result = _stamped_dry_run(run)

    assert_provenance_stamped(result.stdout, provider="claude", effort="high", source="default")
    assert "--model" not in _dry_run_argv(result.stdout)
    assert "Intelligence: none — no producing skill derivable; provider default model" in (
        result.stdout
    )


def test_the_project_document_and_product_pairs_are_still_stamped_beside_the_new_keys(run):
    """CP-227: the pairs stamped before this change keep their values and their order, and the
    provenance pairs follow them."""
    _producer(run, provider_files=("claude",))

    result = _stamped_dry_run(run)

    pairs = dict(telemetry_pairs(result.stdout))
    assert (pairs["project"], pairs["product"], pairs["document"]) == ("example-product", "thing", "fdr")
    assert_provenance_stamped(
        result.stdout,
        provider="claude",
        model="claude-m-1",
        effort="high",
        source="intelligence",
        after=("project", "product", "document"),
    )


def test_a_producer_whose_intelligence_folder_lacks_the_providers_file_is_refused_before_any_spawn(
    run,
):
    """The refusal is the reader's own words, byte for byte behind the launcher's prefix, and it
    comes before the run is tagged or spawned — nothing is stamped and nothing launches."""
    producer_dir = _producer(run, provider_files=("codex",))
    endpoint_file = run.root / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    reader = subprocess.run(
        ["python3", str(_CORE_DIR / "tools" / "intelligence.py"),
         "--skill-dir", str(producer_dir), "--provider", "claude"],
        capture_output=True, text=True,
    )
    assert reader.returncode == 4, reader.stderr

    result = run("example-product", "fdr")

    assert result.returncode == 1
    assert result.stderr == f"companion-self-answer: {reader.stderr}"
    assert "Telemetry:" not in result.stdout
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_the_effort_handed_and_the_effort_stamped_are_the_same_value_on_every_provider(
    run, provider
):
    """One variable feeds all three provider branches and the stamp (CP-218), and the provider
    stamped is the one the run goes through (CP-219)."""
    _producer(run, effort="low")

    result = _stamped_dry_run(run, "--provider", provider)

    stamped = dict(telemetry_pairs(result.stdout))
    assert stamped["provider"] == provider
    assert _effort_levels(_dry_run_argv(result.stdout), provider) == [stamped["effort"]] == ["high"]


def test_a_provider_taken_from_the_environment_is_the_provider_stamped(run):
    """`--provider` is absent, so the run goes through `KENSAIAPP_AGENT_PROVIDER` — and that is
    the provider the stamp names, with that provider's own file (CP-219)."""
    _producer(run, provider_files=("codex",))
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"

    result = _stamped_dry_run(run)

    assert_provenance_stamped(
        result.stdout, provider="codex", model="claude-m-1", effort="high", source="intelligence"
    )


def test_a_launch_records_its_run_and_watcher_for_the_engine_that_named_a_file(run):
    run.project("example-product")
    companion = _project_home_companion(run, "example-product", "finish_line", skill="project-finish-line")
    (companion.parent / "finish_line.md").write_text("# Finish line\n")
    run.skill_launcher("project-finish-line", agent="cpo")
    run.agent_file("cpo")
    identity = run.root / "launch.identity.json"
    run.env["DETACHED_RUN_IDENTITY_FILE"] = str(identity)

    result = run("example-product", "FINISH_LINE")

    assert result.returncode == 0, result.stderr
    assert_launch_recorded_its_identity(result.stdout, identity)
