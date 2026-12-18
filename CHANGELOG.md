# Changelog

What each release of KensaiApp changed, newest first, in the format of
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/). Releases are numbered 0.x until v1;
a 0.x release makes no promise of stability, as the README's note on what KensaiApp does not promise
says.

An entry that starts with **Front door** is about the README and its guides, and one that starts
with **tracker17** is about the example app. Every other entry is about KensaiApp itself. Where a
clone of the release before must act, the release says so first, under *Upgrading from*.

## [Unreleased]

## [0.8.0] - 2026-12-18

### Upgrading from 0.7.1

- **The commit builder moved.** `core/tools/commit_builder.py` is now
  `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`, and nothing is left at the old
  path. Where you run it by hand or from a script, type the new path, as in
  `core/tools/locked_python.sh core/tools/kensai/entrypoints/commit_builder/commit_builder.py --repo . commit …`.
  Its commands and options are unchanged.
- **ka-telemetry 0.4.1.** KensaiApp runs on version 0.4.1 of the telemetry package. The setup script
  installs it only where it is missing, so upgrade a copy you already have with
  `~/.kensaiapp/venv/bin/pip install ka-telemetry==0.4.1`, then restart a running receiver. The setup
  script's telemetry part moved to `onboarding/setup_telemetry.sh`, which `onboarding/setup.sh` runs;
  run the setup script as before.
- **Install the code-quality analyzers.** Every walk now runs a code-quality step, and it needs scc
  4.1.0, Lizard 1.26.1, jscpd 5.4.3 with Node 18 or later, rust-code-analysis-cli 0.0.25 and
  ShellCheck 0.12.0, each at exactly that version. Run `/bin/bash onboarding/setup.sh` again: it
  offers scc and ShellCheck through Homebrew, and names the install of the other three, which
  `/bin/bash onboarding/doctor.sh --help` also lists. rust-code-analysis is built with `cargo`, so it
  needs Rust. An analyzer that is missing or at another version halts the walk at `code-quality`,
  unless it runs with `--gate-owners-mac`.
- **A product with no `code-quality.json` is measured by core's default.** The step reads the
  product's own `code-quality.json` first, then, for a product inside the instance but not under
  `products/`, the instance root's, and otherwise core's default,
  `core/templates/code-quality/code-quality.json`, which sets `"size_budget": "fail"`. A product made
  before this release has no file of its own, so a file the change touched and left over its budget,
  and no smaller, now fails its walk. To have such files listed instead, give the product a
  `code-quality.json` that sets `"size_budget": "report"`. A product's own file must set
  `"size_budget"` to `"fail"` or `"report"`.

### Added

- **A code-quality step on every change.** After Prove and before Security, a program, with no
  model, measures the product: each file's size, each function's length and complexity, duplication,
  and ShellCheck's findings on Shell code. Its report separates production code from tests. Each
  language gives a production file 400 counted lines and a test file 800. Where the product's
  `code-quality.json` sets `"size_budget": "fail"`, a file the change touched and left over its budget,
  and no smaller than at the change's base, fails the step; with `"report"`, it is listed. Every other
  finding is reported and fails nothing. It runs on the small lane too, and a resume with the same
  inputs measures nothing again. A product the skeleton creates gets the same measurement as a command
  of its own, `tools/code_quality.pyz`, with its `code-quality.json`, a CI job and, in
  `docs/code-quality.md`, the commands that install each analyzer on Linux and on a Mac.
- **The doctor checks the code-quality analyzers.** `onboarding/doctor.sh` has a fourth group,
  *Needed by the code-quality step*, which checks the five analyzers at their exact versions and
  reads one at another version as `wrong version`. They do not change its verdict. `onboarding/setup.sh`
  offers a missing scc or ShellCheck through Homebrew and names the install of each other analyzer, and
  `brew bundle --file onboarding/Brewfile` installs scc and ShellCheck too.
- **tracker17.** `products/tracker17/code-quality.json` names what a walk's code-quality step
  measures in the example app.
- **Files are held to a size budget.** Every language guide now states the budget, 400 counted lines
  for a production file and 800 for a test file, and a change that touches a file over its budget
  leaves it smaller, by moving at least one piece out. The piece's tests move with it. The design names
  each file a change touches and its budget, the plan puts a split first, and the senior engineer
  splits what is still over. Two commit checks hold it: the size guard refuses a commit that leaves a
  touched file over its budget and no smaller, and the moved-tests check refuses a piece moved out
  while its tests stay behind. A walk runs both over the change branch before the code-quality step
  and at the close, sends a first refusal back to the developer, and halts `branch-refused` on a
  second.
- **No import cycles inside a unit.** The architectural defaults now state that the modules inside
  one unit form no import cycle, in every language, and require an architecture test for each unit of
  two or more modules. Each language guide names the tool that checks it: import-linter for Python,
  cargo-modules for Rust and madge for JavaScript and TypeScript. The developer breaks a cycle inside
  one part itself. For a cycle between two parts, the developer or the senior engineer may send the
  walk back to the architect once on a change, and the design and the plan are amended.
- **A seed's stations have one grammar.** A commit that adds a station to a seed's checklist, or
  changes one other than by ticking it, is refused when the line breaks the item grammar: a new item
  reads `- [ ] <slug> — <clause>` on one line. Ticking and moving a seed are never refused. The journey
  page, the board and the journey server's `read_journey` read stations by the same grammar.
- **Each product names its threats in a file of its own.** `docs/threats.md` names a product's trust
  boundaries and threat classes. `product-architecture` writes it with the NFDR, which points at it,
  the security step reads it, and the PM's review asks for a part it leaves unstated.
- **The size of each change, before it is built.** `stations-from-seed` and `tobiishi-open` now judge
  whether one walk can carry a change, against the changes the product, or else the instance, already
  sealed, and cut one that does not fit. `core/tools/kensai/entrypoints/sealed_sizes.py --project
  <project>` lists the biggest changes a project has sealed.
- **A record of each run's size.** Every run the pipeline launches leaves a record in
  `system/logs/run-sizes/`: the files it read and changed, with their counted lines, beside its tokens
  and its peak context. `core/tools/kensai/entrypoints/run_sizes.py compare` prints whether runs that
  touched an over-budget file spent more.
- **A baseline for the scanners' findings over the tools.**
  `core/tools/kensai/entrypoints/finding_baseline.py` tells the Semgrep and gitleaks findings a
  committed baseline already holds from new ones.
- **Rust's dependency audit.** The security step reads `cargo audit --json`, and ranks an advisory
  rated only by a CVSS v3 vector by its base score.

### Changed

- **The developer takes each task's slice, not the documents whole.**
  `core/tools/kensai/entrypoints/task_slice.py` hands a developer run each task of the plan with only
  the parts of the design and the spec that task cites, and the plan now has every task name what it
  cites. `phase_prompt.py`, beside it, hands the instructions for each phase of the run only when the
  run is in that phase, a hook refuses a launched developer run that reads them directly, and the
  commit hook refuses its commit made in a phase it was never handed. The developer's review of the
  plan is saved once and reused by every later run of the change while the plan, the design and the
  spec are unchanged.
- **KensaiApp's own code is held to its own rules.** Its Python is being laid out in layers, domain,
  ports, adapters and entrypoints, under `core/tools/kensai/` and `core/mcp/kensai_mcp/`, with a test
  for import cycles, every test in its layer's folder and every file within the same budgets. The
  commit builder and the security tool moved into the layers in this release, and every test moves to
  its layer's folder in the change that alters it. The older modules still wait on
  `core/tools/unmoved_modules.md`, a queue that only shrinks.
- **The commit builder commits only what its own call declares.** A path another session stages
  after its check stays out of the commit, and a refused or failed call puts back only its own
  staging.
- **The launchers refuse an argument they do not know.** `--instance-root <dir>` is taken only as
  the first argument and never empty, and an unknown flag or a spare argument is refused, where some
  launchers ignored it.
- **Front door.** The README, Under the hood, the agentic description, the architecture overview, What
  is in it, the how-to guide and the glossary name the code-quality step, the size budgets and the
  commit checks behind them, the developer's task slices and ka-telemetry 0.4.1, and say what a walk's
  code-quality step needs installed. The README's version badge names this release, and Currently
  working on names the work under way.

### Fixed

- **The Codex context cap works again.** It reads the latest request's input through the telemetry
  gateway, and tells the developer to finish the task, commit and end the run past the cap.
- **Codex runs keep the git settings they inherit**, the pinned hooks path among them.
- **Swift's code-quality measurement** accepts a protocol requirement with no body and a function
  holding `defer`.
- **The developer no longer drops the tasks after a gap** in a plan's task numbers.
- **Front door.** The glossary's contents reach the Prove entry, where an empty heading of the same
  name took the link.

## [0.7.1] - 2026-12-04

### Added

- **A line a security report leaves can be accepted.** A person can now accept a line that a
  `security-report.md` leaves under `## Left for the PM` by committing an acceptance record in the
  folder `core/tools/acceptance_records.md` names: a small text file naming `who` accepted the line,
  `when`, `until` when, and the `report` and `line` it covers. `core/tools/acceptance_records.md`
  states the record's form and what makes a record cover a line, stay in force or lapse, and says
  that only the person who accepts a line writes its record. A new command judges one record before
  it is committed: `core/tools/locked_python.sh core/tools/kensai/entrypoints/judge_acceptance.py
  <record>` prints one line naming the line the record accepts and exits 0, or prints one line for
  each thing to fix, such as `who is missing`, and exits 1. The security evidence register now ends
  with two more sections. `## Left for the PM` lists every left line of every report the commit holds
  as accepted, lapsed or not accepted, judged on the commit's committer date in UTC, so the same
  commit gives the same register on any day. `## Acceptance records not taken` lists each record the
  register could not take, or that covers no left line, with its reason. Everything the register
  printed before stays exactly as it was. Both commands end with status 1 and no traceback when the
  reader of their output closes the pipe. `core/doctrine/setup/kensaiapp_structure.md` lists the
  document of acceptance records under *Shared-tools layer*, and the records' home, a folder a
  person creates by committing the first record, under *App-level*.

### Fixed

- **A fresh Mac is offered Node.** On a clean Mac, 0.7.0's tools and launchers suite failed where
  Node was missing: the product skeleton's JavaScript tests run `node` and `npm`.
  `onboarding/doctor.sh` now lists Node 22.7.0 among the optional tools, and `onboarding/setup.sh`
  offers to install it through Homebrew, after the scanners.
- **The test harness's git works with the Command Line Tools.** On macOS, the Git used by the test
  harness now starts the real binary by its own path, so Git finds the Command Line Tools' templates
  and helper programs. A `git init` under the harness creates `.git/hooks/` and `.git/info/` when the
  Command Line Tools supply Git. On a clean Mac with only the Command Line Tools, 0.7.0's tools and
  launchers suite failed on it.
- **Front door.** The README's version badge names this release, and the README, the how-to guide
  and the glossary name Node among what the setup script offers and what KensaiApp's own tests need.

## [0.7.0] - 2026-12-03

### Upgrading from 0.6.0

- The doctor and the install list moved into `onboarding/`: `core/tools/doctor.sh` is now
  `onboarding/doctor.sh`, and the `Brewfile` at the root is now `onboarding/Brewfile`. Nothing is left
  at the old paths. Type `/bin/bash onboarding/doctor.sh`, and `brew bundle --file onboarding/Brewfile`.
- In your own `.providers.toml`, add five entries under `[steps]`, as `.providers.toml.example` now
  has them: `route`, `route-review`, `route-fix`, `spec-review` and `spec-fold`, each naming a provider
  (the example names `claude`). A `walk` or `change` whose `.providers.toml` lacks an entry it needs
  is refused.
- Type `core/tools/kensai/entrypoints/product-skeleton/launcher.sh <project>` in place of
  `core/launchers/product-skeleton/launcher.sh <project>`. The old folder is gone.
- A change designed under 0.6.0 and not yet planned needs a `**Needs a plan:**` line in its
  `change_design.md`, reading `yes — <why>` or `no — <why>`, before it walks on. Without it the walk
  halts at the plan step with `missing-plan-verdict`, and the halt report gives the two lines to add.
- `tobiishi-seal` now takes a change to `main` only with the record of the close's whole-suite run,
  unless the project card reads `Test command: none`. A seal you launch by hand on any other card
  refuses with `deliver-precondition-failed`: walk the change instead, and its close hands the seal
  the record.
- `core/tools/gate_suite.py run` now needs `--step close`. A call by hand without it is refused.
- The test-isolation checker moved to `core/tools/testing/check_test_isolation.py`, and the pytest
  guard module to `core/tools/testing/pytest_guardrails.py`. Nothing is left at the old paths. Where
  you load the guards by hand, type `-p testing.pytest_guardrails`.
- `git commit` now refuses a staged Python test under `core/`, `.claude/`, `skills/` or `system/` that
  patches the code it tests or builds a mock with no spec: `mock.patch`, `patch.object`, a
  `monkeypatch.setattr` or `monkeypatch.delattr` aimed at a module outside `testing/`, or a bare
  `Mock()` or `MagicMock()`. The whole file is read each time it is staged. Hand the double in through
  the unit's inputs, build it with `create_autospec(<class>, spec_set=True, instance=True)`, and set
  the environment with `monkeypatch.setenv`. A line that patches nothing of the code under test is
  excused with `test-isolation: allowed — <reason>` on that line.
- For a product kept in its own repository, add `CHANGELOG.md merge=union` to its root
  `.gitattributes`, as the skeleton launcher now does for a new one, so a seal does not stop on a
  changelog conflict.

### Added

- **`onboarding/setup.sh` checks a clone and sets it up.** Run from the clone's root,
  `/bin/bash onboarding/setup.sh` works on a Mac and asks before each change, in one fixed order: the
  tools KensaiApp runs on (offering Homebrew where it is missing), the providers file, the commit
  hooks, the tools a project in the clone needs, the security scanners, the journey server and
  ka-telemetry. For the providers file it offers Claude Code for every step, Codex wherever a step can
  run on it, or a copy of the example. It never writes over a file the clone holds, and it ends set
  up, set up without the parts you declined, or stopped; running it again picks up where it stopped.
- `/bin/bash onboarding/setup.sh --unattended` runs on a Mac or on Linux with no one to answer, as in
  CI. It asks nothing and installs nothing. It stops when a required tool is missing or too old;
  otherwise it writes `.providers.toml` from the example when the clone has none, switches on the
  commit hooks when none are set, and names what it left out. Exit 0 means finished, 1 stopped and 2
  a usage error.
- **The journey server, `kensaiapp`.** An MCP server that a Claude Code or Codex session talks to
  over standard input and output. Add it from the instance root with
  `claude mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py`, or the same
  line with `codex`; the header of `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` also gives a
  line that adds it for every session, and `onboarding/setup.sh` offers to add it. Its tools show as
  `mcp__kensaiapp__<tool>`, and each takes a project's name; the instance root may be left out.
- The server reads: `read_journey` returns a project's picked seed and its stations, the trail and
  each open station's *Reached when*; `read_change_step` returns the steps a change walk is waiting
  on; `read_walk_states` returns where each of the project's four walks stands and the next moves of
  its latest refine report. It asks for journey moves: one `ask_` tool per move of the PM, the
  Principal PM and the Scrum Master, such as `ask_shukuba_retire`, which starts the move's skill
  under the seat's agent and returns `started` or `refused` without waiting for the run. It starts
  the owner's launchers: `start_walk`, `start_change`, `start_build_idea`, `start_product_docs`,
  `start_prd_and_finish_line`, `stop_launcher` and `preview_launcher`, which returns a launcher's
  `--dry-run`. The server's own process writes no file in a journey folder.
- `--role pm`, `--role principal-pm` or `--role scrum-master` at the end of the add line limits the
  server to the reading tools and that seat's moves; any other role gets the reading tools alone.
  Inside a launched run, one that carries `KENSAIAPP_SEAT`, the server lists no tool.
- The server serves the Tech Lead's two skills, `development-plan` and `ad-hoc-plan`, through the
  MCP skills extension. A Claude Code session shows them as `kensaiapp:development-plan` and
  `kensaiapp:ad-hoc-plan`. If they do not appear, start a session once with
  `MCP_PROTOCOL_NEGOTIATION=auto`. The change chain's plan step reads the two skills from a copy the
  agent runner fetches from the server, checked against the listing's SHA-256 and size, so a server
  that fails to start stops the plan step.
- **The spec is reviewed blind.** `change` and `walk` run two new steps after `specs`: `spec-review`
  runs `change-blind-review`, a Product Owner skill that reads `change_spec.md` as a fresh run and
  writes `spec-review.md` with a `**Findings:**` line; `spec-fold` runs `development-specs
  <project> <key>`, which fixes each finding in the spec or says why it stands and marks the spec
  `**Review folded:**`. Each step runs only while the spec owes it. A finding never halts the change,
  and the folded spec is not reviewed again.
- **The small lane.** `tobiishi-open` writes `**Lane:** small` or `**Lane:** full` into every change
  request, judged by six clauses in `core/doctrine/flow/development_flow.md` § *The small lane*; size
  is not one of them. A small change skips the spec, its review and fold, design, plan, QA's step and
  the audit, and walks implementation, the changelog step, code integrity, security, the close and
  the seal. Code integrity reports a `Lane check:` line, and where it finds the change not small the
  chain relabels it `full` and goes on from the spec step without stopping. A sealed small change
  leaves `files_and_lines.md`, the files and lines it touched. `tobiishi-open` now runs on Opus.
- **A project card's `Unit-tier command:`** names the command that runs the unit tests alone.
  `product-card` writes it from the testing guide and the skeleton frame of the card's language, for
  Python (through `uv run`), Rust and TypeScript, and keeps `none` otherwise, saying why. On a card
  that names one, every suite run a planned task makes runs that command instead of the whole suite,
  and each landing commit carries a `Gate command:` line. `core/tools/gate_suite.py unit-tier` prints it.
- `core/tools/seed_route.py` reads and writes a seed route's marks and a spec's fold mark. From the
  command line, `owed <seed> [<review>]` prints which route move is still owed, `mark` writes the
  seed's `**Route:**` line, `digest` prints the route's digest and `current` says whether a review
  describes the route as it stands.
- `core/tools/seat.py <seat> [<seat> ...]` says whether a run holds a seat, from the stamp its
  launcher wrote as `KENSAIAPP_SEAT`: exit 0 for a seat named, 1 for another, 2 for no stamp. Every
  skill limited to one seat opens its `## Posture` by running it. A launched run passes or halts on
  the stamp; only a run no launcher stamped, such as a `<role>:` session, still judges its posture.
- `core/tools/locked_python.sh core/tools/kensai/entrypoints/security_register.py <commit>` prints a
  commit's security evidence register: each `security-report.md` the commit holds, listed under the
  NIST SSDF (SP 800-218) controls it is evidence of, from the catalogue `ssdf_catalogue.toml` beside
  it (PW.4.4, PW.7.2 and RV.1.1). A check that did not run is not evidence: a line saying a check
  did not run or was skipped withholds that check alone, so a skipped dependency audit does not cost
  a report its `osv-scanner` evidence. Each `Evidence:` statement it prints says that rule. It writes
  nothing.
- The product skeleton launcher places a Rust binary crate for a units-table row of the Kind
  `binary crate`: a `Cargo.toml` depending on every Rust `crate` unit in the table, and `src/main.rs`.
  The Rust frame now holds the library and the binary as two crates, in `crates/<slug>/` and
  `crates/<slug>-app/`.
- The product skeleton launcher places a Shell tree for a product that declares `Shell`:
  `tests/run.sh`, one harness test in `tests/unit/` to delete once the product has a real one, and an
  empty `tests/e2e/`. Run the unit tests with `bash tests/run.sh tests/unit`.
- The instance root holds `.gitattributes`, which gives every `CHANGELOG.md` git's `union` merge, so
  a merge where a branch and `main` both add entries keeps both instead of stopping.
- When a definition walk ends with the project's setup seed all ticked and committed, the chain
  starts the Scrum Master's `nemawashi-retire` for the project, once. If the start fails it says so,
  and `core/launchers/skill/launcher.sh nemawashi-retire <project>` starts it by hand.
- `core/tools/` holds two packages laid out as ports and adapters: `kensai` (`domain`, `ports`,
  `adapters`, `entrypoints`) and `testing` (`fakes`, `contracts`). `kensai.ports` defines
  `ProcessRunner`, `Clock`, `FileSystem`, `Git`, `Environment`, `Notifier` and `Http`, each with a
  real adapter in `kensai.adapters`; a hand-written fake is checked against the real adapter by a
  contract suite in `testing.contracts`.
- A test filed under `tests/unit/` in `core/tools/`, `core/launchers/` or `core/mcp/` fails with
  `RealResourceInUnitTest` when it starts a process, calls `time.sleep` or connects on loopback, and
  the message names the port to use instead. Only the test's folder decides it. The refusal is not an
  `Exception`, so a test cannot catch it, and no fixture, hook or wrapper can stand in for the
  sandbox.
- Every test in KensaiApp's own suites runs under one time limit of 300 seconds, set once in
  `core/pytest.ini` through `pytest-timeout` 2.4.0. A run stops before any test when the plugin is
  not loaded or a test would run under another limit. Run the suites through `uv run --locked`.
- `pyproject.toml` declares PyYAML 6.0.4, so `import yaml` works under `uv run --locked` from the
  instance root.
- Two commit checks guard the code layout. `core/tools/unmoved_modules.md` lists every Python and
  shell module under `core/tools/`, `core/launchers/` and `.claude/hooks/` that sits outside
  `core/tools/kensai/` and `core/tools/testing/`, and only shrinks: the `pre-commit` hook and a new
  `pre-merge-commit` hook refuse a commit or merge that adds an unlisted module there, gets the
  queue's counts wrong or carries a listed module's content off it. A listed module may be edited
  where it stands. A second check refuses a journey-server file below `core/tools/kensai/`, since the
  server lives in `core/mcp/`.
- The empty home a product's suite gets on your Mac carries Selenium Manager's driver folder,
  `~/.cache/selenium`, across, as it carries Playwright's browsers. Set `SE_CACHE_PATH` to keep the
  drivers elsewhere.
- `.providers.toml.example` lists the entries that run only on Claude once, under
  `# Entries that run only on Claude:` near its top. The setup script's Codex choice reads that list.

### Changed

- **A walk cuts its own route.** Before it opens a station, a walk runs `stations-from-seed`, then
  `stations-blind-review` as a fresh run, then `stations-from-seed` again to fold the review when it
  raised findings. `stations-from-seed` marks the route `**Route:** cut <date> — <digest>`, and
  `shukuba-open` refuses to open a station while the route is uncut, unreviewed or holds unfolded
  findings. `launcher.sh stations-from-seed <project> [<review-path>]` folds a named review.
- **The close runs the whole suite.** A `change` or `walk` runs the project card's whole
  `Test command:` once, at the close, on the card as `main` has it, in a throwaway copy of the change
  branch's tip. It stops with `close-suite-red`, naming up to ten failing tests and the log
  `system/logs/close-suite-<project>-<key>.log`, with `environment-not-ready` or with
  `suite-unavailable`. No other step runs the whole suite: implementation, code integrity, security,
  `dependency-repair`, `tobiishi-seal` and the refactoring skills run only the tests that reach the
  change. `--gate-owners-mac` now runs the close's suite on the owner's Mac.
- **The plan step runs only when the design asks for it.** `development-design` writes
  `**Needs a plan:** yes — <why>` or `no — <why>` in every `change_design.md`. On `no` the chain
  passes the plan step, and the steps after it read the design where they read `tl_instruction.md`.
- **Products without an SDD.** `product-fdr` now needs only the PRD, `product-architecture` only the
  FDR, and `product-card` and `seeds-from-product-docs` none of the SDD, the decision records, the
  FDR or the NFDR; each reads the SRS and SDD where present, and the PRD, the finish line and the
  card's `Source material:` otherwise. Without an SDD, `product-architecture` asks you only about
  choices that set the product's shape or carry a cost, a risk or a limit, and decides the rest. The
  product skeleton launcher builds such a product from its card alone, placing each language at the
  folder `Language roots:` names.
- **Stand-in answers are marked.** `companion-self-answer` ends every answer it writes with
  `(stand-in answer, not the owner's)`, and `companion-answer` ends yours with `(owner's answer)`.
  `companion-answer` counts stand-in slots apart and walks only yours. The skills that fold a
  companion cite a stand-in answer as the stand-in's, never as yours, and a slot with neither ending
  as "who gave it unknown".
- The skills that write or walk an open-issues companion no longer put three kinds of item to you:
  file housekeeping, KensaiApp's own rules, and a technical choice another step owns.
  `companion-self-answer` answers them, and `companion-answer` lists them apart for you to answer if
  you choose. A question about what the product does for its user is still yours.
- A definition walk keeps the setup seed's checklist true to the documents on disk: a document's
  line is ticked when the document is present with no open-issues companion, and unticked
  otherwise. The setup seed opens no station, and under `Definition: full` it holds the FDR, the ADR
  and the NFDR as stations 6 and 7. `project-setup` starts `product-docs` when you choose everything,
  writing PRD through NFDR in one run.
- A definition walk goes on to the next document when a self-answer round leaves every item for
  you, even on the last allowed round, instead of ending on your question or running a rewrite with
  nothing to fold.
- `product-card` writes a test run into `Test command:` only once the run can find a test; a run over
  a folder holding only `.gitkeep` stays out until a test lands there, and `shukuba-refine` then names
  a `re-run the card` move. A Python product's `Test command:` runs through `uv run`.
- The doctor sorts tools into Required (uv, git, and `claude` or `codex`, one being enough), Needed by
  the product (podman, tart, and Chromium where a project has behaviour scenarios) and Optional (the
  three scanners). It exits 1 only when a required tool is missing or too old.
- `development-implementation` is split by phase: `SKILL.md` holds the orchestration, and each
  phase's thinking is a prompt under its `prompts/`. A resumed run checks only the finished tasks no
  earlier resumed run checked, a run with no task left to build finishes its close rather than
  pausing, and a case named as not delivered stays named until a test delivers it.
- `build-idea` starts a `walk the next change` row that an owner's-act row names in its After, and a
  failing launcher's row now quotes what the launcher wrote to stderr. The kensaiapp pane names each
  change's lane, lists every change opened for a station, and drops from WAITING ON YOU a stopped
  queue you already dealt with.
- The Tech Lead's planning prompt moved into `development-plan` as `prompts/plan.md`, and
  `ad-hoc-plan` reads it there.
- Every unattended skill passes the launch's reasoning effort to the commit builder, so its commits
  carry the `Reasoning-Effort:` trailer the launch named.
- `project-setup` writes a card's `Source material:` line as the owner's answers to its interview
  with the date, and no file path.
- The testing doctrine states how a test at layer 2 or 5 waits: on the event, never a sleep, with the
  suite's one hang limit as its only deadline. Below end-to-end, a test's double is the language's
  checked mock (`create_autospec`, Vitest's `vi`, `mockall`, Mockable), and a hand-written fake is
  allowed only where a language has none or for a port that keeps state or drives time.
- Each language's testing guide files tests by layer in `tests/unit/`, `tests/integration/`,
  `tests/application/`, `tests/ui/` and `tests/e2e/` where its tooling allows, says where the suite's
  hang limit is set, and gives a command that runs the unit tests alone. Python's rules moved to
  `core/doctrine/engineering/languages/python/testing.md`.
- `core/doctrine/governance/talking_to_the_owner.md` rule 4: when the next thing is a journey move, a
  reply names the owner's command that carries it, such as the walk, and what it will do.
- The developer's loader says the skill governs a launched run; propose → approve, a suite run after
  every change and the six-part answer bind only an interactive session.

### Removed

- The `red-suite` and `missing-suite` halts. The developer's closing marker carries no `Suite:`,
  `Environment:` or `Failing:` line, and a red marker no longer launches `dependency-repair`.
- `core/prompts/tech_lead_create_tl_instruction.md`. Its body is `development-plan`'s
  `prompts/plan.md`.
- `gh` is no longer among the tools the doctor checks or the Brewfile installs.

### Fixed

- On a Mac whose `git` is Apple's `/usr/bin/git`, a test under `core/` and a product's suite run on
  your Mac no longer start an Xcode licence check before every git call, which could push a git-heavy
  test past its time limit.
- `commit_builder.py commit` no longer refuses a versioned file moved with `git mv` and then grown
  past git's rename pairing with "new artifact starts at 1.0.0".
- `git commit`'s test-isolation check reads a test holding a form feed or `\u2028` on the right
  lines.
- A test session of KensaiApp's own suites no longer errors before its first test on a machine with
  no `git` on `PATH`.
- The product skeleton launcher refuses, writing nothing, a Rust `crate` or `binary crate` unit at
  the product root and any `crate`, `binary crate` or `package` unit whose Unit cell ends in `.`,
  which it used to place as half a crate. Its refusals name what is in the way: a `docs` that is a
  file or a broken link, a missing or empty `Product path:`, and a `Product path:` naming a file,
  trailing slashes included.
- `product-card` now writes the `Language roots:` line, from an ADR decision record or the SDD's § 3.
- A change moved from the small lane to the full lane, whose seal stopped partway, no longer walks
  on as small when started again. A small change whose product is its own repository now seals
  fully, instead of stopping with the product merged and the instance not.
- A walk's `route-fix` step names the review it should fold, rather than folding none and halting;
  where it cannot, it halts with `no-review-to-hand`.
- `shukuba-open apply` refuses an unreadable `--station` file with one line, not a traceback.
- Two runs launched at once from one pin each read their own settings.
- The `run-skill-evals` workflow saves an answer-only run's whole answer to `outputs/answer.md`, the
  eval viewer shows it, and both grading tiers grade that run on it.

## [0.6.0] - 2026-11-16

### Upgrading from 0.5.1

- Add `red-behaviour = "claude"` under `[steps]` in your `.providers.toml`, as `.providers.toml.example`
  now has it. Every `change` and `walk` has a `red-behaviour` step, and a walk whose `.providers.toml`
  has no entry for it refuses at `--describe` and at start, naming `steps.red-behaviour`.
- Give each project card one `**Behave:**` line: `**Behave:** behave`, or `**Behave:** none — `
  followed by the reason the product does not need Behave. A launch that names a project reads that
  line before its agent starts, and stops with status 1 when the card has no such line or still reads
  the template's `behave | none — <reason>`. A `product-card`, `product-docs` or `prd-and-finish-line`
  launch is not checked, because those runs make the call.
- On a card that reads `behave`, the launch installs the Behave starter as `.behave` directly under the
  product folder, when it is missing, and commits only its files on `main`, with `Surface:
  behave-check`. Run `uv run --locked playwright install chromium` inside that `.behave` once on each
  machine before its browser scenario can pass. Behave is not installed in the instance root's
  environment: inside a product's `.behave`, type `uv run --locked behave`.
- Install `osv-scanner`, `semgrep` and `gitleaks` on the machine that runs the security step, for
  example with `brew install osv-scanner semgrep gitleaks`. None of the three needs an account or a
  login. Where one is missing, the security report says that scanner did not run and its verdict
  reads `reported`.
- For each consumer satellite you already stood up, run `link_satellite.py --skills-mode consumer`
  against it and commit the links in that satellite. Until then `check_satellites.py` reports it as
  drifted and exits 1.
- KensaiApp's own suite opens Chromium through Playwright, in the Behave starter's browser scenario.
  On each machine that runs it, type `uv run --locked playwright install chromium` once, inside a
  `.behave` folder such as `products/tracker17/.behave`. On a bare Linux machine, also type
  `uv run --locked playwright install-deps chromium` there once, as root.
- **tracker17.** The tests and the Behave scenarios now run on Playwright 1.65.1, which drives
  Chromium 158.0.8127.18. Inside `products/tracker17`, type `uv sync --locked`, then
  `uv run playwright install chromium`. Inside `products/tracker17/.behave`, type
  `uv run --locked playwright install chromium`.

### Added

- **QA is a step of every change.** `change` and `walk` run QA's skill, `red-behaviour`, after
  `specs` and before `design`, where the project's card reads `**Behave:** behave` and the change's
  spec reads `**Behaviour:** changing`. Otherwise the walk passes it and records the line that
  decided it. QA writes the change's Behave scenarios into the product's `.behave` folder and commits
  them as the change's red. The chain accepts that red only when each new or changed scenario fails
  on the code before the change and every other scenario passes. QA then writes `qa_record.md` in the
  change folder. Where the product's recorded way in reaches none of the change's behaviours, QA
  commits the record alone, with a `No reach:` line saying why. A walk can stop with
  `qa-red-refused`, `qa-record-refused`, `qa-main-red`, `behave-unavailable`, `missing-qa-red` or
  `no-way-in`.
- **The developer and the Architect may each send the walk back to QA once**, saying why, when the
  run cannot go on without a change to a scenario or a step definition. An accepted ask runs QA's
  step again and nothing else, and the walk then returns to the step that asked. QA's step runs at
  most six times on one change, and a walk that would start a seventh stops with `qa-runs-spent`.
- **The close.** After the security review and before the audit and the seal, on a card reading
  `**Behave:** behave`, the chain runs every scenario under the product's `.behave` on the tip of the
  change branch, in a throwaway copy. It stops the walk with `close-red` when a scenario does not pass
  or Behave reports none, with `close-refused` when a developer commit changed the scenario folder,
  and with `behave-unavailable` when Behave gives no report. When it passes, the seal writes its line,
  `close passed — <n> scenarios passed at <short sha>`, to `close_verdict.md` in the sealed folder.
  On any other card the close passes at once.
- The `qa:` prefix opens a session as QA, on its own overlay. A commit can carry `Role: QA`, and a QA
  merge to `main` is refused.
- **A session runs a journey move when asked.** A Claude Code session started at the instance root,
  with no directory added, reaches the `pm`, `principal-pm` and `scrum-master` agents and the
  seventeen journey skills those seats own. Asked for a journey move, it runs it through the agent of
  the seat that owns it without first asking you, and then tells you which seat ran it and what the
  run did. A move that ends in your own answer stays yours. `session-close` still names each move it
  owes and starts none until you say so.
- A consumer satellite is linked to those three agents and to every skill in their groups, by
  `link_satellite.py --skills-mode consumer` and `spawn_satellite.py`, and `check_satellites.py`
  reports a consumer missing a link as drifted.
- `stations-blind-review` is a PM skill that reads a seed's route as a fresh run that did not cut it,
  and writes what no station's bar carries, what a bar contradicts, what cannot be checked and what
  cannot be met.
- `core/tools/security_bookkeeping.py` does a security run's bookkeeping, one subcommand per job: it
  reads the audit's and `osv-scanner`'s output, computes each exception's lapse date, writes the
  exception record and its upkeep row, and checks the report's verdict line. It decides nothing.
- `core/tools/seal_audits.py` joins a change's audit branches into it before the seal delivers, and
  removes them, with their worktrees, only after a proved delivery.
- `commit_builder.py commit --only` commits the declared paths and nothing else, and leaves every
  other staged entry staged.
- `/bin/bash core/tools/doctor.sh` also checks for the Chromium KensaiApp's own suite opens. It prints
  `chromium: present`, or `chromium: missing` with the command that installs it, and exits 1 when it
  is missing.
- **tracker17.** `products/tracker17/.behave` holds the Behave starter: three scenarios that prove a
  command, a server and a browser can each be reached.
- **tracker17.** A project's Summary shows how many of its open tasks are due on the date its counts
  are worked out against, in a "Due on" row right after Overdue. A task due on that date isn't also
  counted as overdue.

### Changed

- **The security step runs three scanners.** `development-security` runs `osv-scanner`, Semgrep CE and
  `gitleaks` on every run, beside the dependency audit the NFDR names. `osv-scanner`'s advisories are
  answered as the audit's are. Semgrep's and `gitleaks`' findings are judged with the code review's
  other candidates. `security-report.md` has a `## Scanners` section, and a `gitleaks` finding is
  named by file, line and rule id, never by the secret. `development-security` and
  `dependency-repair` keep their records through `security_bookkeeping.py`.
- `product-architecture` makes the Behave call for each product on the NFDR's `**Behave:**` line: a
  product with code that a person uses is `behave`, any other is `none — ` with its reason. For a
  `behave` product it also picks how the scenarios reach it, a command, a server or a browser, on the
  `**Behave way in:**` line. `product-card` copies the call onto the card. A change design that alters
  behaviour says how it is tested through that way in.
- On a `records-owed` halt, the chain carries a raised item onto `main` even when `main` has no
  companion for it, or one with no *Raised from downstream* section: it creates the companion from its
  template, or adds the section, so `product-docs` can fold the item.
- The Behave starter's browser scenario fails, rather than errors, when Playwright's driver or
  Chromium cannot load the system libraries they need, and names
  `uv run --locked playwright install-deps chromium`. A product's `.behave` installed before keeps its
  old copy.
- `stations-from-seed` checks its route against every ruling the seed records, and a station's line
  names each piece a ruling lists.
- The PM's sizing states that a change ends green: it is never cut so that a case stays red for a
  later change.
- The doctrine places QA's step between the Product Owner's and the Architect's, and the close after
  the security review, with the halts each adds. It counts QA among the roles with a prefix and an
  overlay, lists `QA` as a `Role:` value and `behave-check` as a `Surface:` value, and describes the
  Behave starter, the start-of-run check and the satellite links.
- **Front door.** The README and its guides lead seed, station and change with plain names, a piece
  of work, a step and a fix. They describe QA's step, the close and the security step's scanners, a
  session that runs a journey move when asked, tracker17 signed off at its finish line, and what is
  being worked on now. The installation names the scanners.

### Removed

- QA's on-demand acceptance prompt, `core/prompts/qa_create_acceptance.md`, is deleted. QA works as a
  step of the change.

### Fixed

- `tobiishi-seal` joins the change's audit branches before it delivers, so the sealed change folder
  holds the audits' findings. Before, a seal could skip the join, and the findings never reached
  `main`.
- A `product-skeleton` or `companion-self-answer` launch started by `product-card` is no longer
  stopped on the card's `**Behave:**` line when a flag comes before the project.
- `security_bookkeeping.py write-record renewal --help` no longer says a missing record is created.
- `product-architecture` names the NFDR's verification map as § 10, where the template has it.

## [0.5.1] - 2026-11-06

### Fixed

- **Front door.** The README's version badge names this release. In 0.5.0 it still read 0.4.0.

## [0.5.0] - 2026-11-06

### Upgrading from 0.4.0

- Install uv. KensaiApp's hooks, launchers, skills' commands and test suites now run their Python
  through uv, on the Python that `.python-version` at the instance root names, through
  `core/tools/locked_python.sh`. They stop without uv rather than fall back to `python3`: a hook
  prints the runner's install message and does nothing, and a launcher names itself and exits 1.
  Install uv with `brew install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`.
- The four chain launchers are renamed, and their old folders are gone. Type
  `core/launchers/change/launcher.sh` in place of `core/launchers/chain-development/launcher.sh`,
  `core/launchers/walk/launcher.sh` in place of `core/launchers/chain-change/launcher.sh`,
  `core/launchers/product-docs/launcher.sh` in place of `core/launchers/chain-product/launcher.sh`,
  and `core/launchers/prd-and-finish-line/launcher.sh` in place of
  `core/launchers/chain-agari/launcher.sh`.
- Before you take the `change` and `walk` renames, let every walk end and remove the
  `chain-development-<project>-*` and `chain-change-<project>-*` files under `system/logs/`. The
  `change` launcher now keeps its records as `chain-change-<project>-*`, the name the `walk`
  launcher used before, and the `walk` launcher keeps its own as `chain-walk-<project>-*`.
- KensaiApp runs on ka-telemetry 0.3.0, installed from PyPI. Upgrade the copy in KensaiApp's own
  environment with `~/.kensaiapp/venv/bin/pip install ka-telemetry==0.3.0`, then restart a receiver
  that is running so it picks up the new code.
- Run `shukuba-refine`, or `nemawashi-refine`, again for a route report written before this release.
  The `build-idea` queue refuses a row whose command names an old launcher path, `nemawashi-pick` or
  `readme-status`, before anything launches.
- A project's "done", the Agari, is now its finish line, and the old names are not read anywhere.
  Let every PRD or Agari walk end before you take it. Then rename each project's `agari.md` to
  `finish_line.md`, `agari_open_issues.md` to `finish_line_open_issues.md` and `trail/agari/` to
  `trail/finish_line/`. Change each project card's `**Definition:**` value `prd-agari` to
  `prd-and-finish-line`: the walk and build-idea refuse the old one. Write `Finish-line: <project> —
  progress: …` where you wrote `Agari: <project> — progress: …`: the builder does not refuse an old
  line, it passes it unchecked, so change any script or prompt that still writes one. Type
  `finish_line` where you passed `Agari` to the companion-self-answer launcher, and name the
  reporter `finish-line` where a skill's `launcher.md` or a `watch_agent.py --reporter` named
  `agari`.
- In a clone's own `.providers.toml`, as `.providers.toml.example` now has it: rename `Agari` under
  `[documents]` to `FINISH_LINE`, rename the `change` entry under `[steps]` to `open`, and add
  `changelog = "claude"` under `[steps]`. The step that opens a change is named `open` now, and the
  change chain runs a new step, `changelog`, after implementation and before code integrity. A walk
  is refused when `.providers.toml` lacks the entry one of its steps needs. A `readme-status` row
  may stay: it no longer stops anything.
- Where you type `chain_development.py --steps`, type `--steps change` in place of `--steps
  development` for the change launcher's steps, and `--steps walk` in place of `--steps change` for
  the walk launcher's steps. `change` is the default.
- `commit_builder.py merge` refuses a merge into `main` whose branch adds no entry under `##
  [Unreleased]` in a `CHANGELOG.md`, and `merge --check-only` gives the same answer. Add the
  change's entry under `## [Unreleased]` on the branch, or pass `--user-invisible "<reason>"` when
  the merge changes nothing a user sees; the reason is recorded in the merge commit as
  `User-invisible: <reason>`. The seal's delivery takes the same declaration as a `user_invisible`
  field in a role's merge record.
- Type `project-finish-line` where you typed `project-agari`: the CPO skill that declares a
  project's finish line is renamed, and the old name is not kept. That covers its launcher call
  (`launcher.sh project-finish-line <project>`) and setup seeds that name it.
- Type `seed-pick` where you typed `nemawashi-pick`: the skill that picks a project's next seed is
  renamed, and the old name is not kept. That covers its launcher call (`launcher.sh seed-pick
  <project>`) and its `--skill` and `--prompt seed-pick/thin` names.
- **tracker17.** The tests' dependencies are locked in `products/tracker17/uv.lock`, and
  `tests/requirements.txt` no longer exists. To run the tests, install uv, then type `uv sync
  --locked` and `uv run playwright install chromium` inside `products/tracker17`. Type each test
  command through `uv run`, such as `uv run pytest tests/`. The tracker itself still starts with
  `python3 main.py` and doesn't need uv.

### Added

- The session-start hook wires the git commit hooks into each product repository outside the
  instance that a project card names. A commit made by hand in that repository meets the same checks
  as one made in the instance.
- `core/doctrine/governance/records_name_no_machine.md` states that a record names no machine. No
  line in a record names the home folder, a path under it or the login name of the machine a run is
  on, and the file gives the placeholders to write instead. `core/doctrine/task_map.md` routes a run
  to it.
- `core/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the machine it runs on*
  states that a test reads only what is committed beside it or what it makes itself. It names the
  commit check and the empty home folder that hold the rule, and says that whoever sees a test break
  the rule fixes it.
- `core/doctrine/setup/kensaiapp_structure.md` § *The changelog — one file per product path records
  what changed for a user of a fresh clone* states where a product path's changelog sits, what earns
  an entry and which project an entry names. It says which root files are logged in
  `core/tools/CHANGELOG.md`, what goes under `### Upgrading`, and what a release cut does to the
  entries.
- `core/doctrine/engineering/testing_doctrine.md` § *A unit test hands its unit fakes and touches
  nothing real* states that a unit test hands the unit a fake for every collaborator, through the
  seam production wires the real one through, and touches no real process, network, clock or file
  outside a temporary folder the test makes. `core/doctrine/governance/found_while_walking.md`
  states that a change which edits a module that builds its own collaborators, or whose unit tests
  touch a real resource, brings that module up to the standard in the same change.
  `core/doctrine/engineering/languages/README.md` states that the port and fake modules such a fix
  needs are not a topology decision, so the stage that meets the conflict makes the fix instead of
  handing it on. The JavaScript, TypeScript and Shell guides state how their language hands a
  collaborator in and fakes it in a unit test.
- `core/doctrine/engineering/arch_defaults.md` § *The four layers* states four layers a product's
  SDD may draw on, what each holds and may import, and that `domain` and `ports` reach no process,
  network, filesystem, environment variable or clock. Each language guide's `conventions.md` under
  `core/doctrine/engineering/languages/` states that language's form of the layers and points there.
- `core/doctrine/engineering/testing_doctrine.md` § *A fake is verified against its port's contract*
  states that a port has one fake and one contract suite, run against the real adapter and against
  the fake, and that a fake failing it fails the suite. Each language's testing file states its form
  of a contract suite, or that it has none for want of a layer 2, and says that no language has a
  unit-tier sandbox yet. Both runs of a contract suite are layer 2, and a port's fake lives in a
  test-support module owned with the port.
- When a `specs`, `design` or `plan` run of the change chain stops with a `halt_report.md` whose
  halt reason is `records-owed`, the chain answers it on a project whose card reads `**Definition:**
  full`. It launches `product-docs` once to fold the items the report's `Raised item:` lines name.
  Once the sweep ends `sealed` with every item folded, it removes the change's old worktree and
  branch and starts the change again at `specs`. Where an item stays open, or the sweep ends any
  other way, the walk halts and its reason says why. On any other card, a `records-owed` report
  halts the walk as any halt report did before.
- A test in KensaiApp's own suites, under `core/tools/` and `core/launchers/`, now fails when it
  tries to open a network connection to another host or to look one up, and its failure says it
  opened a real network connection. A server the test starts on `127.0.0.1`, and a Unix socket,
  still work. No setting turns this off.
- `chain_development.py --check-commit-shape` answers whether a draft closing-marker body would pass
  the chain's commit-shape check, in the chain's own words. It reads the product path off the
  project card, and refuses with exit 2 an input that names no change.
- A Codex run can run a product's gate in the macOS guest. The run makes the one gate call outside
  its sandbox by approval, and `core/tools/gate_suite.py` puts each command it starts back into a
  sandbox with the internet closed.
- `core/tools/check_record_privacy.py` runs from the pre-commit hook. It refuses a commit that adds
  a line naming the committing machine's home folder or login name to a record, which is a file
  under `system/projects/` or in any `docs/` folder.
- `core/tools/check_test_isolation.py` runs from the pre-commit hook. It refuses a commit whose test
  files read the machine they run on: the home folder, a private project's folder from a test that
  travels without it, or a real commit handed to git. The refusal says to fix those lines on the
  branch. A pinned Codex run's commits meet the git hooks too.
- Each test in KensaiApp's own suites runs with an empty home folder made for it, and the gate runs
  a product's suite on the host Mac with one too.
- `/bin/bash core/tools/doctor.sh` reports whether the machine has the six tools KensaiApp runs on
  (uv, git, podman, tart, gh and claude), each at its minimum version. It exits 1 when one is
  missing or too old, and `--help` lists the minimum versions.
- The instance root carries `.python-version`, `pyproject.toml` and `uv.lock`. Together they fix
  Python 3.14 and the exact pytest and pytest-xdist versions that `uv run --locked pytest
  core/tools/ core/launchers/` runs the suites on.
- `development-implementation` asks the chain's commit-shape check about its closing marker's body
  before it commits the marker, and answers each task the check names.
- `changelog-line` is a Content Editor skill that the change chain runs on a change's branch, after
  implementation and before code integrity. It writes the change's entry under `## [Unreleased]` in
  the `CHANGELOG.md` at the change's product path. It removes the `docs/what_left.md` entries whose
  whole want the change completes. A part-complete entry stays. Where the product path keeps no
  `CHANGELOG.md`, it writes nothing there and the step still finishes.
- This changelog. The entries of 0.1.0 to 0.4.0 moved into it from `RELEASE_NOTES.md`.
- **tracker17.** You can filter a project's task list by status, priority, assignee, label, due-date
  range or Overdue. Apply keeps your choices in the controls and in the page's address, and Clear
  shows every task again. A filter that matches nothing says so.
- **tracker17.** You can sort a project's task list by due date, priority, created time or title, in
  either direction, whether the list is filtered or not.
- **tracker17.** The All tasks page lists the tasks of every project, with a Project column and the
  same filter and sort controls a project's list has. Every page's header links to it.
- **tracker17.** A project's Summary shows its task counts by status and by priority, its Overdue
  count, its count of tasks with no due date, and each assignee's open tasks. Each status count,
  each priority count and the Overdue count opens the project's task list filtered to that one
  value.
- **tracker17.** You can delete a task from its page after you confirm. The task's comments go with
  it, and you land on its project with a line naming the task. Delete task and its confirmation are
  full-size controls.
- **tracker17.** You can rename a project from its Tasks view. The new name meets the same rules as
  a new project's name, and the project's tasks, comments and addresses stay as they were.
- **tracker17.** You can delete a project and all of its tasks after you confirm. You land on
  Projects with a line naming the project and how many tasks went with it. Afterwards the project's
  addresses show the not-found page, and an action sent for the project or one of its tasks changes
  nothing.
- **tracker17.** A second tracker started on the same saved data is refused with the line "The
  tracker didn't start, because another tracker is already running on the same saved data. Stop that
  one first, then start this one." The first tracker carries on, and a tracker that was killed
  doesn't prevent the next start. The setup instructions describe both.
- **tracker17.** `products/tracker17/docs/adr/` holds six new decision records, ADR-0011 to
  ADR-0016. ADR-0013 to ADR-0016 are in force, and they supersede ADR-0002, ADR-0005, ADR-0006 and
  ADR-0010. ADR-0011 and ADR-0012 are superseded by ADR-0014 and ADR-0015.
- **tracker17.** The repository's history carries every commit made to tracker17 since 0.4.0 was
  cut, so you can follow how KensaiApp builds an app, change by change and step by step. Its history
  before that is not published.
- **Front door.** Under the hood, a new guide for software and AI engineers, says how KensaiApp
  works: why, the change and the walk, how each change is isolated, context, the rules code holds,
  the layers, models and providers, languages, telemetry, satellites, and how KensaiApp is
  engineered.
- **Front door.** Background, a new page, says where KensaiApp came from, what inspired it and who
  made it.

### Changed

- The Bash approval hook approves a command that starts `core/tools/locked_python.sh` on the same
  terms as one that starts `python3`. When the command hands the runner inline code with `-c` or
  `-`, Claude Code asks about it instead.
- The `records-owed` row of `core/doctrine/flow/step_outcome_contract.md` § *The halts* states that,
  on a `full` card, the chain copies each named item the main checkout's companion does not hold
  open from the change worktree's companion onto the main checkout's, and commits it there, before
  it launches `product-docs`. It names the halts the chain gives when it cannot make that copy.
- `core/doctrine/flow/step_outcome_contract.md` § *The halts* has a `records-owed` row. It states
  when the chain reads a `records-owed` halt report from `specs`, `design` or `plan`, when it
  launches `product-docs` and starts the change again, and each halt that route can end in.
  `core/doctrine/setup/kensaiapp_structure.md` states that the chain answers such a report rather
  than only halting on it.
- The doctrine calls a project's "done" its finish line, in place of the Agari 上がり. The directional
  trailer for a project with no open station is `Finish-line:`.
- The doctrine names the `change`, `walk`, `product-docs` and `prd-and-finish-line` launchers in
  place of `chain-development`, `chain-change`, `chain-product` and `chain-agari`.
  `core/doctrine/setup/kensaiapp_structure.md` lists each old launcher path among its reference-only
  migrations, beside the path that replaced it.
- `core/doctrine/setup/kensaiapp_structure.md` names the two step tables
  `core/tools/chain_development.py --steps` takes `change`, for the `change` launcher, and `walk`,
  for the `walk` launcher. It states that the `change` launcher keeps its records as
  `chain-change-<project>-*` and the `walk` launcher keeps its own as `chain-walk-<project>-*`.
- `core/doctrine/engineering/languages/swift/environment.md` states that the gate reads the macOS
  guest's name and shares from the guest's login job, and that a gate's caller gives none. It also
  states that the gate stops every guest process running from a copy before it removes the copy.
- `core/doctrine/flow/step_outcome_contract.md` states that a saved-red note, `- Task <N> red saved
  as <commit> — <reason>`, counts as a task's red when the commit it names is a non-landing commit
  of that task, older than its landing, with a pause of the change between the two.
- `core/doctrine/governance/versioning.md` states that the entry a merge adds to a shell file's `#
  Version:` lines carries the merge's description without a change's key or a path into one of the
  instance's projects, the parts the vendor-neutrality check would report.
- The Python and shell toolchain packets under `core/doctrine/engineering/languages/`,
  `core/doctrine/setup/kensaiapp_structure.md`, `setup_scope.md` and `shared_core_instance.md` state
  that KensaiApp's hooks, launchers, skills' commands and test suites run on the Python that
  `.python-version` names, through uv and `core/tools/locked_python.sh`. The structure map states
  that a pin carries the root's `.python-version`, `pyproject.toml` and `uv.lock`.
- `core/doctrine/governance/records_name_no_machine.md` states that a record names no repository
  address either. No line names the `<owner>/<name>` of the repository the record is committed to,
  which its `origin` remote carries, and the file gives `<owner>/<repository>` to write in its
  place.
- `core/doctrine/setup/setting_up_a_project.md` states which part of the definition sequence each
  `Definition:` value walks and which setup seed it stamps, and that a no-code product is never
  `full`. `kensaiapp_structure.md` and `setup_scope.md` name the second seed template,
  `setup_seed_prd_and_finish_line_template.md`.
- `core/doctrine/flow/development_flow.md` § *The stages* has a row for `changelog-line`, the
  Content Editor step after implementation and before code integrity.
  `core/doctrine/flow/folder_state_handoff.md` and `step_outcome_contract.md` state that the step is
  done once its report is committed on the change's branch, whether or not it changed a product
  file. `core/doctrine/setup/kensaiapp_structure.md` § *The what-left file — the one place a product
  states what is still to build* states that `changelog-line` removes an entry on the change's
  branch, so the removal reaches `main` in the merge that carries the wanted thing. The `Merged in`
  line of a removal's commit names a commit on the change's branch at which the product does the
  wanted thing.
- `core/doctrine/setup/kensaiapp_structure.md` names `changelog-line` as the one run that removes a
  what-left entry, and no longer names `readme-status` or its row in the `build-idea` queue. § *The
  changelog* says a product's state is read from its `CHANGELOG.md` and its `docs/what_left.md`, and
  that a product keeps no release-notes file. `core/doctrine/README.md` says each change in
  `core/doctrine/` is recorded in its `CHANGELOG.md`.
- `core/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the machine it runs on*
  states that a test depends on nothing else of the machine it runs on. It names four more things a
  test may not depend on, each with what the test does instead: who runs it, the system's own tools,
  the system's terminal and the network. A table shows which of the section's seven rules the
  commit-time check and the guards that run while tests run each check, and the section says neither
  place checks the four new ones.
- The `walk` launcher's messages call its own walk `walk`, and name the `product-docs` or
  `prd-and-finish-line` walk that runs before it on a project with a definition.
- The `walk` launcher and build-idea read `full`, `prd-and-finish-line` or `none` from a card's
  `**Definition:**` line, and name those three in their refusals. The launcher prints
  `definition=prd-and-finish-line` for the PRD-and-finish-line walk. A card reading `prd-agari` is
  refused.
- On a project whose card reads `**Definition:** full`, a `records-owed` halt now copies each raised
  item the step wrote in the change's worktree onto the product's main checkout before
  `product-docs` launches, so the sweep can fold it. The item goes to the end of the companion's
  *Raised from downstream* section in one commit on `main`, and an item `main` already holds is not
  copied again. The walk stops without writing when that checkout does not have `main` out or the
  companion has uncommitted changes, and when the commit fails it puts the companion back as it was.
- The chain board and the KensaiApp panel name the `product-docs`, `prd-and-finish-line`, `change`
  and `walk` launchers. The panel's line for the change a walk is on is the change's title, with no
  label in front, and a change not opened yet reads `next change`. `.providers.toml.example` names
  the new launchers too.
- The gate reads the macOS guest's name and shares from the guest's login job each time it runs, and
  a plan names no guest. Every path the gate reports writes the home folder as `<home>`.
- Without uv, the runner's message names everything that stops (hooks, skills' commands and
  launches) and says that a commit the git hooks check is refused.
- A launch that makes a new pin prepares the pin's own environment with the source host's Python
  before it starts, through `locked_python.sh --prepare-pin`. It installs no package and downloads
  no Python. A failed preparation stops the launch before it is announced.
- The launch entry in `core/tools/pin_run.sh`, the launch helpers and the three kaizen launch
  scripts (`launch-audit.sh`, `launch-fix-author.sh` and `launch-apply-packet.sh`) run their Python
  through `core/tools/locked_python.sh`. `locked_python.sh --check <launcher>` is the one look for
  uv a launch makes at its entry.
- The `Containerfile` builds on `ghcr.io/astral-sh/uv:python3.14-bookworm-slim`, the Python the
  instance pins, in place of Python 3.13.
- Claude Code's hooks and the git hooks run through `core/tools/locked_python.sh`, on the Python the
  instance pins, rather than on the first `python3` the shell finds. A pin carries the root's
  `.python-version`, `pyproject.toml` and `uv.lock`, and a satellite's hook commands name the host's
  runner.
- A walk's notifications name it after its launcher, `walk chain` for the `walk` launcher's walk and
  `change chain` for the `change` launcher's.
- `core/tools/check_record_privacy.py` also refuses a commit that adds a line naming the
  repository's own address to a record. The address is the `<owner>/<name>` read off the
  repository's `origin` remote, when that remote is on a hosting service, in any letter case.
- The skills name the `change`, `walk`, `product-docs` and `prd-and-finish-line` launchers in place
  of `chain-development`, `chain-change`, `chain-product` and `chain-agari`.
- `development-specs` runs every rule a spec calls unchanged against the change's base commit and
  records the result in Verified Claims. A rule that does not hold at the base is restated.
- `nemawashi-retire` reads a folder seed's paths off the index. When its commit is refused only over
  files the retire itself moved, it declares them and commits once more.
- `development-implementation` saves a task's failing tests under `— red`, whatever the reason for
  saving them. A red that an earlier run saved under another label gets a saved-red note in place of
  a rewrite. A pause names the last task that landed.
- The skills that write a record into a change folder, and the plan's instruction template, point at
  the rule that a record names no machine.
- `stations-from-seed` reads each test a station's bar requires to fail today against the product's
  code, and confirms that the defect can make the test fail.
- `shukuba-refine` also reads the `change` launcher's record when it checks that no walk is in
  flight on a change.
- The skills that write a record, and the plan's instruction template, state that a record names no
  repository address. That address is the `<owner>/<name>` of the repository the record is committed
  to.
- `project-setup` asks how much is written down before the work starts. Software offers everything,
  just what it is and when it's done, or nothing; a product without code offers the last two. Under
  nothing, setup asks no product questions, writes no answer files and starts no walk.
- `project-stamp` stamps the setup seed the card's `Definition:` names: `full` the whole definition
  chain, `prd-and-finish-line` a seed that ends at the finish line, and `none` no seed. It refuses
  `--type no-code --definition full`, and a no-code product defaults to `prd-and-finish-line`.
- `stations-from-seed` reads the product's SDD when it has one. Each station takes a whole slice,
  and a station that takes only part of one is cut only together with an item raised on the SDD's
  companion asking for the slice to be split. A product with no SDD is cut as before.
- `dependency-repair` runs the commit builder's changelog check, `merge --check-only`, on each of
  its merges to `main` before any merge lands. When one check refuses, it merges nothing. Each merge
  carries a `CHANGELOG.md` entry that the skill writes on the branch, or a `--user-invisible` reason
  that the paths the branch changes decide.
- `changelog-line` writes a change's entry in the `CHANGELOG.md` of each product path the change's
  branch changes, not only in the one at the change's own product path. A change to a root file a
  fresh clone gets is logged in `core/tools/CHANGELOG.md`. It still removes what-left entries at the
  change's own product path only.
- `test-driven-development` no longer ranks a real collaborator above a fake for a unit test, and
  names the testing doctrine and the product's language guide as the standard its tests meet.
  `development-code-integrity` checks code against the language guide, `arch_defaults.md` and
  `testing_doctrine.md`, and repairs code that builds its own collaborators, or a unit test that
  touches a real resource, instead of passing it. `development-implementation` brings a module it
  edits up to that standard in the same change. `development-design` and the plan's instruction
  template state each new test's layer and the fakes it hands in. The `test-driven-development`
  references hand a collaborator in instead of patching the module that holds it, and the
  deferred-decisions template no longer counts those two conflicts as a packet departure.
- **tracker17.** A start on saved data the tracker can't read no longer stops. The tracker prints
  one line saying so in its terminal, and every address shows one page that says the same thing,
  with no links and no controls. The start and the page change nothing in the saved data. The line
  and the page write a byte of the path that isn't text as `\x` and its two hex digits. The setup
  instructions describe the line and the page.
- **tracker17.** The setup instructions' section on what the start prints names all three lines a
  start can print. It says which two mean the tracker is running and which one means the start has
  stopped.
- **tracker17.** The README's account of how tracker17 is built says that uv makes the tests'
  virtual environment. It cites ADR-0013 for the standard-library rule, and it points at the
  decision records through their index rather than by a count.
- **tracker17.** The README's Status section lists the filters, the sorts, the All tasks page, the
  Summary, and deleting and renaming as built, and says that nothing the tracker was defined to do
  is left to build. `products/tracker17/docs/what_left.md` says that nothing is left to build.
- **tracker17.** `products/tracker17/docs/PRD.md`, at version 8, states that tracker17 is public,
  shipped as an example in every KensaiApp release from v0.1.0.
- **tracker17.** `products/tracker17/docs/SRS.md`, at version 7, carries the PRD's corrected
  statement that tracker17 is public, as a note that sets no requirement.
- **tracker17.** `products/tracker17/docs/UXD.md`, at version 11, states where the page shows the
  line for a refused move when a filter leaves the task off the list. It does the same for the line
  for a move that didn't happen.
- **tracker17.** `products/tracker17/docs/CONTENT.md`, at version 21, adds the term "killed" for a
  tracker ended by force and the term "this start has stopped" for a refused start. It adds the
  words for a start on saved data the tracker can't read, and one form for a path the tracker
  prints. A row's controls end their accessible names with the row's number on the list, and a
  project's deletion counts its tasks and not their comments.
- **tracker17.** `products/tracker17/docs/fdr.md`, at version 6, states how the tracker behaves on
  saved data it can't read. It also says that the README's opening paragraph names both of
  tracker17's purposes, and that the prerequisites name the tool the test suite needs. A return to a
  confirmation shows what the saved data allows, and a filter or sort value no control can hold is
  refused.
- **tracker17.** `products/tracker17/docs/SDD.md`, at version 19, defines a submission as a `post`
  form and a `get` form as a read. It answers every page that shows a pending confirmation with 202,
  sets up the test suite with uv, and states how the tracker serves saved data it can't read.
- **tracker17.** `products/tracker17/docs/nfdr.md`, at version 24, follows ADR-0011 to ADR-0016. It
  names the tests behind deleting a task and a project, runs both test suites through uv, and states
  how a review meets the dependency checks.
- **swe-benchmark-poc.** The `README.md` says each change in this folder is recorded in its
  `CHANGELOG.md`.
- **Front door.** The README is written anew, to say what KensaiApp does rather than how. It covers
  the software factory, its coding standards and practices, the finish line and the route, the
  commands that walk a project, the panel, one instance with several projects, installation, the
  human in the loop, the interactive session, the examples and what is built with KensaiApp, its
  purpose, its limits and what is being worked on. How it works moves to Under the hood.
- **Front door.** What is in it replaces How it works, and keeps only how the work is decided.
- **Front door.** The how-to gives each task one line, then how to do it in a session and from the
  terminal. It takes the operations guide's tasks, and a new entry, How to run KensaiApp's own
  tests, says what the suite needs and what to expect.
- **Front door.** The glossary calls a project's "done" its finish line, and adds the changelog line
  and CHANGELOG entries.

### Removed

- `core/doctrine/setup/kensaiapp_structure.md` no longer allows a change-pipeline step a launcher of
  its own, in a folder nested below the change pipeline's launcher. Each step starts through the
  skill launcher.
- The `build-idea` queue no longer runs `readme-status` after it closes a reached station, and
  `.providers.toml.example` no longer lists a `readme-status` row. A `.providers.toml` that still
  lists one does not stop the queue.
- The `readme-status` skill is removed, so `launcher.sh readme-status <project>` no longer starts a
  run. `shukuba-refine` no longer writes a `readme-status` row in its `## Next moves` table.
- `RELEASE_NOTES.md`, which this changelog replaces.
- **tracker17.** The `README.md` no longer has a Status section listing what the tracker does and
  the commit each thing came in with. In its place, it says each change is recorded in
  `CHANGELOG.md` and what is left to build is listed in `docs/what_left.md`.
- **Front door.** The operations guide. Its tasks are in the how-to, and the rest is in the README
  and Under the hood.

### Fixed

- The `walk` launcher writes its end hooks so that a core path holding a tab or a newline stays one
  word, and the next walk starts.
- `test_suite_map.py` passes in a clone of this repository, which holds a `.github/` folder. The
  suite map matches `.github/**` and runs no suite for it, as for `docs/**` and `about/**`.
- `test_gate_suite.py` no longer fails by timing on a machine where the consumer of a pipe exits
  before its producer writes. A pipe in `gate_suite.py` whose producer is ended by a broken pipe,
  because its consumer failed first, now reports the consumer's status in place of `-13`.
- Nine tests in `core/tools/` no longer fail on a Linux machine that has no Python at
  `/usr/bin/python3`, or no `npx` and `node`. The pin-preparation tests in `test_locked_python.py`
  and `test_pin_run.py` run on the suite's own Python, and the skill-launcher dry run in
  `test_chain.py` puts stand-ins for the programs a skill requires on PATH.
- An approved Codex gate runs its test commands without adding a second sandbox, allowing
  localhost-based test setup to execute. Codex still requests approval for the gate invocation.
- A product's browser suite that the gate runs on the host Mac finds Playwright's browsers. The
  empty home keeps `PLAYWRIGHT_BROWSERS_PATH` at its default unless the caller set it.
- Before the gate removes a copy of a product in the macOS guest, it stops every process running
  from that copy, with each one's direct children. It says on standard error how many it stopped.
- The `build-idea` queue counts a journey move as landed only once the move is in the instance's
  last commit, not when it shows on disk. That covers a retire, a station close, a pick, a route cut
  and a docs cut.
- The chain accepts a task's red that an earlier run saved under another label when a saved-red note
  names it. The named commit must be a non-landing commit of that task, older than its landing, with
  a pause of the change between the two.
- `core/tools/locked_python.sh` refuses by name a root that holds no `pyproject.toml`, since that
  root is not a KensaiApp instance.
- A walk started from a checkout whose path holds a space no longer ends `no_runnable_command`. The
  chain keeps the core's path as one word in the launch commands it builds.
- The chain engine advances each launch once. Starting, advancing and stopping a walk each hold a
  lock on its state file, and two saves made at once both complete.
- A Codex run sets `UV_CACHE_DIR` to a folder its sandbox can write, so the runner no longer exits 2
  inside every Codex step.
- `commit_builder.py merge --bump` writes a shell file's `# Version:` note without the parts the
  vendor-neutrality check would report, such as a change's key. A merge's description can no longer
  turn `main` red through that note.
- `changelog-line` writes its report with no `version:` line, so the change chain's changelog step
  commits again. Each report had copied its template's marker, and the commit builder refuses a new
  file whose marker is not `1.0.0`.
- **tracker17.** A start on readable saved data whose path holds a byte that isn't text prints its
  ready line and serves. The line writes that byte as `\x` and its two hex digits.
- **tracker17.** Ctrl-C pressed after the ready line, before the tracker begins serving or while it
  closes down, stops the tracker quietly, as Ctrl-C does while it serves.
- **tracker17.** On the People page, the line shown after you set a name that holds `{` or `}` shows
  the name as you typed it, whether the name was saved or not.

### Security

- The Bash approval hook, `.claude/hooks/development-bash-approve.py`, stops approving commands
  whose effect it never read, and Claude Code asks about each of them instead. They include an awk
  or sed program that can run a command or write a file, an unquoted heredoc carrying a
  substitution, a git subcommand outside an allowed list, an `rg` option outside an allowed list, a
  `case` branch's command, and a quote or escape the shell reads differently from the hook. Any read
  of a `.env` file, or of a credentials folder such as `.aws` or `.config/gh`, is asked about too,
  except listing the key names in `~/.env`. The hook's header states that it does not guard the
  process environment.
## [0.4.0] - 2026-10-25

### Upgrading from 0.3.0

- If you set up a clone of an earlier release, add `security = "claude"` under `[steps]` in your
  `.providers.toml`, as `.providers.toml.example` now has it: a step with no entry is refused by
  name.

### Added

- A new step in every change, Security, between Prove and Audit: the senior engineer runs the
  product's dependency audit and reads the change's code for security holes. It fixes what its rules
  allow, writes an exception for an advisory the product does not reach, and reports the rest for the
  PM. It stops the walk only when a fix needs a move it may not make. It is a first iteration.
- `dependency-repair`: when a product's main branch turns red with no commit behind it, because its
  dependency audit reads an advisory published since the last green run, the chain repairs it once on
  a branch and merges it before it stops the walk.
- A new stop, `environment-not-ready`, when a test environment cannot install the product's languages
  or dependencies, before any test runs.
- The panel shows how long a walk and its step have run, and which task of the plan the build is on.
- **Front door.** A new guide, How it works: the three checks on a change, where what they find goes,
  the PM's review of the route, the two kinds of finding, when a walk stops for you, and what a change
  costs.

### Changed

- Where a product's CI runs a matrix, each version gets its own test container.
- `--gate-owners-mac` carries from a walk to the queue after it, and `build-idea` takes it.
- `seeds-from-idea` runs in a session, from the `principal-pm` group, and has no launcher. An idea
  arrives as a brief you confirm, with the files it rests on quoted and checked.
- `ad-hoc-plan` starts from a brief you confirm, and every run leaves a report beside it.
- **Front door.** The pipeline in the README and the overview diagram show the Security step.
- **Front door.** The audit is described as what it is: a check of how well each of KensaiApp's steps
  did its job, not of the product, which is why it does not stop a change.
- **Front door.** What KensaiApp does not promise is said more plainly, and the README says it may
  support other workflows with the right adjustments.
- **Front door.** ka-telemetry's entry links what building it cost.

## [0.3.0] - 2026-10-22

### Added

- The panel shows each project's route as a tree.
- A walk's gates stop before implementation when a product still owes a decision on where its tests
  run.
- **Front door.** The README carries a version badge.
- **Front door.** A new README section, Built with KensaiApp, lists ka-telemetry.
- **Front door.** The how-to guide names the check to run after a Python upgrade, and the stop a walk
  makes when a product owes that decision on where its tests run.
- **tracker17.** A task in `todo` or `in-progress` has a `cancelled` move on its list row and its
  page. The first press opens a confirmation in place, and only confirming saves the move.
- **tracker17.** The timed run covers a status move at 1,000 tasks of 20 comments each.

### Changed

- Telemetry and the context cap run on [ka-telemetry](https://github.com/eyalgo/ka-telemetry), an
  open-source package KensaiApp built, on PyPI as `ka-telemetry`. The package is installed once into
  `~/.kensaiapp/venv`, and `.telemetry.env` names its command.
- **Front door.** The Python badge reads 3.13+.
- **Front door.** Getting started lists pytest and pytest-xdist in step 1, with their install
  command. Setting up your first project is step 4, and the two optional steps, the panel and
  telemetry, follow it.
- **Front door.** Telemetry's setup moved to a new how-to section, How to collect telemetry.
- **tracker17.** A move pressed on a page whose task has since changed status saves nothing, and the
  page says the status has changed and which moves it now allows.

### Removed

- The bundled telemetry receiver and its settings script. ka-telemetry takes their place.

### Fixed

- **tracker17.** Going Back in the browser after confirming no longer brings the old confirmation
  back to life.

## [0.2.0] - 2026-10-19

### Added

- **tracker17.** A task can be moved through its status workflow.

### Changed

- **Front door.** The README is reordered for a first-time reader: what KensaiApp is, who it is for,
  how one change moves, how the work is kept in check and how to start, with an overview diagram and
  one shipped change walked through its files.
- **Front door.** The reference material moved, word for word, into two new guides, the architecture
  overview and the operations guide.

## [0.1.0] - 2026-10-19

### Added

- The first release: the shared core, the roles, the skills, the tools, the launchers, the hooks and
  the templates a fresh clone needs, with two example projects, tracker17 and swe-benchmark-poc.

[unreleased]: https://github.com/eyalgo/kensaiapp/compare/v0.8.0...HEAD
[0.8.0]: https://github.com/eyalgo/kensaiapp/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/eyalgo/kensaiapp/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/eyalgo/kensaiapp/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/eyalgo/kensaiapp/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/eyalgo/kensaiapp/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/eyalgo/kensaiapp/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/eyalgo/kensaiapp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/eyalgo/kensaiapp/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/eyalgo/kensaiapp/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/eyalgo/kensaiapp/releases/tag/v0.1.0
