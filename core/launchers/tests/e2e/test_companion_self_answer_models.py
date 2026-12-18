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
    _REPO,
    _dry_run_argv,
    run,
)
from test_companion_self_answer_shared_helpers_2 import (
    _FALLBACKS,
    _PROVIDERS,
    _UNDERIVABLE,
    _agent_of,
    _effort_levels,
    _items_text,
    _models,
    _producer,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
    _intelligence,
    _skill_declaration,
)



@pytest.mark.parametrize("provider", _PROVIDERS)
def test_the_run_takes_the_producers_model_on_every_provider(run, provider):
    _producer(run)

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _models(_dry_run_argv(result.stdout)) == ["claude-m-1"]


def test_a_real_launch_takes_the_producers_model(run):
    _producer(run)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert _models(run.launched_argv()) == ["claude-m-1"]


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_the_effort_is_high_whatever_the_producer_declares(run, provider):
    _producer(run, effort="low")

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _effort_levels(_dry_run_argv(result.stdout), provider) == ["high"]


@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_a_producer_folder_without_the_providers_file_is_refused_naming_the_path(run, mode):
    producer_dir = _producer(run, provider_files=("claude",))

    dry_run = ["--dry-run"] if mode == "--dry-run" else []
    result = run("example-product", "fdr", "--provider", "codex", *dry_run)

    assert result.returncode != 0
    assert str(producer_dir / "intelligence" / "codex.md") in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert not (run.root / "codex-argv.json").exists()


@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_a_malformed_producer_intelligence_file_is_refused_naming_it(run, mode):
    producer_dir = _producer(run, provider_files=())
    path = _intelligence(producer_dir, "claude", text="**Model:** two words\n")

    result = run("example-product", "fdr", *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode == 1  # CP-170: a malformed file is refused with exit status 1
    assert str(path) in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("provider", _PROVIDERS)
@pytest.mark.parametrize("setup", _UNDERIVABLE, ids=lambda f: f.__name__.lstrip("_"))
def test_an_underivable_producer_launches_with_no_model_at_effort_high(run, setup, provider):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    setup(run, product)

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert _models(argv) == []
    assert _effort_levels(argv, provider) == ["high"]
    for tier_model in ("opus", "gpt-5.6-sol", "gemini-3.1-pro-high"):
        assert tier_model not in argv


@pytest.mark.parametrize("provider", _PROVIDERS)
@pytest.mark.parametrize("setup", _FALLBACKS, ids=lambda f: f.__name__.lstrip("_"))
def test_no_run_is_ever_given_model_opus(run, setup, provider):
    """Every fallback case — no companion, no re-run line, a producer that resolves nowhere, a seat
    with no agent file, a producer with no intelligence folder — launches with no `--model` at all.
    The bare `--model opus` that used to stand in for a seatless run is gone, and so is the tier
    the agent-file read gave a seated one: no argument is `opus`, no `--model` or `--model-tier`
    is passed."""
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    setup(run, product)

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert "--model" not in argv
    assert "--model-tier" not in argv
    assert "opus" not in argv


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_a_producer_with_no_intelligence_folder_launches_with_no_model(run, provider):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    _skill_declaration(run, "product-fdr", agent="principal-pm", group="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert _models(argv) == []
    assert _effort_levels(argv, provider) == ["high"]


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_a_producer_that_has_only_a_launcher_folder_still_resolves_its_intelligence(run, provider):
    """A producer with a launcher folder and no launcher.md still resolves its intelligence from its
    own skill folder."""
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "sdd")
    run.companion(product, "sdd", skill="product-sdd")
    run.skill_launcher("product-sdd", agent="cpo")
    run.agent_file("cpo")
    sdd_dir = run.root / ".claude" / "skills" / "product-sdd"
    sdd_dir.mkdir(parents=True)
    (sdd_dir / "SKILL.md").write_text("---\nname: product-sdd\n---\n")
    _intelligence(sdd_dir, provider, "claude-m-sdd-1", "medium")

    result = run("example-product", "sdd", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert _models(argv) == ["claude-m-sdd-1"]
    assert _effort_levels(argv, provider) == ["high"]


def test_untagged_sdd_items_use_the_shipped_cto_declaration(run):
    """The shipped `product-sdd` declaration names `cto`, so an SDD companion whose open items carry
    no `Seat:` is answered in one run under that seat (CP-403)."""
    shutil.copy(_REPO / "skills" / "cto" / ".claude" / "skills" / "product-sdd" / "launcher.md",
                _skill_declaration(run, "product-sdd", group="cto"))
    product = run.project("example-product")
    run.document(product, "sdd")
    companion = product / "docs" / "sdd_open_issues.md"
    companion.write_text(
        _items_text([("1.1", None, False), ("1.2", None, False)])
        .replace("`fdr.md`", "`SDD.md`").replace("`product-fdr`", "`product-sdd`"))
    run.agent_file("cto")

    result = run("example-product", "sdd", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Run 1 of" not in result.stdout
    assert "Seat:      cto (from " in result.stdout
    assert _agent_of(_dry_run_argv(result.stdout)) == "cto"
    assert result.stdout.count("DRY RUN") == 1
