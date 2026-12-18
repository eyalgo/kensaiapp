"""Contract tests for the `cold-read` launcher: its argument surface: usage, the skill argument,
the manifest and the station slug.

Contract tests for the `cold-read` launcher (`<CORE>/launchers/cold-read/launcher.sh`).

One command opens the blind cold reads over a skill's producing stack, then stops: N+1 concurrent
`kensaiapp-auditor` runs (one per substance file in the skill's `stack.json`, plus one seam reader
when there is more than one file), each writing and committing its own report. No fixing, no loop —
see `docs/proposals/cold-read-launcher/ad_hoc_plan.md` for the full design.

Sections mirror the plan's tasks:
  - Task 1 — argument surface, derivations, guards, `--dry-run`
  - Task 2 — the three fixed prompts (per-file scope adaptation, seam narrowness, commit + retry)
  - Task 3 — launch, per-reader watchers, `--keep-awake`
  - Task 4 — the concurrent-commit hazard, proven against the real `commit_builder.py`

Isolation, as in the sibling launcher suites: the real script runs with `tmp_path` as its
cwd (the launcher resolves that as `$PWD`, its instance root). A fake `claude` on `PATH` records the
argv of EACH invocation to its own file (the launcher fires N+1 sequential `claude --bg` calls, so a
single overwrite-log like the single-command launchers use would lose all but the last); the watcher
and notifier are stubbed via `LAUNCH_COLD_READ_WATCHER` / `LAUNCH_COLD_READ_NOTIFIER`, except the one
default-path test which unsets the watcher override on purpose. Task 4's tests need no launcher at
all — they invoke the real `commit_builder.py` against a throwaway git repo.
"""

from __future__ import annotations

import json

from test_cold_read_support import (
    run,
)


# =====================================================================================
# Task 1 — the launcher's argument surface, derivations and guards
# =====================================================================================


def test_no_skill_arg_dies_with_usage(run):
    result = run()
    assert result.returncode == 1
    assert "usage:" in result.stderr and "<skill>" in result.stderr and "--project" in result.stderr
    assert run.claude_calls() == []


def test_missing_project_flag_dies_with_usage(run):
    run.skill("product-uxd")
    result = run("product-uxd")
    assert result.returncode == 1
    assert "usage:" in result.stderr
    assert run.claude_calls() == []


def test_project_flag_with_no_value_dies(run):
    run.skill("product-uxd")
    result = run("product-uxd", "--project")
    assert result.returncode == 1
    assert "usage:" in result.stderr


def test_skill_argument_containing_slash_is_refused_as_a_path(run):
    result = run("some/skill", "--project", "p")
    assert result.returncode == 1
    assert "path" in result.stderr
    assert run.claude_calls() == []


def test_skill_argument_starting_with_dot_is_refused_as_a_path(run):
    result = run(".hidden", "--project", "p")
    assert result.returncode == 1
    assert "path" in result.stderr


def test_unknown_flag_is_refused_not_ignored(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dryrun")
    assert result.returncode == 1
    assert "--dryrun" in result.stderr
    assert run.claude_calls() == []


def test_unknown_second_positional_is_refused(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "extra-positional", "--project", "demo-product")
    assert result.returncode == 1
    assert "extra-positional" in result.stderr


def _assert_refused_before_any_run(run, result, *said):
    assert result.returncode != 0
    for text in said:
        assert text in result.stderr
    assert "DRY RUN — would launch" not in result.stdout
    assert run.claude_calls() == []


def test_empty_instance_root_is_refused(run):
    run.skill("product-uxd")
    result = run("--instance-root", "", "product-uxd", "--project", "no-card-here", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "cold-read: the directory after --instance-root is empty"
    )


def test_empty_argument_before_the_skill_is_refused(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("", "product-uxd", "--project", "demo-product", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "cold-read: unknown argument: '' — the argument is empty"
    )


def test_late_instance_root_is_refused_naming_it(run):
    run.skill("product-uxd")
    run.project("demo-product")
    result = run(
        "product-uxd", "--project", "demo-product", "--dry-run", "--instance-root", str(run.root)
    )
    _assert_refused_before_any_run(run, result, "unknown argument: --instance-root")


def test_instance_root_with_no_dir_is_refused(run):
    result = run("--instance-root")
    _assert_refused_before_any_run(run, result)
    assert result.stderr.strip()


def test_empty_instance_root_is_answered_by_the_start_checks_when_they_stop(run):
    run.skill("product-uxd")
    card = run.project("demo-product") / "project.md"
    card.write_text("# demo-product\n\n**Product path:** .\n")
    result = run("--instance-root", "", "product-uxd", "--project", "demo-product", "--dry-run")
    _assert_refused_before_any_run(run, result, "has not made its Behave call")
    assert "after --instance-root is empty" not in result.stderr


def test_usage_line_shows_instance_root_only_first(run):
    result = run()
    (usage,) = [line for line in result.stderr.splitlines() if "usage:" in line]
    assert usage.endswith(
        "usage: <CORE>/launchers/cold-read/launcher.sh [--instance-root <dir>] <skill> "
        "--project <project> [--dry-run] [--keep-awake]"
    )


def test_missing_skill_dies_before_launching(run):
    run.project("demo-product")
    result = run("ghost-skill", "--project", "demo-product")
    assert result.returncode == 1
    assert "ghost-skill" in result.stderr
    assert run.claude_calls() == []


def test_missing_manifest_names_the_one_entry_fix(run):
    run.skill("product-uxd", manifest=False)
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "stack.json" in result.stderr
    assert "one-entry manifest" in result.stderr
    assert run.claude_calls() == []


def test_malformed_manifest_fails_loudly_with_manifest_pys_own_message(run):
    skill_dir = run.skill("product-uxd")
    (skill_dir / "stack.json").write_text(json.dumps({"version": 2, "substance": ["x"]}))
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "version" in result.stderr
    assert run.claude_calls() == []


def test_manifest_with_empty_substance_array_fails(run):
    skill_dir = run.skill("product-uxd")
    (skill_dir / "stack.json").write_text(json.dumps({"version": 1, "substance": []}))
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "substance" in result.stderr


def test_manifest_naming_an_absolute_path_fails(run):
    skill_dir = run.skill("product-uxd")
    (skill_dir / "stack.json").write_text(
        json.dumps({"version": 1, "substance": ["/etc/passwd"]})
    )
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "absolute" in result.stderr


def test_manifest_naming_a_nonexistent_file_fails(run):
    skill_dir = run.skill("product-uxd")
    (skill_dir / "stack.json").write_text(
        json.dumps({"version": 1, "substance": ["core/prompts/does_not_exist.md"]})
    )
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "does_not_exist.md" in result.stderr


def test_missing_project_dies_before_launching(run):
    run.skill("product-uxd")
    result = run("product-uxd", "--project", "ghost-project")
    assert result.returncode == 1
    assert "ghost-project" in result.stderr
    assert run.claude_calls() == []


def test_no_open_station_dies(run):
    run.skill("product-uxd")
    run.project("demo-product", stations=[])
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "station" in result.stderr
    assert run.claude_calls() == []


def test_two_open_stations_dies_and_lists_them(run):
    run.skill("product-uxd")
    run.project(
        "demo-product",
        stations=["2026-08-01_first.md", "2026-08-02_second.md"],
    )
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 1
    assert "2026-08-01_first.md" in result.stderr
    assert "2026-08-02_second.md" in result.stderr
    assert run.claude_calls() == []


def test_station_slug_is_the_dated_stem_without_the_extension(run):
    """commit_format.md names a station by its dated stem: one project may hold two stations under
    one bare slug on different dates."""
    run.skill("product-uxd")
    run.project("demo-product", stations=["2026-08-01_uxd-prompt-and-skill.md"])
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "station '2026-08-01_uxd-prompt-and-skill'" in result.stdout


def test_station_slug_with_no_date_prefix_is_the_whole_basename(run):
    run.skill("product-uxd")
    run.project("demo-product", stations=["no-date-here.md"])
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    assert "no-date-here" in result.stdout
