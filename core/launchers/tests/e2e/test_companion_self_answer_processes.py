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
    _SCRIPT,
    run,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
    _intelligence,
    _skill_declaration,
)
from test_companion_self_answer_document_homes import (
    _launched_prompt,
    _project_home_companion,
)



# --- the launcher's launch, observed over the real helper (CP-685, CP-688, CP-759) -------------

_ANSWER_ARGV = ("tools", "prd", "--dry-run")


def _card_product(run):
    """The product the `tools` card names: the basename of the first path on its `**Product
    path:**` line — taken from the card the fixture wrote, never from what the launch printed."""
    card = run.root / "system" / "projects" / "tools" / "project.md"
    line = next(
        line for line in card.read_text().splitlines() if line.startswith("**Product path:**")
    )
    return os.path.basename(line.removeprefix("**Product path:**").split()[0])


def _answerable_companion(run, *, producer_model=None):
    """A companion for `tools`/`prd` whose producing skill declares its seat, with a Claude
    intelligence file naming `producer_model` at `high` when one is given and none otherwise."""
    _codex_fixture(run)
    product = run.project("tools")
    run.document(product, "prd")
    run.companion(product, "prd", skill="product-prd")
    declaration = _skill_declaration(run, "product-prd", agent="principal-pm", group="principal-pm")
    run.agent_file("principal-pm")
    if producer_model:
        _intelligence(declaration.parent, "claude", producer_model, "high")


@pytest.mark.parametrize("cap", [None, "250000"], ids=["cap-absent", "cap-250000"])
@pytest.mark.parametrize("endpoint", ["valid", "absent"])
def test_companion_self_answer_helper_observation_matches_case_inputs(
    run, tmp_path, endpoint, cap
):
    """CP-685, CP-688, CP-759: the launcher itself, run once over the real helper and the real
    package, prints the lines, exports the six variables and hands its run the settings its own
    inputs call for: the arm it runs under, the project and document it was given, the product
    the card names, and the provider, model and effort its producer's Claude intelligence names
    (claude-opus-5-5 at high)."""
    package = support.recorded_package(tmp_path / "package")
    _answerable_companion(run, producer_model="claude-opus-5-5")
    endpoint_file = tmp_path / "published-endpoint"
    cause = support.publish_endpoint(endpoint_file, endpoint)
    launcher = support.scratch_core(tmp_path / "scratch", _SCRIPT)
    helper = launcher.parents[2] / "tools" / "run_telemetry.sh"
    env = support.telemetry_environment(
        run.env, home=package.home, endpoint_file=endpoint_file, cap=cap, command=package.command
    )

    observation = support.run_launcher(
        launcher, _ANSWER_ARGV, cwd=tmp_path, env=env, observation_dir=tmp_path / "observed"
    )

    if endpoint == "valid":
        support.assert_instrumented_observation(
            observation,
            pairs=[
                ("arm", "companion-self-answer"),
                ("run_id", None),
                ("project", "tools"),
                ("product", _card_product(run)),
                ("document", "prd"),
                ("provider", "claude"),
                ("model", "claude-opus-5-5"),
                ("effort", "high"),
                ("source", "intelligence"),
            ],
            helper=helper,
            cap=cap,
        )
    else:
        assert observation.status == 0, observation.stderr
        assert Path(observation.helper_source).resolve() == helper.resolve()
        assert observation.telemetry_lines == [f"          ({cause} — run uninstrumented)"]
        support.assert_uninstrumented(observation, cap=cap)


@pytest.mark.parametrize("cap", [None, "250000"], ids=["cap-absent", "cap-250000"])
def test_companion_default_resolution_observation_matches_case_inputs(run, tmp_path, cap):
    """CP-685, CP-759: a producer that carries no intelligence folder keeps its defaults —
    provider claude, no model, effort high, source default — and the launch shows exactly those,
    with every other observable the case's inputs call for."""
    package = support.recorded_package(tmp_path / "package")
    _answerable_companion(run)
    endpoint_file = tmp_path / "published-endpoint"
    support.publish_endpoint(endpoint_file)
    launcher = support.scratch_core(tmp_path / "scratch", _SCRIPT)
    helper = launcher.parents[2] / "tools" / "run_telemetry.sh"
    env = support.telemetry_environment(
        run.env, home=package.home, endpoint_file=endpoint_file, cap=cap, command=package.command
    )

    observation = support.run_launcher(
        launcher, _ANSWER_ARGV, cwd=tmp_path, env=env, observation_dir=tmp_path / "observed"
    )

    support.assert_instrumented_observation(
        observation,
        pairs=[
            ("arm", "companion-self-answer"),
            ("run_id", None),
            ("project", "tools"),
            ("product", _card_product(run)),
            ("document", "prd"),
            ("provider", "claude"),
            ("effort", "high"),
            ("source", "default"),
        ],
        helper=helper,
        cap=cap,
    )


@pytest.mark.parametrize("combination", support.ORDINARY_COMBINATIONS)
def test_companion_ordinary_launch_discovers_source_host_setting(run, tmp_path, combination):
    """CP-692: a launch whose environment names no command is instrumented from its source host's
    setting, whether the launcher runs from a core or a pin of it, for the host or for an
    instance that binds that core."""
    package = support.recorded_package(tmp_path / "package")
    _answerable_companion(run, producer_model="claude-opus-5-5")
    endpoint_file = tmp_path / "published-endpoint"
    support.publish_endpoint(endpoint_file)
    launch = support.ordinary_launch(tmp_path, _SCRIPT, tmp_path, combination, package.command)
    env = support.telemetry_environment(run.env, home=package.home, endpoint_file=endpoint_file)

    observation = support.run_launcher(
        launch.launcher, _ANSWER_ARGV, cwd=launch.instance, env=env,
        observation_dir=tmp_path / "observed",
    )

    support.assert_ordinary_launch_is_instrumented(observation, environment=env)


@pytest.mark.parametrize("cap", [None, "250000"], ids=["cap-absent", "cap-250000"])
@pytest.mark.parametrize("kind", support.FAILURE_KINDS)
def test_companion_telemetry_failures_preserve_launch(run, tmp_path, kind, cap):
    """CP-687, CP-693, CP-694: whatever is wrong with the command or the endpoint, the launch is
    not failed by it — it prints the one cause on stdout and hands its run the cap alone."""
    _answerable_companion(run, producer_model="claude-opus-5-5")
    scenario = support.failure_scenario(
        kind, run.env, home=tmp_path / "failure-home", endpoint_file=tmp_path / "endpoint", cap=cap
    )
    host = tmp_path / "host"
    host.mkdir()
    launcher = support.scratch_core(host, _SCRIPT)
    if scenario.host_setting is not None:
        support.write_host_setting(host, scenario.host_setting)

    observation = support.run_launcher(
        launcher, _ANSWER_ARGV, cwd=tmp_path, env=scenario.environment,
        observation_dir=tmp_path / "observed",
    )

    support.assert_failure_scenario(observation, scenario, cap=cap)




def test_companion_self_answer_runs_no_python3(run, tmp_path):
    run.project("example-product")
    companion = _project_home_companion(run, "example-product", "finish_line", skill="project-finish-line")
    (companion.parent / "finish_line.md").write_text("# Finish line\n")
    run.skill_launcher("project-finish-line", agent="cpo")
    run.agent_file("cpo")
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("example-product", "FINISH_LINE")

    assert result.returncode == 0, result.stderr
    assert _prompt_of(run.launched_argv()) == _launched_prompt(companion)
    assert python3_calls_outside_uv(marker) == []
