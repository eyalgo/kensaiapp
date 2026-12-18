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

from test_companion_self_answer_shared_helpers_2 import (
    _agent_of,
    _one_run_dry,
    _seat_fixture,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
    _intelligence,
    _seat_run,
    _skill_declaration,
)
from test_companion_self_answer_shared_helpers_3 import (
    _dry_run_argv,
    run,
)

    # The instance root itself legitimately still appears (the companion path this run answers,
    # and the "instance root is:" sentence) — only the SKILL.md/<CORE> paths move into the pin.


# --- Task 2 — the seat is resolved per run, from the companion ---------------------------


def test_seat_is_read_from_the_producing_skills_own_launcher(run):
    """Companion found → header names a skill → that skill's own launcher's `--agent` value
    is passed through. Read, never mapped."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" in argv and argv[argv.index("--agent") + 1] == "principal-pm"
    assert "--model" not in argv


def test_seat_is_read_from_the_producing_skills_launcher_md(run):
    """A skill started through the skill launcher declares its seat in its own `launcher.md`, and
    has no launcher folder of its own to read one from."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    declaration = _skill_declaration(run, "product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert f"Seat:      principal-pm (from {declaration})" in result.stdout
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "principal-pm"


def test_a_satellite_reads_the_seat_from_the_hosts_launcher_md(run, tmp_path_factory):
    """A satellite holds no skills: the producing skill's `launcher.md` is read from the host."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.agent_file("principal-pm")
    host = tmp_path_factory.mktemp("host")
    test_support_instance_root.give_python(host)
    skill_dir = host / "skills" / "principal-pm" / ".claude" / "skills" / "product-fdr"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: product-fdr\n---\n")
    (skill_dir / "launcher.md").write_text(
        "**Agent:** principal-pm\n**Arguments:** <project>\n**Prompt:** invoke product-fdr for {project}.\n")
    run.env["LAUNCH_COMPANION_SELF_ANSWER_SKILLS_ROOT"] = str(host)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert f"Seat:      principal-pm (from {skill_dir / 'launcher.md'})" in result.stdout


def test_a_grouped_skills_launcher_md_is_found_too(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    _skill_declaration(run, "product-fdr", agent="principal-pm", group="principal-pm")
    run.agent_file("principal-pm")

    run("example-product", "fdr")

    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "principal-pm"


def test_the_launcher_md_wins_over_a_launcher_folder_of_the_same_name(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    _skill_declaration(run, "product-fdr", agent="principal-pm")
    run.skill_launcher("product-fdr", agent="cto")
    run.agent_file("principal-pm")
    run.agent_file("cto")

    run("example-product", "fdr")

    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "principal-pm"


def test_a_launcher_md_naming_no_agent_names_no_seat_and_the_run_takes_the_producers_model(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    _intelligence(_skill_declaration(run, "product-fdr").parent, "claude", "claude-m-1")

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert argv[argv.index("--model") + 1] == "claude-m-1"


def test_a_posture_free_agent_is_not_taken_as_the_seat(run):
    """A launcher may pass `--agent` for a tool grant with no posture behind it —
    one can be passed as `delegate`. The grep cannot tell that from a seat; the loader can. No
    loader, no seat: the run falls back exactly as it does when no seat is derivable."""
    product = run.project("example-product")
    run.document(product, "sdd")
    run.companion(product, "sdd", skill="product-sdd")
    run.skill_launcher("product-sdd", agent="delegate")
    run.agent_file("delegate", loader=False)

    result = run("example-product", "sdd", "--dry-run")

    assert result.returncode == 0
    assert "posture-free agent, not a seat" in result.stdout
    # A token check, not a substring one — the pin delivery's own --agents flag (Task 7)
    # contains "--agent" as a substring and would false-positive-fail a substring check.
    assert "--agent" not in shlex.split(result.stdout.split("DRY RUN", 1)[1])
    assert "--model" not in shlex.split(result.stdout.split("DRY RUN", 1)[1])


def test_the_seat_check_reads_the_global_loaders_in_the_core_it_runs_from(run):
    """No fixture loaders: the launcher runs from the session pin, whose `core/roles/loaders/`
    holds `content_manager_global.md`, so content-manager is a seat. A pin holds no `system/`, so a
    check reading the instance tree's `system/loaders/` beside the script found nothing there and
    took every seat for a posture-free agent."""
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_LOADERS_DIR")
    product = run.project("example-product")
    run.document(product, "CONTENT")
    run.companion(product, "CONTENT", skill="product-content")
    run.skill_launcher("product-content", agent="content-manager")
    run.agent_file("content-manager", loader=False)

    result = run("example-product", "CONTENT")

    assert result.returncode == 0, result.stderr
    assert "posture-free agent" not in result.stdout
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "content-manager"


def test_the_core_loaders_still_tell_a_posture_free_agent_from_a_seat(run):
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_LOADERS_DIR")
    product = run.project("example-product")
    run.document(product, "sdd")
    run.companion(product, "sdd", skill="product-sdd")
    run.skill_launcher("product-sdd", agent="delegate")
    run.agent_file("delegate", loader=False)

    result = run("example-product", "sdd", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "posture-free agent, not a seat" in result.stdout


def test_seat_is_found_via_the_prompt_literal_grep_when_the_folder_lacks_the_bare_name(run):
    """The skill's own Step 6 names a second resolution path for when the launcher folder does
    not carry the producing skill's bare name — the fixed prompt-literal grep."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="renamed-skill")
    run.skill_launcher(
        "renamed-skill", agent="renamed-seat",
        folder="launch-renamed-skill", prompt_skill="renamed-skill",
    )
    run.agent_file("renamed-seat")

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" in argv and argv[argv.index("--agent") + 1] == "renamed-seat"


def test_no_rerun_line_falls_back_to_a_bare_model_session(run):
    """A companion is live, but its header names no skill to re-run — never guessed, never
    grepped for a plausible one."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill=None)

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert "--model" not in argv


def test_no_companion_at_all_falls_back_to_a_bare_model_session(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    # no companion written

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert "--model" not in argv


def test_no_launcher_for_the_named_skill_falls_back_to_a_bare_model_session(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="nobody-launches-this")

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert "--model" not in argv


def test_a_seat_whose_agent_file_is_absent_falls_back_and_names_it_in_the_prompt(run):
    """`principal-architect` is the live case: files name it and `.claude/agents/` does not
    hold it. Never invent an agent name, and never halt."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="some-skill")
    run.skill_launcher("some-skill", agent="principal-architect")
    # deliberately no run.agent_file() call — the agent file does not exist

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert "--model" not in argv
    assert "principal-architect" in _prompt_of(argv)


def test_grouped_seat_with_loader_resolves_as_seat(run):
    _seat_run(run, "pm")
    run.agent_file("pm")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Seat:      pm (from " in result.stdout


def test_grouped_seat_without_loader_prints_posture_free_line(run):
    _seat_run(run, "delegate")
    run.agent_file("delegate", loader=False)

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Seat:      delegate named by " in result.stdout
    assert "is a posture-free agent, not a seat" in result.stdout


def test_agent_groups_default_to_the_skills_roots_groups(run):
    """With no override, the groups searched are `$SKILLS_ROOT/skills` — the host root's — so a
    seat is found where the shipped tree holds it."""
    del run.env["LAUNCH_COMPANION_SELF_ANSWER_AGENT_GROUPS_DIR"]
    _seat_run(run, "pm")
    agent = run.root / "skills" / "pm" / ".claude" / "agents" / "pm.md"
    agent.parent.mkdir(parents=True, exist_ok=True)
    agent.write_text("# pm\n")
    (run.loaders_dir / "pm_global.md").write_text("# pm loader\n")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Seat:      pm (from " in result.stdout


def test_item_seat_tag_matches_any_case_in_groups(run):
    _seat_fixture(run, [("1.1", "PM", False)], agents=("pm",))

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "pm"


def test_missing_group_agent_prints_cp46_line(run):
    _seat_run(run, "ghost")

    # A real launch, read off the stubbed `claude`: the report sentence carries an em dash, which
    # the dry run's `printf %q` splits under the fixture's locale.
    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    line = next(l for l in result.stdout.splitlines() if l.startswith("Seat:      ghost"))
    assert line == (
        "Seat:      ghost named by "
        + line.split("named by ", 1)[1].split(", but no agent file", 1)[0]
        + ", but no agent file for it in any group — falling back to a seatless session"
    )
    assert ".claude/agents/" not in line
    assert ("this run could not take the 'ghost' seat named by the companion's producing skill's "
            "launcher — no agent file exists for it") in _prompt_of(run.launched_argv())


@pytest.mark.parametrize("provider", ["codex", "gemini"])
def test_codex_prompt_names_group_file_for_seat(run, provider):
    _codex_fixture(run)
    _seat_run(run, "architect")
    run.agent_file("architect")

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    group_file = run.groups_dir / "architect" / ".claude" / "agents" / "architect.md"
    assert str(group_file) in _dry_run_argv(result.stdout)[-1]


def test_seat_grep_ignores_an_agent_mentioned_only_in_a_comment(run):
    """A comment reads `--agent` in prose without a real invocation line; the grep is anchored
    on the adjacent `--permission-mode` so it cannot be misread as a resolved seat."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="commented-skill")
    d = run.launchers_dir / "commented-skill"
    d.mkdir(parents=True)
    (d / "launcher.sh").write_text(
        "#!/usr/bin/env bash\n"
        "# WHY NO --agent: this skill has no seat of its own.\n"
        'prompt="invoke the commented-skill skill for the thing."\n'
        'set -- claude --bg "$prompt" --model opus --permission-mode auto\n'
    )

    result = run("example-product", "fdr")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert "--agent" not in argv
    assert "--model" not in argv
