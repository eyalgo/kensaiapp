"""Contract tests for the `cold-read` launcher: report names and rounds, `--dry-run`, resolving and
validating the stack, its substance, and the three fixed prompts.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from test_cold_read_support import (
    _SCRIPT,
    _dry_run_blocks,
    _two_file_dry_run,
    run,
)


# --- output dir + report filenames ----------------------------------------------------


def test_report_filenames_are_indexed_ordered_and_lowercased(run):
    run.skill(
        "product-uxd",
        substance=[
            ".claude/skills/product-uxd/SKILL.md",
            "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
        ],
    )
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "01_skill.md" in result.stdout
    assert "02_rich.md" in result.stdout


def test_two_substance_files_sharing_a_basename_still_get_distinct_report_names(run):
    run.skill(
        "twofile",
        substance=[
            ".claude/skills/twofile/SKILL.md",
            "core/prompts/skill.md",
        ],
    )
    run.project("demo-product")
    result = run("twofile", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "01_skill.md" in result.stdout
    assert "02_skill.md" in result.stdout


def test_output_directory_is_derived_from_project_and_skill(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "system/projects/demo-product/docs/product-uxd-coldread" in result.stdout


# --- rounds: a re-read never writes over the round before it ------------------
#
# A cold-read is re-run after every fix pass, so the second run's reports and the first
# run's are different evidence about different text. Writing them to one path makes the
# comparison — did the fix land? — impossible to make, and destroys the prior round with
# no trace. Rounds are numbered folders, resolved from the HIGHEST that exists rather
# than the count: `auditrun/rounds.py` refuses to overwrite a round that already holds a
# report, and `launch-skill-evals` numbers from the highest existing iteration, both for
# this reason. A removed round must never let a new one collide with a real one.


def test_first_ever_read_writes_into_round_1(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "product-uxd-coldread/round-1/" in result.stdout


def test_a_second_read_writes_into_round_2_leaving_round_1_alone(run):
    run.skill("product-uxd")
    run.project("demo-product")
    round_1 = (run.root / "system/projects/demo-product/docs"
               / "product-uxd-coldread" / "round-1")
    round_1.mkdir(parents=True)
    (round_1 / "01_skill.md").write_text("# an earlier round's report\n")

    result = run("product-uxd", "--project", "demo-product", "--dry-run")

    assert result.returncode == 0
    assert "product-uxd-coldread/round-2/" in result.stdout
    assert "round-1/" not in result.stdout
    assert (round_1 / "01_skill.md").read_text() == "# an earlier round's report\n"


def test_the_next_round_comes_off_the_highest_not_the_count(run):
    """round-2 deleted by hand must not let this run reuse round-3's number."""
    run.skill("product-uxd")
    run.project("demo-product")
    coldread = (run.root / "system/projects/demo-product/docs"
                / "product-uxd-coldread")
    for n in (1, 3):
        (coldread / f"round-{n}").mkdir(parents=True)

    result = run("product-uxd", "--project", "demo-product", "--dry-run")

    assert result.returncode == 0
    assert "product-uxd-coldread/round-4/" in result.stdout


def test_a_non_numeric_round_folder_is_ignored_not_fatal(run):
    """An owner's own folder beside the rounds is not a round and must not break numbering."""
    run.skill("product-uxd")
    run.project("demo-product")
    coldread = (run.root / "system/projects/demo-product/docs"
                / "product-uxd-coldread")
    (coldread / "round-1").mkdir(parents=True)
    (coldread / "round-notes").mkdir()
    (coldread / "notes.md").write_text("# mine\n")

    result = run("product-uxd", "--project", "demo-product", "--dry-run")

    assert result.returncode == 0
    assert "product-uxd-coldread/round-2/" in result.stdout


def test_the_round_is_reported_before_anything_launches(run):
    """The round number is the one thing a caller cannot derive; say it in the header."""
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "round 1" in result.stdout


def test_project_path_escaping_the_instance_root_is_refused(run):
    outside = run.root.parent / "outside-project"
    outside.mkdir()
    (outside / "project.md").write_text("# outside\n\n**Product path:** .\n**Behave:** none — a test card\n")
    run.skill("product-uxd")
    project_dir = run.root / "system" / "projects" / "demo-product"
    project_dir.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(outside, project_dir)
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "outside" in result.stderr or "refus" in result.stderr


# --- --dry-run ---------------------------------------------------------------------


def test_dry_run_launches_nothing(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert run.claude_calls() == []
    assert run.watcher_calls() == []


def test_dry_run_prints_one_command_per_planned_run(run):
    run.skill(
        "product-uxd",
        substance=[
            ".claude/skills/product-uxd/SKILL.md",
            "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
        ],
    )
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    # two substance files -> two per-file readers + one seam reader = three claude commands
    assert result.stdout.count("claude --bg") == 3


def test_the_variable_is_no_force_and_the_command_is_unchanged(run):
    """cold-read reads no force: an exported provider neither changes the command nor refuses."""
    run.skill("product-uxd")
    run.project("demo-product")
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"

    result = run("product-uxd", "--project", "demo-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "claude --bg" in result.stdout


def test_dry_run_still_runs_every_guard(run):
    """A dry run that reports a command it would refuse to run is a dry run that lies —
    every guard above still runs under --dry-run."""
    result = run("--project", "demo-product", "--dry-run")
    assert result.returncode == 1
    assert run.claude_calls() == []


def test_starting_version_is_reported_but_never_launched(run):
    run.skill("product-uxd", version_lines={".claude/skills/product-uxd/SKILL.md": "9.9.9"})
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "9.9.9" in result.stdout
    assert "9.9.9" not in result.stdout.split("DRY RUN")[-1] if "DRY RUN" in result.stdout else True


def test_dry_run_prints_the_pin_line(run):
    # Task 17: pin_enter runs right after the CORE_DIR guard, ahead of everything else — the
    # fixture's own session-scoped pin (core/launchers/conftest.py) is what this launcher inherits.
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_no_literal_core_path_in_the_script():
    text = _SCRIPT.read_text()
    offenders = [
        line for line in text.splitlines()
        if "core/" in line and not line.strip().startswith("#")
    ]
    assert offenders == [], f"literal core/ path(s) outside comments: {offenders}"


# =====================================================================================
# The resolver: grouped layout, not-found, ambiguous
# =====================================================================================


def test_a_grouped_skill_resolves_and_its_readers_launch(run):
    run.grouped_skill("thing")
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("----- [") == 1


def test_grouped_fixture_builds_no_flat_path(run):
    run.grouped_skill("thing")
    assert not (run.root / ".claude" / "skills").exists()


def test_the_prompts_manifest_sentence_names_the_grouped_path(run):
    run.grouped_skill("thing")
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "skills/g/.claude/skills/thing/stack.json" in result.stdout
    # The bare flat form must never appear ON ITS OWN — only as a suffix of the grouped path
    # above, which legitimately contains it.
    assert "in .claude/skills/thing/stack.json" not in result.stdout


def test_the_no_manifest_die_message_shows_a_usable_grouped_example(run):
    run.grouped_skill("thing", manifest=False)
    run.project("demo-product")
    result = run("thing", "--project", "demo-product")
    assert result.returncode == 1
    assert "skills/g/.claude/skills/thing/SKILL.md" in result.stderr
    assert '".claude/skills/thing/SKILL.md"' not in result.stderr


def test_the_refusal_still_fires_appends_usage_and_no_longer_says_where_it_resolves(run):
    result = run("some/skill", "--project", "p")
    assert result.returncode == 1
    assert "path" in result.stderr
    assert "usage:" in result.stderr
    assert "resolves under" not in result.stderr


def test_unknown_skill_dies_naming_no_layout(run):
    run.project("demo-product")
    result = run("ghost-skill", "--project", "demo-product")
    assert result.returncode == 1
    assert "no skill at" in result.stderr
    assert str(run.root) in result.stderr           # the root searched
    assert "'ghost-skill'" in result.stderr           # the skill name
    assert ".claude/skills" not in result.stderr
    assert "skills/" not in result.stderr
    assert run.claude_calls() == []


def test_ambiguous_skill_dies_naming_both_matching_directories(run):
    d1 = run.bare_grouped_skill("thing", "g1")
    d2 = run.bare_grouped_skill("thing", "g2")
    run.project("demo-product")
    result = run("thing", "--project", "demo-product")
    assert result.returncode == 1
    assert str(d1) in result.stderr
    assert str(d2) in result.stderr
    assert run.claude_calls() == []


def test_ambiguous_message_differs_from_not_found_message(run):
    run.bare_grouped_skill("thing", "g1")
    run.bare_grouped_skill("thing", "g2")
    run.project("demo-product")
    ambiguous = run("thing", "--project", "demo-product")
    not_found = run("ghost-skill", "--project", "demo-product")
    assert ambiguous.stderr != not_found.stderr
    assert ambiguous.returncode == 1
    assert not_found.returncode == 1


def test_stderr_noise_on_a_clean_resolve_never_reaches_the_captured_path(run):
    """The resolver's own stderr is folded into the captured value today (2>&1), so any text a
    future resolver version prints on a successful exit would land INSIDE skill_dir. A stub
    resolver here — exit 0, a real directory on stdout, a line of noise on stderr — proves the
    fold does not happen: the launcher proceeds against the stdout path alone."""
    skill_dir = run.skill("thing")
    run.project("demo-product")
    stub = run.root / "stub_resolver.py"
    stub.write_text(
        "import sys\n"
        f"print({str(skill_dir)!r})\n"
        "print('resolver: a future warning', file=sys.stderr)\n"
    )
    run.env["LAUNCH_COLD_READ_RESOLVER"] = str(stub)
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "resolver: a future warning" not in result.stdout


# =====================================================================================
# Task 1 (CP-115, CP-116) — the stack is resolved and validated against the skills root
#
# The skills root is the directory above the running <CORE> — under a pin, the pin root; from a
# satellite, the host — never the instance root, and the two can differ. `run.skills_root(...)`
# points `LAUNCH_COLD_READ_SKILLS_ROOT` somewhere apart from `run.root` (the instance); with no
# call, the fixture's own default pins it to `run.root`, so every case above this section keeps
# its meaning unchanged.
# =====================================================================================


def test_a_skill_held_only_by_the_skills_root_resolves(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill("thing", root=skills_root)
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr


def test_a_skill_held_only_by_the_instance_is_not_found(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill("thing")   # built under `run.root` (the instance), not the skills root
    run.project("demo-product")
    result = run("thing", "--project", "demo-product")
    assert result.returncode == 1
    assert f"cold-read: no skill at {skills_root} (is 'thing' a real skill?)" in result.stderr


def test_a_substance_entry_only_the_skills_root_holds_passes(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill(
        "thing", root=skills_root,
        substance=[
            "skills/g/.claude/skills/thing/SKILL.md",
            "skills/g/.claude/skills/thing/second.md",
        ],
    )
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr


def test_a_substance_entry_only_the_instance_holds_is_refused(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    extra_rel = "skills/g/.claude/skills/thing/second.md"
    run.grouped_skill(
        "thing", root=skills_root,
        substance=["skills/g/.claude/skills/thing/SKILL.md", extra_rel],
    )
    (skills_root / extra_rel).unlink()   # the skills root does NOT hold this entry
    instance_copy = run.root / extra_rel
    instance_copy.parent.mkdir(parents=True, exist_ok=True)
    instance_copy.write_text('version: "1.0.0"\n\n# prompt\n')   # only the instance does
    run.project("demo-product")
    result = run("thing", "--project", "demo-product")
    assert result.returncode == 1
    assert "does not exist" in result.stderr


def test_a_skills_root_whose_path_carries_a_quote_still_validates(run):
    """CP-116 holds for any skills root, and the shell packet's toolchain rule — values cross to
    python3 as argv, never interpolated into its source — is what makes it hold here: a skills
    root (the pin's or a host's) is a path the launcher did not choose, and one carrying a `'`
    must reach `load_stack` as data, not as Python syntax."""
    skills_root = run.root / "it's elsewhere"
    skills_root.mkdir()
    run.skills_root(skills_root)
    run.grouped_skill("thing", root=skills_root)
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert f"{skills_root}/skills/g/.claude/skills/thing/SKILL.md" in result.stdout


def test_the_default_skills_root_is_the_inherited_pin(run, _session_pin):
    """With `LAUNCH_COLD_READ_SKILLS_ROOT` unset, the default is `${CORE_DIR%/core}` — the
    pin `core/launchers/conftest.py`'s own session fixture already inherited (Task 17). The
    instance (`tmp_path`) holds no `product-uxd` at all, so only the inherited pin's own copy
    (a real skill in this worktree, under `skills/cdo/.claude/skills/product-uxd`) can have
    resolved it."""
    run.default_skills_root()
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    # CP-115 says the pin root, not merely "not the instance": the subject each reader is handed
    # is the inherited pin's own copy, never the live worktree's.
    pin_root = _session_pin.root
    assert f"{pin_root}/skills/cdo/.claude/skills/product-uxd/SKILL.md" in result.stdout
    assert f"{pin_root}/skills/cdo/.claude/skills/product-uxd/prompts/rich.md" in result.stdout


# =====================================================================================
# Task 2 (CP-117, CP-118, CP-119) — the substance is named and read against the skills root
#
# `skill_rel`, the version read, each per-file subject and the seam subject set derive from
# `SKILLS_ROOT` now, not `INSTANCE_ROOT` — the report paths, the project/station/round derivation
# and the commit's `--repo` stay on `INSTANCE_ROOT` (Task 1's section above already proved
# resolution + validation; this section proves naming + reading).
# =====================================================================================


def _skills_root_two_file_dry_run(run, skill="thing", group="g"):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill(
        skill, group=group, root=skills_root,
        substance=[
            f"skills/{group}/.claude/skills/{skill}/SKILL.md",
            f"skills/{group}/.claude/skills/{skill}/second.md",
        ],
    )
    run.project("demo-product")
    result = run(skill, "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    return skills_root, result, _dry_run_blocks(result.stdout)


def test_each_subject_is_the_skills_roots_copy(run):
    skills_root, _, blocks = _skills_root_two_file_dry_run(run)
    assert f"{skills_root}/skills/g/.claude/skills/thing/SKILL.md" in blocks[0]
    assert f"{skills_root}/skills/g/.claude/skills/thing/second.md" in blocks[1]


def test_the_seam_set_is_the_skills_roots_copies(run):
    skills_root, _, blocks = _skills_root_two_file_dry_run(run)
    seam_block = blocks[-1]
    assert f"{skills_root}/skills/g/.claude/skills/thing/SKILL.md" in seam_block
    assert f"{skills_root}/skills/g/.claude/skills/thing/second.md" in seam_block


def test_the_starting_version_is_read_from_the_skills_root(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill(
        "thing", root=skills_root,
        version_lines={"skills/g/.claude/skills/thing/SKILL.md": "9.9.9"},
    )
    # A differently-versioned copy sits at the same repo-relative path under the instance —
    # never resolved (the resolver's --root is SKILLS_ROOT), so its version must never surface.
    instance_copy = run.root / "skills" / "g" / ".claude" / "skills" / "thing" / "SKILL.md"
    instance_copy.parent.mkdir(parents=True, exist_ok=True)
    instance_copy.write_text('---\nname: thing\nmetadata:\n  version: "1.0.0"\n---\n# skill\n')
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "9.9.9" in result.stdout
    assert "1.0.0" not in result.stdout


def test_the_manifest_sentence_names_the_skill_relative_to_the_skills_root(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill("thing", root=skills_root)
    run.project("demo-product")
    result = run("thing", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "in skills/g/.claude/skills/thing/stack.json" in result.stdout
    assert f"in {skills_root}" not in result.stdout


def test_the_no_manifest_example_names_the_skill_relative_to_the_skills_root(run):
    skills_root = run.other_root()
    run.skills_root(skills_root)
    run.grouped_skill("thing", root=skills_root, manifest=False)
    run.project("demo-product")
    result = run("thing", "--project", "demo-product")
    assert result.returncode == 1
    assert '"skills/g/.claude/skills/thing/SKILL.md"' in result.stderr
    assert f'"{skills_root}/skills/g/.claude/skills/thing/SKILL.md"' not in result.stderr


def test_reports_and_commit_stay_in_the_instance(run):
    skills_root, _, blocks = _skills_root_two_file_dry_run(run)
    round_dir = "system/projects/demo-product/docs/thing-coldread/round-1"
    for block in blocks:
        assert f"{run.root}/{round_dir}/" in block
        assert f"{skills_root}/{round_dir}/" not in block
        repo_values = re.findall(r'--repo "([^"]*)"', block)
        assert repo_values, "every prompt's commit instruction must interpolate --repo"
        for value in repo_values:
            assert Path(value).resolve() == run.root.resolve()


def test_two_entry_manifest_yields_three_runs_no_seam_at_one_entry(run):
    _, blocks = _two_file_dry_run(run)
    assert len(blocks) == 3

    run.skill("single", substance=[".claude/skills/single/SKILL.md"])
    run.project("solo-project", stations=["2026-08-01_a-station.md"])
    result = run("single", "--project", "solo-project", "--dry-run")
    assert result.returncode == 0
    assert len(_dry_run_blocks(result.stdout)) == 1
    assert "seam" not in result.stdout.lower()


def test_three_entry_manifest_yields_four_runs(run):
    run.skill(
        "threefile",
        substance=[
            ".claude/skills/threefile/SKILL.md",
            "core/prompts/a.md",
            "core/prompts/b.md",
        ],
    )
    run.project("demo-product")
    result = run("threefile", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert len(_dry_run_blocks(result.stdout)) == 4


def test_every_command_has_the_fixed_flags_and_no_model_or_allowed_tools(run):
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "claude --bg" in block
        assert "--agent kensaiapp-auditor" in block
        assert "--permission-mode auto" in block
        assert "--model" not in block
        assert "--allowedTools" not in block
        assert "--print" not in block and " -p " not in block


def test_per_file_prompt_names_its_own_file_and_no_other(run):
    _, blocks = _two_file_dry_run(run)
    skill_block, prompt_block = blocks[0], blocks[1]
    assert ".claude/skills/product-uxd/SKILL.md" in skill_block
    assert "skills/cdo/.claude/skills/product-uxd/prompts/rich.md" not in skill_block
    assert "skills/cdo/.claude/skills/product-uxd/prompts/rich.md" in prompt_block
    # the whole block, not a prefix of it: "hand it the skill, and only the skill" is not a rule
    # that stops applying below the commit instruction
    assert ".claude/skills/product-uxd/SKILL.md" not in prompt_block


def test_every_prompt_draws_the_reading_scope_line_in_all_parts(run):
    """The five-part reading-scope line, in the PER-FILE readers' own terms (one file under
    judgment, evidence-reading allowed, no other subject/ruler, counterpart closed, no sibling
    comparison) plus the resolution-table ask. The seam reader draws its own, differently-worded
    version of the no-subject and no-sibling-comparison parts (its whole subject is the relationship
    between files, so "under judgment" and "counterpart closed" do not apply to it as written) —
    covered separately by test_seam_prompts_counterpart_clause_is_inverted_not_copied."""
    _, blocks = _two_file_dry_run(run)
    for block in blocks[:2]:   # the two per-file readers; blocks[2] is the seam reader
        assert "under judgment" in block
        assert "name the owner" in block.lower()
        assert "not treat it as the ruler" in block or "not a subject" in block
        assert "sibling comparison" in block
        assert "resolution table" in block


def test_seam_prompts_counterpart_clause_is_inverted_not_copied(run):
    _, blocks = _two_file_dry_run(run)
    seam_block = blocks[2]
    per_file_block = blocks[0]
    assert "not read for content at all" in per_file_block
    assert "not read for content at all" not in seam_block
    assert "sibling comparison" in seam_block
    assert "not a subject" in seam_block or "not treat either file as a subject" in seam_block


def test_seam_prompt_names_every_substance_file(run):
    run.skill(
        "threefile",
        substance=[
            ".claude/skills/threefile/SKILL.md",
            "core/prompts/a.md",
            "core/prompts/b.md",
        ],
    )
    run.project("demo-product")
    result = run("threefile", "--project", "demo-product", "--dry-run")
    blocks = _dry_run_blocks(result.stdout)
    seam_block = blocks[-1]
    assert ".claude/skills/threefile/SKILL.md" in seam_block
    assert "core/prompts/a.md" in seam_block
    assert "core/prompts/b.md" in seam_block


def test_seam_prompt_is_a_different_instruction_set_not_a_superset(run):
    _, blocks = _two_file_dry_run(run)
    seam_block = blocks[2]
    assert "does not need BOTH files" in seam_block or "does NOT need BOTH files" in seam_block
    per_file_prompt = blocks[0].split("claude --bg", 1)[1]
    seam_prompt = seam_block.split("claude --bg", 1)[1]
    assert per_file_prompt != seam_prompt
    assert per_file_prompt not in seam_prompt
    assert seam_prompt not in per_file_prompt


def test_no_prompt_asks_for_a_fix(run):
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "do not fix" in block.lower()
        for word in ("kaizen-fix-author", "kaizen-fixer"):
            assert word not in block
        # none of these appear as an instruction verb directed at the reader
        assert "please fix" not in block.lower()
        assert "repair the" not in block.lower()


def test_no_prompt_restates_the_lens_grammar(run):
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "BREAK" not in block
        assert "DEGRADE" not in block
        assert "skill-general" not in block
        assert "change-local" not in block


def test_each_prompt_names_only_its_own_report_path(run):
    _, blocks = _two_file_dry_run(run)
    round_dir = "system/projects/demo-product/docs/product-uxd-coldread/round-1"
    targets = [
        f"{round_dir}/01_skill.md",
        f"{round_dir}/02_rich.md",
        f"{round_dir}/seam.md",
    ]
    assert len(set(targets)) == len(targets)   # pairwise distinct
    for i, block in enumerate(blocks):
        assert targets[i] in block
        for j, other in enumerate(targets):
            if j != i:
                assert other not in block, f"block {i} names report path {j}"


def test_commit_instruction_is_complete_and_correct(run):
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "commit_builder.py" in block
        assert 'tools/locked_python.sh" "' in block
        assert block.index("locked_python.sh") < block.index("commit_builder.py")
        assert "python3" not in block
        assert '--repo "' in block
        assert "--add " in block
        assert "--actor kensaiapp-auditor" in block
        assert "--directional" in block
        assert "Shukuba: 2026-08-01_uxd-prompt-and-skill" in block
        assert "progress:" in block
        assert "--skill" not in block


def test_retry_rule_is_present_bounded_and_names_the_waiver(run):
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "5" in block and "retry" in block.lower()
        assert "different number of seconds" in block
        assert "--take-index" in block
        assert "do not pass it" in block.lower() or "never" in block.lower()


def test_only_validated_values_are_interpolated(run):
    """Each interpolated slot — substance path, report path, instance root, station slug — carries
    exactly the value the launcher derived from disk, and nothing else does."""
    _, blocks = _two_file_dry_run(run)
    expected_substance = [
        ".claude/skills/product-uxd/SKILL.md",
        "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
    ]
    for i, block in enumerate(blocks[:2]):
        assert f"{run.root}/{expected_substance[i]}" in block   # absolute, root-anchored
        assert (
            f"{run.root}/system/projects/demo-product/docs/product-uxd-coldread/"
            in block
        )
    for block in blocks:
        repo_values = re.findall(r'--repo "([^"]*)"', block)
        assert repo_values, "every prompt's commit instruction must interpolate --repo"
        for value in repo_values:
            assert Path(value).is_absolute()
            assert Path(value).resolve() == run.root.resolve()
        # the station slug is the one the station FILE on disk yields, not anything the caller typed
        assert "Shukuba: 2026-08-01_uxd-prompt-and-skill —" in block
