"""Contract tests for `skill/launcher.sh` — the one launcher for any skill carrying a `launcher.md`.

The launcher names no skill, so every fixture here writes its own `launcher.md` into a `tmp_path`
instance, and the suite pins what the launcher's header states: the fields, what an argument
name means, the refusals — of a call and of a declaration — before anything spawns, the fixed prompt
read off the spawned argv, and the shared telemetry and completion-watch tails. Two tests read a
real declaration — `skills/pm/.claude/skills/tobiishi-open/launcher.md`, the first skill to declare a
launch, `seed-pick`'s and `nemawashi-unpick`'s beside it,
`skills/scrum-master/.claude/skills/shukuba-retire/launcher.md` and
`skills/cpo/.claude/skills/project-finish-line/launcher.md` — so the files that ship are held to the same contract as the
fixtures. Every shipped **Reporter:** is also held to the registry and to what it reads.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance, and stubs for `claude`, the watcher, the notifier and `caffeinate`. The telemetry
helper (`core/tools/run_telemetry.sh`) is the real one; the package command it calls is a neutral
fixture installed under the case's own `HOME` (`install_telemetry_command`, shared with
`core/tools/tests/e2e/test_skill_launcher_telemetry.py`), because an isolated `HOME` cannot reach the
installed package. The real package is held to the helper's contract in `test_run_telemetry.py`.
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
from datetime import datetime
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from test_skill_launcher_telemetry import (
    COMMAND_VARIABLE,
    FIXTURE_COMMAND,
    FIXTURE_MODE_VARIABLE,
    fixture_calls,
    install_telemetry_command,
)
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)
from kensaiapp_launchers_conftest import CODEX_STUB

from test_skill_shared_helpers_1 import (
    _ABSENT_WAIT,
    _CORE_DIR,
    _DEVELOPMENT_IMPLEMENTATION_LAUNCHER_MD,
    _NEMAWASHI_UNPICK_LAUNCHER_MD,
    _PM_AGENT_MD,
    _REPO,
    _SCRUM_MASTER_AGENT_MD,
    _SEED_PICK_LAUNCHER_MD,
    _SHUKUBA_RETIRE_LAUNCHER_MD,
    _STATIONS_FROM_SEED_LAUNCHER_MD,
    _TOBIISHI_DROP_LAUNCHER_MD,
    _TOBIISHI_OPEN_LAUNCHER_MD,
    _dry_run_argv,
    _group_agent,
    _registered_reporter_names,
    run,
)
from test_skill_intelligence import (
    _nothing_spawned,
)



# --- the shipped declaration -----------------------------------------------------------------


def test_the_shipped_tobiishi_open_declaration_launches_under_pm_with_its_fixed_prompt(run):
    run.skill("tobiishi-open", _TOBIISHI_OPEN_LAUNCHER_MD.read_text())
    run.project("some-project")

    result = run("tobiishi-open", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[:4] == _PRINT_RUN_HEAD
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    assert _prompt_of(argv) == "invoke the tobiishi-open skill for the some-project project."
    assert argv[argv.index("--agent") + 1] == "pm"
    assert "--model" not in argv
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" not in argv


_IMPLEMENTATION_PROMPT = (
    "invoke the development-implementation skill for the some-project project, "
    "change key 2026-09-19_some-change."
)


def _implementation_run(run, *cli):
    (run.root / ".claude" / "agents" / "developer.md").write_text(
        "---\nname: developer\nmodel: sonnet\n---\n"
    )
    run.skill("development-implementation", _DEVELOPMENT_IMPLEMENTATION_LAUNCHER_MD.read_text())
    run.project("some-project")
    return run("development-implementation", "some-project", "2026-09-19_some-change", *cli)


def test_development_implementation_without_after_launches_todays_prompt(run):
    result = _implementation_run(run)

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == _IMPLEMENTATION_PROMPT


def test_development_implementation_with_after_scopes_the_batch(run):
    result = _implementation_run(run, "3")

    assert result.returncode == 0, result.stderr
    prompt = run.launched_prompt()
    assert prompt.startswith(_IMPLEMENTATION_PROMPT)
    # The launcher substitutes and does not compute, so the start is stated as `3+1`, not `4`.
    assert prompt[len(_IMPLEMENTATION_PROMPT):] == (
        " Tasks 1–3 are committed; start at task 3+1."
    )


def test_an_after_that_is_path_shaped_is_refused(run):
    result = _implementation_run(run, "a/b")

    assert result.returncode != 0
    assert "<after> 'a/b' looks like a path" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


_DEVELOPMENT_SPECS_DIR = (
    _REPO / "skills" / "product-owner" / ".claude" / "skills" / "development-specs"
)
_CHANGE_BLIND_REVIEW_DIR = (
    _REPO / "skills" / "product-owner" / ".claude" / "skills" / "change-blind-review"
)


def test_a_shipped_declaration_launches_on_its_intelligence(run):
    # The real declaration and the real intelligence file, placed where the shipped tree puts them,
    # launched for real: the model and the effort on the command are the file's, once each.
    agents = run.root / ".claude" / "agents"
    shutil.copy(_group_agent("product-owner"), agents / "product-owner.md")
    skill_dir = run.skill("development-specs", (_DEVELOPMENT_SPECS_DIR / "launcher.md").read_text(),
                          group="product-owner")
    (skill_dir / "intelligence").mkdir()
    shutil.copy(
        _DEVELOPMENT_SPECS_DIR / "intelligence" / "claude.md",
        skill_dir / "intelligence" / "claude.md",
    )
    run.project("some-project")

    result = run("development-specs", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv.count("--model") == 1 and argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert argv.count("--effort") == 1 and argv[argv.index("--effort") + 1] == "high"


def _place_shipped_spec_skill(run):
    """The real `development-specs` declaration under the shipped group, with its agent and a
    project, as the intelligence test above places it."""
    shutil.copy(_group_agent("product-owner"), run.root / ".claude" / "agents" / "product-owner.md")
    skill_dir = run.skill("development-specs", (_DEVELOPMENT_SPECS_DIR / "launcher.md").read_text(),
                          group="product-owner")
    (skill_dir / "intelligence").mkdir()
    shutil.copy(_DEVELOPMENT_SPECS_DIR / "intelligence" / "claude.md",
                skill_dir / "intelligence" / "claude.md")
    run.project("some-project")


def test_the_shipped_spec_launcher_accepts_a_key_and_names_it(run):
    _place_shipped_spec_skill(run)

    result = run("development-specs", "some-project", "2026-11-20_some-change")

    assert result.returncode == 0, result.stderr
    assert "2026-11-20_some-change" in run.launched_prompt()
    assert run.launched_prompt().startswith(
        "invoke the development-specs skill for the some-project project")


def test_the_shipped_spec_launcher_keyless_prompt_is_unchanged(run):
    _place_shipped_spec_skill(run)

    result = run("development-specs", "some-project")

    assert result.returncode == 0, result.stderr
    prompt = run.launched_prompt()
    assert prompt.startswith("invoke the development-specs skill for the some-project project.")
    assert "change key" not in prompt


def test_the_shipped_review_declaration_launches_on_the_spec_skills_intelligence(run):
    # The real declaration and the real intelligence file, placed as the test above places the
    # spec skill's: the review runs on the spec skill's model and effort, and names the key.
    shutil.copy(_group_agent("product-owner"), run.root / ".claude" / "agents" / "product-owner.md")
    skill_dir = run.skill("change-blind-review",
                          (_CHANGE_BLIND_REVIEW_DIR / "launcher.md").read_text(),
                          group="product-owner")
    (skill_dir / "intelligence").mkdir()
    shutil.copy(_CHANGE_BLIND_REVIEW_DIR / "intelligence" / "claude.md",
                skill_dir / "intelligence" / "claude.md")
    run.project("some-project")

    result = run("change-blind-review", "some-project", "2026-11-20_some-change")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "product-owner"
    assert argv.count("--model") == 1 and argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert argv.count("--effort") == 1 and argv[argv.index("--effort") + 1] == "high"
    assert "2026-11-20_some-change" in run.launched_prompt()


def test_the_shipped_seed_pick_declaration_launches_under_pm_with_its_fixed_prompt(run):
    run.skill("seed-pick", _SEED_PICK_LAUNCHER_MD.read_text())
    run.project("some-project")

    result = run("seed-pick", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[:4] == _PRINT_RUN_HEAD
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    assert _prompt_of(argv) == "invoke the seed-pick skill for the some-project project."
    assert argv[argv.index("--agent") + 1] == "pm"
    assert "--model" not in argv
    assert argv[argv.index("--permission-mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" not in argv


def test_the_shipped_stations_from_seed_declaration_without_a_review_launches_todays_prompt(run):
    run.skill("stations-from-seed", _STATIONS_FROM_SEED_LAUNCHER_MD.read_text(), group="pm")
    run.project("some-project")

    result = run("stations-from-seed", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == "invoke the stations-from-seed skill for the some-project project."
    assert argv[argv.index("--agent") + 1] == "pm"


def test_the_shipped_stations_from_seed_declaration_names_the_review_it_is_handed(run):
    run.skill("stations-from-seed", _STATIONS_FROM_SEED_LAUNCHER_MD.read_text(), group="pm")
    run.project("some-project")
    review = run.root / "a-seed_review.md"
    review.write_text("# Blind review\n")

    result = run("stations-from-seed", "some-project", str(review))

    assert result.returncode == 0, result.stderr
    assert _prompt_of(run.launched_argv()) == (
        "invoke the stations-from-seed skill for the some-project project, "
        f"folding the seed's blind review at {review}.")


def test_the_shipped_stations_from_seed_declaration_refuses_a_review_that_does_not_exist(run):
    run.skill("stations-from-seed", _STATIONS_FROM_SEED_LAUNCHER_MD.read_text(), group="pm")
    run.project("some-project")

    result = run("stations-from-seed", "some-project", str(run.root / "no-such_review.md"))

    assert result.returncode != 0
    assert "does not exist" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_the_shipped_nemawashi_unpick_declaration_quotes_the_reason_and_is_granted_its_group(run):
    run.skill("nemawashi-unpick", _NEMAWASHI_UNPICK_LAUNCHER_MD.read_text(), group="pm")
    run.project("some-project")

    result = run("nemawashi-unpick", "some-project", "the station waits on an upstream decision")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == (
        "invoke the nemawashi-unpick skill for the some-project project, with the reason "
        '"the station waits on an upstream decision" for its commit body and its report.'
    )
    assert argv[argv.index("--agent") + 1] == "pm"
    # The group is granted on the Codex path only, through --add-dir (Task 13's own new
    # test_claude_run_passes_no_group_add_dir_for_a_grouped_skill covers that directly); a Claude
    # run reaches it through the pin's plugin instead.
    assert str(run.root / "skills" / "pm") not in argv
    assert "--model" not in argv


def test_the_shipped_shukuba_retire_declaration_launches_under_scrum_master_granted_its_group(run):
    # The real declaration and the real agent file it names, placed where the shipped tree puts them:
    # the skill in the `scrum-master` group, so the run starts as the seat the skill's Posture gates
    # to, with the model left to the agent file. The group itself reaches a Claude run through the
    # pin's plugin, not `--add-dir` (Task 13) — Codex still gets `--add-dir`, covered elsewhere.
    shutil.copy(_SCRUM_MASTER_AGENT_MD, run.root / ".claude" / "agents" / "scrum-master.md")
    run.skill("shukuba-retire", _SHUKUBA_RETIRE_LAUNCHER_MD.read_text(), group="scrum-master")
    run.project("some-project")

    result = run("shukuba-retire", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == "invoke the shukuba-retire skill for the some-project project."
    assert argv[argv.index("--agent") + 1] == "scrum-master"
    assert str(run.root / "skills" / "scrum-master") not in argv
    assert "--model" not in argv


def test_the_shipped_tobiishi_drop_declaration_quotes_the_reason_under_pm_granted_its_group(run):
    shutil.copy(_PM_AGENT_MD, run.root / ".claude" / "agents" / "pm.md")
    run.skill("tobiishi-drop", _TOBIISHI_DROP_LAUNCHER_MD.read_text(), group="pm")
    run.project("some-project")

    result = run("tobiishi-drop", "some-project", "2026-09-19_some-change", "subject gone upstream")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == (
        "invoke the tobiishi-drop skill for the some-project project, change key "
        '2026-09-19_some-change, reason "subject gone upstream".'
    )
    assert argv[argv.index("--agent") + 1] == "pm"
    # The group reaches a Claude run through the pin's plugin, not `--add-dir` (Task 13).
    assert str(run.root / "skills" / "pm") not in argv
    assert "--model" not in argv


def _shipped_launcher_mds():
    # A seat's skill is linked into `.claude/skills/` from its group, so both globs find it.
    # Each declaration is counted once, at the file the link resolves to.
    found = [
        *_REPO.glob(".claude/skills/*/launcher.md"),
        *_REPO.glob("skills/*/.claude/skills/*/launcher.md"),
    ]
    return sorted({md.resolve() for md in found})


def _field(text, label):
    match = re.search(rf"^\*\*{label}:\*\*[ \t]*(\S+)", text, re.MULTILINE)
    return match.group(1) if match else None


def test_every_shipped_declaration_of_a_reporter_names_a_registered_one_and_what_it_reads():
    declared = [(md, _field(md.read_text(), "Reporter")) for md in _shipped_launcher_mds()]
    declared = [(md, reporter) for md, reporter in declared if reporter]
    assert len(declared) >= 8, declared
    for md, reporter in declared:
        assert reporter in _registered_reporter_names(), md
        if reporter != "generic":
            assert _field(md.read_text(), "Reads") in ("product", "project", "instance"), md


_FOLLOWED_PATH = re.compile(r"Follow\s+`([^`\s]+\.md)`")
_CORE_HEAD = "<CORE>/"


def _followed_prompts(skill_md):
    # The prompts a SKILL.md says to "Follow": a `<CORE>/prompts/<name>.md`, or a `prompts/` file
    # named from the SKILL.md's own folder (`prompts/plan.md`,
    # `../development-plan/prompts/plan.md`).
    # Only a path whose last folder is `prompts/` is a prompt; a followed reference or template may
    # quote another seat's actor.
    followed = []
    for named in sorted(set(_FOLLOWED_PATH.findall(skill_md.read_text()))):
        if Path(named).parent.name != "prompts":
            continue
        base = _CORE_DIR if named.startswith(_CORE_HEAD) else skill_md.parent
        followed.append((base / named.removeprefix(_CORE_HEAD)).resolve())
    return followed


def _named_actors(skill_md):
    # A skill's work can live in a prompt its SKILL.md says to "Follow" (`development-plan` does),
    # so the actor it names is read there too. A prompt a SKILL.md only mentions is another skill's
    # body, and the actor it names is not this one's.
    text = skill_md.read_text()
    for prompt in _followed_prompts(skill_md):
        text += "\n" + prompt.read_text()
    return set(re.findall(r"--actor[ \t]+[`\"]?([a-z][a-z-]*)", text))


def test_every_shipped_skill_commits_as_the_agent_its_declaration_launches():
    # An actor left for the run to guess is how a development-audit run committed as
    # `Role: Senior Engineer`: it tried `auditor`, the builder refused the unmapped token,
    # and it retried under another seat's. So these skills name it, and no skill
    # names one its declaration does not launch.
    naming = [
        md
        for md in _shipped_launcher_mds()
        if md.parent.name.startswith("development-") or md.parent.name in ("tobiishi-open", "nemawashi-drop")
    ]
    assert len(naming) == 10, naming
    for md in _shipped_launcher_mds():
        agent = _field(md.read_text(), "Agent")
        named = _named_actors(md.parent / "SKILL.md")
        assert named <= {agent}, (md, agent, named)
        if md in naming:
            assert named == {agent}, (md, agent, named)


def test_every_shipped_declaration_launches_an_agent_the_instance_holds():
    # The test above holds a declaration's agent and its skill's `--actor` to each other, so a
    # rename that misses both in one skill passes it. The launcher resolves the name to
    # its group file `skills/<agent>/.claude/agents/<agent>.md`; that file is what has to exist.
    declared = [(md, _field(md.read_text(), "Agent")) for md in _shipped_launcher_mds()]
    declared = [(md, agent) for md, agent in declared if agent]
    assert declared
    for md, agent in declared:
        assert _group_agent(agent).is_file(), (md, agent)


def test_every_seed_cut_commits_as_the_principal_pm():
    seed_cut_run = _REPO / "core" / "prompts" / "principal_pm_cut_seeds_run.md"
    assert _named_actors(seed_cut_run) == {"principal-pm"}


def test_test_driven_development_commits_as_the_developer():
    tdd = _REPO / "skills" / "developer" / ".claude" / "skills" / "test-driven-development" / "SKILL.md"
    assert _named_actors(tdd) == {"developer"}


def _skill_folder(root, name, skill_text, prompts=None):
    # A throwaway skill: a SKILL.md and, under `prompts/`, the files named in `prompts`.
    folder = root / name
    (folder / "prompts").mkdir(parents=True)
    (folder / "SKILL.md").write_text(skill_text)
    for prompt_name, prompt_text in (prompts or {}).items():
        (folder / "prompts" / prompt_name).write_text(prompt_text)
    return folder


def test_a_followed_prompt_named_in_its_own_folder_is_read(tmp_path):
    skill = _skill_folder(
        tmp_path,
        "plan-skill",
        "Follow `prompts/plan.md` from its first section.\n",
        {"plan.md": "commit with `--actor tech-lead`\n"},
    )

    assert _named_actors(skill / "SKILL.md") == {"tech-lead"}


def test_a_followed_prompt_named_in_a_sibling_skill_is_read(tmp_path):
    _skill_folder(tmp_path, "other", "", {"plan.md": "commit with `--actor tech-lead`\n"})
    skill = _skill_folder(
        tmp_path, "this", "Follow `../other/prompts/plan.md` from its first section.\n"
    )

    assert _named_actors(skill / "SKILL.md") == {"tech-lead"}


def test_a_followed_prompt_under_core_still_resolves_under_the_core_dir(tmp_path):
    skill = _skill_folder(
        tmp_path,
        "cutting-skill",
        "Follow `<CORE>/prompts/principal_pm_cut_seeds_run.md` from the top.\n",
    )

    assert _named_actors(skill / "SKILL.md") == {"principal-pm"}


def test_both_plan_skills_follow_exactly_the_moved_prompt():
    skills = _REPO / "skills" / "tech-lead" / ".claude" / "skills"
    moved = (skills / "development-plan" / "prompts" / "plan.md").resolve()

    for name in ("development-plan", "ad-hoc-plan"):
        assert _followed_prompts(skills / name / "SKILL.md") == [moved], name


def test_a_followed_reference_is_not_read(tmp_path):
    skill = _skill_folder(tmp_path, "reading-skill", "Follow `references/x.md` for the shape.\n")
    (skill / "references").mkdir()
    (skill / "references" / "x.md").write_text("commit with `--actor developer`\n")

    assert _named_actors(skill / "SKILL.md") == set()


def test_the_shipped_project_finish_line_declaration_is_watched_by_finish_line_reading_the_project(run):
    shutil.copy(_group_agent("cpo"), run.root / ".claude" / "agents" / "cpo.md")
    run.skill("project-finish-line", (_REPO / "skills" / "cpo" / ".claude" / "skills" / "project-finish-line" / "launcher.md").read_text())
    run.project("some-project")

    result = run("project-finish-line", "some-project")

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == "invoke the project-finish-line skill for the some-project project."
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "finish-line"
    assert argv[argv.index("--artifact-path") + 1] == str(run.root / "system" / "projects" / "some-project")



def test_the_shipped_shukuba_refine_declaration_is_watched_by_its_reporter_reading_the_project(run):
    shutil.copy(_group_agent("pm"), run.root / ".claude" / "agents" / "pm.md")
    run.skill("shukuba-refine",
              (_REPO / "skills" / "pm" / ".claude" / "skills" / "shukuba-refine" / "launcher.md").read_text())
    run.project("some-project")

    result = run("shukuba-refine", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "shukuba-refine"
    assert argv[argv.index("--artifact-path") + 1] == str(run.root / "system" / "projects" / "some-project")


def test_the_shipped_nemawashi_drop_declaration_says_the_kill_and_quotes_the_reason(run):
    shutil.copy(_group_agent("principal-pm"),
                run.root / ".claude" / "agents" / "principal-pm.md")
    declaration = _REPO / "skills" / "principal-pm" / ".claude" / "skills" / "nemawashi-drop" / "launcher.md"
    run.skill("nemawashi-drop", declaration.read_text(), group="principal-pm")
    run.project("some-project")

    result = run("nemawashi-drop", "some-project", "2026-08-01_old", "overtaken by the walk")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == (
        "invoke the nemawashi-drop skill for the some-project project, killing the seed "
        '2026-08-01_old, reason "overtaken by the walk".'
    )
    assert argv[argv.index("--agent") + 1] == "principal-pm"
    assert "--model" not in argv


def test_the_shipped_seeds_from_product_docs_declaration_cuts_the_projects_product(run):
    shutil.copy(_group_agent("principal-pm"),
                run.root / ".claude" / "agents" / "principal-pm.md")
    declaration = _REPO / "skills" / "principal-pm" / ".claude" / "skills" / "seeds-from-product-docs" / "launcher.md"
    run.skill("seeds-from-product-docs", declaration.read_text(), group="principal-pm")
    product = run.root / "external-product"
    product.mkdir()
    run.project("some-project", product_path=str(product))

    result = run("seeds-from-product-docs", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _prompt_of(argv) == "invoke the seeds-from-product-docs skill for the some-project project."
    assert argv[argv.index("--agent") + 1] == "principal-pm"
    assert "--effort" not in argv
    assert "--model" not in argv
    assert _granted_dirs(argv) == [str(product), str(run.pin_root)]


_PRODUCT_SDD_DIR = _REPO / "skills" / "cto" / ".claude" / "skills" / "product-sdd"
_PRODUCT_SDD_PROMPT = "invoke the product-sdd skill for the some-project project."
# What the skill's own text must never say (CP-397): a live seat session, or an authorship by three.
_LIVE_SEAT_TEXT = re.compile(
    r"sdd_(?:run|seat)|SendMessage|three seats|one run, three", re.IGNORECASE)


def _named_product_sdd_dirs():
    """Every directory named `product-sdd` under either skill root, the way the resolver matches."""
    return sorted(
        path
        for pattern in (".claude/skills/product-sdd", "skills/*/.claude/skills/product-sdd")
        for path in _REPO.glob(pattern)
    )


def test_product_sdd_resolves_only_in_the_cto_group():
    assert _named_product_sdd_dirs() == [_PRODUCT_SDD_DIR]
    for component in ("SKILL.md", "launcher.md", "stack.json", "intelligence"):
        assert (_PRODUCT_SDD_DIR / component).exists(), component
    resolved = subprocess.run(
        ["python3", str(_CORE_DIR / "tools" / "skill_path.py"), "product-sdd",
         "--root", str(_REPO)],
        capture_output=True, text=True,
    )
    assert resolved.returncode == 0, resolved.stderr
    assert resolved.stdout.strip() == str(_PRODUCT_SDD_DIR)


def test_the_shipped_product_sdd_declaration_launches_under_cto(run):
    shutil.copy(_group_agent("cto"), run.root / ".claude" / "agents" / "cto.md")
    run.skill("product-sdd", (_PRODUCT_SDD_DIR / "launcher.md").read_text(), group="cto")
    run.project("some-project")

    result = run("product-sdd", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "cto"
    assert _prompt_of(argv) == _PRODUCT_SDD_PROMPT


def test_the_shipped_product_sdd_dry_run_launches_nothing(run):
    shutil.copy(_group_agent("cto"), run.root / ".claude" / "agents" / "cto.md")
    run.skill("product-sdd", (_PRODUCT_SDD_DIR / "launcher.md").read_text(), group="cto")
    run.project("some-project")

    result = run("product-sdd", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert argv[argv.index("--agent") + 1] == "cto"
    assert _PRODUCT_SDD_PROMPT in argv
    _nothing_spawned(run)
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_product_sdd_stack_is_complete_and_has_no_live_seat_instructions():
    stack = json.loads((_PRODUCT_SDD_DIR / "stack.json").read_text())
    listed = stack["substance"]
    skill_md = "skills/cto/.claude/skills/product-sdd/SKILL.md"
    assert skill_md in listed
    assert "skills/cto/.claude/skills/product-sdd/prompts/rich.md" in listed
    for forbidden in ("sdd_conversation_conduct", "cpo_create_sdd", "cdo_create_sdd"):
        assert not any(forbidden in path for path in listed), forbidden
    for path in listed:
        assert (_REPO / path).is_file(), path
    own_text = [_PRODUCT_SDD_DIR / "SKILL.md", _PRODUCT_SDD_DIR / "launcher.md"]
    own_text += [_REPO / path for path in listed]
    for text_file in own_text:
        assert not _LIVE_SEAT_TEXT.search(text_file.read_text()), text_file


def test_live_seat_guard_rejects_each_retired_module_case_insensitively():
    """Both retired module file names are rejected whatever their case, and the other
    alternatives still match as before."""
    for text in ("SDD_RUN.PY", "SDD_SEAT.PY", "SendMessage", "three seats", "one run, three"):
        assert _LIVE_SEAT_TEXT.search(text), text
    assert not _LIVE_SEAT_TEXT.search("one run, one seat")


def test_product_sdd_commits_as_cto():
    skill_text = (_PRODUCT_SDD_DIR / "SKILL.md").read_text()
    assert "--actor cto --skill product-sdd" in skill_text
    assert _named_actors(_PRODUCT_SDD_DIR / "SKILL.md") == {"cto"}
    declaration = (_PRODUCT_SDD_DIR / "launcher.md").read_text()
    assert _field(declaration, "Agent") == "cto"
    assert _field(declaration, "Reporter") in _registered_reporter_names()
    assert _field(declaration, "Reads") == "product"
