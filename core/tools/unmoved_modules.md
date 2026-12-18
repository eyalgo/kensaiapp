# The queue of unmoved modules

Every Python and shell module under `core/tools/`, `core/launchers/` and `.claude/hooks/` that sits
outside `core/tools/kensai/` and `core/tools/testing/` is listed in this queue, once, under one of
five parts. A file named `test_*` or `conftest.py` is not listed. The entries are exactly the lines
this command prints, run from the instance root:

```
git ls-files 'core/tools/*.py' 'core/tools/*.sh' 'core/launchers/*.py' 'core/launchers/*.sh' '.claude/hooks/*.py' '.claude/hooks/*.sh' | grep -v -E '(^|/)(test_[^/]*|conftest\.py)$' | grep -v -E '^core/tools/(kensai|testing)/'
```

The queue only shrinks, and no module joins it. A module leaves it by moving outright (way 1), by
being deleted outright (way 2) or by being split outright (way 4). Way 3 is the doctor's alone:

1. It moves outright. Its file goes under `core/tools/kensai/` or `core/tools/testing/`, every
   caller names the new path, and nothing is left at the old path, neither a re-export nor a shell
   file that hands on to the new one. Its entry is removed, and its part's count and the total are
   each lowered by one.
2. It is deleted outright. Its entry is removed, and the counts are lowered the same way.
3. The doctor, `doctor.sh` in `core/tools/`, moves outright to exactly `onboarding/doctor.sh`, the
   path as git records it, letter case included. Every caller names the new path, nothing is left at
   the old path, and no other file carries the doctor (refusal 6 below). Its entry is removed, and
   the counts are lowered the same way. No other module may leave the queue by moving into
   `onboarding/`, because this way is the doctor's alone.
4. It is split outright. Every piece goes under `core/tools/kensai/`, in the layer whose job it
   does, which is the rule `core/tools/kensai/__init__.py` names and
   `core/tools/testing/test_architecture.py` checks: a decision goes in `domain/`, what the code
   asks of the machine in `ports/`, what touches the machine in `adapters/`, and the command in
   `entrypoints/`. A fake or a contract suite goes under `core/tools/testing/`. A layer may hold
   the module's pieces in a package of its own, named for the module, as `domain/run_sizes/` does.
   Every caller names the new path in the split's own commit. Callers are searched across the
   instance by each way a module is named: `import <name>`, `from <name> import`, its path written
   out, and `<name>.` attribute use. A sealed record under a `trail/` folder is no caller. Nothing
   is left at the listed path, neither a re-export nor a shell file that hands on to a piece. Its
   entry is removed, and its part's count and the total are each lowered by one. A split that
   leaves any of the module at its listed path is not this way. A change that lifts one piece of a
   listed module out, leaving the rest at its listed path, keeps the module on the queue. When a
   change does that, and where the piece goes, are
   `<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a budget* and §
   *Topology and layout*. The split is within the implementer's latitude
   (`<CORE>/doctrine/engineering/languages/developer_standards.md` § *Topology and layout*).

A new module goes under `core/tools/kensai/` or `core/tools/testing/`, never onto this queue.

Two commit hooks hold the queue to the tree, and both run
`core/tools/kensai/entrypoints/check_unmoved_modules.py` over what the commit records.
`core/githooks/pre-commit` runs it on every commit `git commit` makes, the commit that concludes a
two-step merge included. A two-step merge is one stopped by `git merge --no-commit` and committed
by `git commit`, as `core/tools/kensai/entrypoints/commit_builder/commit_builder.py` `merge --bump` and
`core/tools/kensai/entrypoints/commit_builder/commit_builder.py` `advance` make it. `core/githooks/pre-merge-commit` runs the same
checker, beside the server-mark check (`core/tools/kensai/entrypoints/check_server_marks.py`), on
the one-step merge: the merge commit `git merge` makes by itself, which is what
`core/tools/kensai/entrypoints/commit_builder/commit_builder.py` `merge` makes with no `--bump`, a single `git merge --no-ff`.
`core/githooks/commit-msg` also runs at a merge, the one-step merge and the commit that concludes a
two-step merge alike, as it runs at every ordinary commit. It checks the commit message's trailers,
not the queue. A change committed on a branch with `--no-verify` meets none of these hooks there.
It is judged at the merge that lands it on `main`, because `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`
`merge` always makes a merge commit. A fast-forward makes no commit, and no hook judges it. The checker
compares what the commit records with the last commit, the one the new commit is made on. The
checker refuses no commit for changing a listed module where it stands. A listed module over its
budget is held by the size guard, as every production file is
(`<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a budget*). The
checker refuses the commit for any of these:

1. A module the queue does not list.
2. An entry for a path where the commit holds no module, an entry listed twice, an entry above the
   first part, or an entry under a part its path does not belong to.
3. A total line, a part heading or a count line that is missing or repeated, or a line that starts
   with a dash and is not an entry.
4. A part's count that differs from its entries, or a total that differs from the five counts added.
5. More entries than the last commit's queue holds, or an entry the last commit's queue lacks.
6. A listed module whose content the commit puts off the queue: its listed path is gone, and a file
   that the commit adds or changes, outside `core/tools/kensai/` and `core/tools/testing/` and at a
   path this queue's command does not print, carries the module. A file the commit changes is one
   the last commit holds at the same path with other content. A file the last commit holds at the
   same path with the same content is no carrier, even when the commit changes its file mode. A
   file carries a module when it is the same file byte for byte, or when it holds more than half of
   the module's non-blank lines. Each line is read without its line ending. The lines counted are
   the non-blank lines that the module and the file both hold. A line counts as many times as it
   appears in whichever of the two holds it fewer times. So a module of the lines `a a a b c` and a
   file of the lines `a z` share one line of five, and that file does not carry the module. The
   commit is refused even when the module itself moved under `core/tools/kensai/` or
   `core/tools/testing/`. One carrier is exempt, by the third way a module leaves, above. The commit
   is not refused for the doctor when the only file that carries it is exactly
   `onboarding/doctor.sh`. The commit is still refused when any other file carries the doctor,
   beside `onboarding/doctor.sh` or in its place, and when `onboarding/doctor.sh` carries any other
   listed module, because the exemption is the doctor's alone.
7. A commit that removes this queue.

The checker judges a commit only when the commit or the last commit holds this queue, at either
hook. A commit in a repository that holds none, a satellite included, is not judged by it. Under
the test command, `core/tools/testing/test_unmoved_modules_queue.py` checks the queue's own
structure against the checkout.

Which part an entry sits under is fixed by its path: parts 1 and 2 by the file's name, and parts 3
to 5 by its folder, as each part's heading says.

**Total:** 106

## Part 1 — the test-isolation checker and the suite's guardrails

**Count:** 0

## Part 2 — the process tools

**Count:** 11

- `core/tools/agent_run.py`
- `core/tools/build_idea.py`
- `core/tools/codex_skill_run.py`
- `core/tools/completion_shim.py`
- `core/tools/detach_process_watcher.sh`
- `core/tools/detach_watcher.sh`
- `core/tools/detached_sequence.py`
- `core/tools/gate_suite.py`
- `core/tools/launcher_telemetry_test_support.py`
- `core/tools/walk_stop.py`
- `core/tools/watch_agent.py`

## Part 3 — every other module under `core/tools/`

**Count:** 66

- `core/tools/agent_session.py`
- `core/tools/agent_turn.py`
- `core/tools/auditrun/__init__.py`
- `core/tools/auditrun/rounds.py`
- `core/tools/behave_run.py`
- `core/tools/brief_gaps.py`
- `core/tools/chain.py`
- `core/tools/chain_board.py`
- `core/tools/chain_development.py`
- `core/tools/chain_usage.py`
- `core/tools/check_brief_quotes.py`
- `core/tools/check_journey_links.py`
- `core/tools/check_record_privacy.py`
- `core/tools/check_satellites.py`
- `core/tools/check_vendor_neutrality.py`
- `core/tools/coldread/__init__.py`
- `core/tools/coldread/manifest.py`
- `core/tools/companion_items.py`
- `core/tools/core_indirection.py`
- `core/tools/create_change_worktree.py`
- `core/tools/deliver_change.py`
- `core/tools/detached_run.sh`
- `core/tools/development_path.py`
- `core/tools/empty_home.py`
- `core/tools/env_file.py`
- `core/tools/evals_round_lock.py`
- `core/tools/experience_gate.py`
- `core/tools/hang_limit_guard.py`
- `core/tools/hook_wiring.py`
- `core/tools/install_behave_starter.py`
- `core/tools/install_behave_starter_test_support.py`
- `core/tools/instance_test_support.py`
- `core/tools/intelligence.py`
- `core/tools/journey_names.py`
- `core/tools/journey_status.py`
- `core/tools/link_satellite.py`
- `core/tools/locked_python.sh`
- `core/tools/model_assignment.py`
- `core/tools/pin.py`
- `core/tools/pin_host_changed.py`
- `core/tools/pin_host_changed_test_support.py`
- `core/tools/pin_run.sh`
- `core/tools/product_checkout.py`
- `core/tools/providers.py`
- `core/tools/record_declarations.py`
- `core/tools/record_readings.py`
- `core/tools/reporters.py`
- `core/tools/run_intelligence.py`
- `core/tools/run_provenance.py`
- `core/tools/run_telemetry.sh`
- `core/tools/seal_audits.py`
- `core/tools/seat.py`
- `core/tools/security_bookkeeping.py`
- `core/tools/security_bookkeeping_test_support.py`
- `core/tools/seed_route.py`
- `core/tools/setup_seed.py`
- `core/tools/setup_seed_test_support.py`
- `core/tools/skill_path.py`
- `core/tools/spawn_satellite.py`
- `core/tools/task_context.py`
- `core/tools/telemetry_command.py`
- `core/tools/telemetry_gateway.py`
- `core/tools/telemetry_recording_test_support.py`
- `core/tools/verify_commit_msg.py`
- `core/tools/watch_process.py`
- `core/tools/written_forward.py`

## Part 4 — the launchers: every module under `core/launchers/`, and `core/tools/launch-*.sh`

**Count:** 17

- `core/launchers/build-idea/launcher.sh`
- `core/launchers/change/launcher.sh`
- `core/launchers/codex_test_support.py`
- `core/launchers/cold-read/launcher.sh`
- `core/launchers/companion-self-answer/launcher.sh`
- `core/launchers/launch-eval-fix/launcher.sh`
- `core/launchers/launch-skill-evals/launcher.sh`
- `core/launchers/path_test_support.py`
- `core/launchers/prd-and-finish-line/launcher.sh`
- `core/launchers/product-card/launcher.sh`
- `core/launchers/product-docs/launcher.sh`
- `core/launchers/provenance_test_support.py`
- `core/launchers/skill/launcher.sh`
- `core/launchers/walk/launcher.sh`
- `core/tools/launch-apply-packet.sh`
- `core/tools/launch-audit.sh`
- `core/tools/launch-fix-author.sh`

## Part 5 — the hooks under `.claude/hooks/`

**Count:** 12

- `.claude/hooks/_task_map.py`
- `.claude/hooks/brief_anchor_guard.py`
- `.claude/hooks/context_cap.py`
- `.claude/hooks/development-bash-approve.py`
- `.claude/hooks/manifest_salience.py`
- `.claude/hooks/permission_mode_reminder.py`
- `.claude/hooks/read_first_guard.py`
- `.claude/hooks/resolve_core.py`
- `.claude/hooks/standing_rules_salience.py`
- `.claude/hooks/subagent_stop_notify.py`
- `.claude/hooks/task_map_salience.py`
- `.claude/hooks/written_forward_guard.py`
