---
version: "2.12.0"
---

# The Flow — the change pipeline

*One change enters, runs the stages on a blackboard, and merges — advancing the project toward
its finish line. This file represents the flow: the loop and the stages. How state passes between stages
is the handoff (`folder_state_handoff.md`); how a step reports its result to the orchestrator is
the outcome contract (`step_outcome_contract.md`).*

## The loop
1. A change is placed as a **Tobiishi** in the project.
2. **The chain** (`core/launchers/change/launcher.sh <project>` → `core/tools/chain_development.py`) is launched on the project.
3. The **branch is opened**, and all work lands there. The PO opens it at Stage 1. On a small change,
   which runs no Stage 1, the chain opens it before Stage 5.
4. The flow runs and **ends with the PM merge**.
5. The **PM seals the Tobiishi** — records the result and moves `<key>/` to `journey/tobiishi/trail/`
   on the branch, *then* merges, so the seal rides into `main` (2 commits/change: open + sealed merge).

## The stages

The chain sequences the stages — roles never route. Stage order is a fixed linear
sequence; it starts a step once the previous run has ended and its artifact is on disk, and it reads
the outcome off disk (`step_outcome_contract.md` § *The chain's on-disk transport*), not from a
returned message.
Every iteration change is classified on two axes — Category × Behaviour
(`change_classification.md`): Category drives routing, Behaviour drives the mechanism.

The `fdr.md`, `adr/` and `nfdr.md` the stages below read are written **before** any of this, in the
**foundation step** — stations of the setup seed, after the SDD, where the card's `Definition:` is
`full`, and written after setup for any other product, in conversation or self-answered as the owner decides.
`<CORE>/doctrine/setup/setting_up_a_project.md` § *The foundation step* owns who authors each and what
each is written from; this file does not restate it.

### Iteration (every change, whatever its Category)
| Stage | Role | Skill | Reads | Writes |
|---|---|---|---|---|
| 1 | Product Owner | `development-specs` | `fdr.md` + the Tobiishi | `change_spec.md` |
| 1r | Product Owner | `change-blind-review` | `change_spec.md` + `change_request.md` + `deferred_decisions.md` when the change holds one + the product's records in `docs/` and `docs/adr/` | `spec-review.md`, committed in the change folder, with its `**Spec digest:**` and `**Findings:**` lines |
| 1f | Product Owner | `development-specs` (its fold run) | `spec-review.md` + each document its `**Read:**` line names, `change_spec.md` always among them | `change_spec.md`, each finding fixed in it or answered there, with its `**Review folded:**` line |
| 1a | QA | `red-behaviour` | `change_spec.md` + `change_request.md` + the product's `docs/nfdr.md` (its way in) and `docs/fdr.md` + the scenarios under the product's `.behave` | the change's scenarios under `.behave`, committed as its red, and `qa_record.md` |
| 2 | Architect | `development-design` | `change_spec.md` + `adr/`/`fdr.md`/`nfdr.md` + `SDD.md` § 3 | `change_design.md` with its `Publishes text:` and `Needs a plan:` lines |
| 3 | Tech Lead | `development-plan` | `change_spec.md` + `change_design.md` + `adr/`/`fdr.md`/`nfdr.md` + `SDD.md` § 3 | `tl_instruction.md`, only when `change_design.md`'s `Needs a plan:` line reads `yes` (below) |
| 4 | Content Editor | `development-content` | `change_spec.md` + `change_design.md` (its `Publishes text:` line) + `CONTENT.md` + the writing bar | `change_text.md` |
| 5 | Developer | `development-implementation` | each task's slice of `tl_instruction.md`, `change_design.md` and `change_spec.md`, handed by `core/tools/kensai/entrypoints/task_slice.py` + `change_text.md` when Stage 4 ran + `SDD.md` § 3 + `project.md` (execution context). On a small change: `change_request.md` in place of the slices. On a change whose design reads `Needs a plan: no`: the unit's slice of `change_design.md` and `change_spec.md` | code, and the closing marker |
| 6 | Content Editor | `changelog-line` | the implemented work on the branch (its commits and product diff) + `change_spec.md` + `change_design.md` + the product's `CHANGELOG.md` and `docs/what_left.md`. On a small change: `change_request.md` in place of `change_spec.md` and `change_design.md` | the entry under `## [Unreleased]` in the product's `CHANGELOG.md`, the what-left file reduced of the wants the change wholly completes, and `changelog-report.md` |
| 7 | Senior Engineer | `development-code-integrity` | Stage-5 code + `change_spec.md` + `SDD.md` § 3. On a small change: `change_request.md` in place of `change_spec.md`, the six clauses of § *The small lane* for its lane check, and the product's definition documents (FDR, NFDR, SDD, ADR records, `DESIGN.md`, `CONTENT.md`) for clause 6. On a change whose design reads `Needs a plan: no`: `change_design.md` as the primary intent, and for the deferral checks in place of `tl_instruction.md` | `code-integrity-report.md` |
| 7q | the chain (a program step, no seat) | `code-quality` — no skill, role or provider | the checked-out product's tracked source, selected by its `code-quality.json` (else, for the instance's own machinery outside `products/`, the instance root's; else core's default), and the tools manifest that configuration names | `report.json`, `summary.md` and `completion.json` under the primary instance's ignored `system/logs/code-quality/<project>/<key>/<identity>/` |
| 8 | Senior Engineer | `development-security` | the Stage-7 code | `security-report.md` (its `Security:` line) |
| 9 | PM | `tobiishi-seal` | the change key + the close's record, when the close handed one | take `main`'s advance, then seal (result + move `<key>/` to `trail/` on branch, with `close_verdict.md` when the close handed a record) + `--no-ff` merge to `main` |

A small change runs this table less Stages 1, 1r, 1f, 2 and 3 and the audit, as § *The small lane* places each stage.

**Stage 7q is a program step: the chain runs it, and no model, skill, agent or provider starts.** It runs once, directly after Stage 7 and before Stage 8, on every change: the full lane, the small lane and a change entered through `walk`. It measures the product the path tool resolves for the change, not the instance, and it commits nothing. It reads the product's own `code-quality.json`. A product inside the instance that holds none is read by the instance root's, and where that is missing too, or the product is outside the instance, the step reads the default that ships with core, `core/templates/code-quality/code-quality.json`, and its manifest beside it, and measures the product's own checkout by them. Its command, its report schema and each measure's counting definition belong to `core/tools/kensai/entrypoints/code_quality.py` and `core/tools/kensai/domain/code_quality/`; this file does not restate them. The same command is what a generated product owns as its standalone command and CI job. A measurement stands as evidence for a resume only when it is complete, nothing failed it, no production file's size went unmeasured where the setting is `"fail"`, and it matches the selected files' contents, the change's base, the scope configuration, the runner and the analyzer and runtime identities. A resume after such a measurement, with identical inputs, measures nothing again, and a changed input, a missing report or an earlier failure measures again. Findings (function size, complexity, duplication, ShellCheck diagnostics) never fail the step. Where the product's `code-quality.json` sets `"size_budget": "fail"`, a production file or a test file over its budget fails the step when the change touched it and left it with no fewer counted lines than at the change's base, the merge base of `main` and the change branch, a file the base does not hold counting 0 there. That is the size guard's rule, and the step and the guard call one judgment for it (`developer_standards.md` § *One job, within a budget*). A file over its budget that the change did not touch is listed without failing, and so is every file over its budget where the setting is `"report"`. The standalone command measures no change, so there every file counts as one the base does not hold. In front of the step's measurement, the chain judges the change branch by the size guard and the moved-tests check, as the branch's merge into `main` will be judged, and sends a refusal back to the developer once. A `code-quality.json` with no `size_budget` setting, or with any other value, fails the step before anything is measured. What a run leaves open is told apart by kind:

- **A required analyzer that is not installed** fails the step and halts the walk at `code-quality`, except on a walk run with `--gate-owners-mac`, where it does neither. Each measurement it would have made is reported as not measured because the tool is not installed, never as zero or clean, and the report's outcome says the measurement is incomplete. Installing the tool changes its identity, so the next run measures again.
- **Output an installed analyzer returned for one file that its checks reject** (a clone range whose end comes before its start, a function at a place the file does not hold) does not fail the step, unless it leaves a production file's size not measured where the setting is `"fail"`. That fails the step, except on a walk run with `--gate-owners-mac`. The affected file's measure is reported as not measured because the tool output is invalid, at information level, naming the tool, its version, the file and the defect. The run stays complete. Its evidence is reusable unless a production file's size went unmeasured where the setting is `"fail"`.
- **Any other failure** (a version that mismatches its pin, a parse failure, a timeout, output that is malformed or partial for the run as a whole, a report that cannot be written) halts the walk at `code-quality`, and Stage 8 does not start.

**Stages 1r and 1f run only while the spec owes them.** One reading, `spec_owed` in `<CORE>/tools/seed_route.py`, takes the change folder's `change_spec.md` and `spec-review.md` on the change branch and answers that the review is owed, that the fold is owed, or that nothing is. The review is owed when the folder holds no review, or holds one that does not describe the spec as it stands. The fold is owed when the review describes the spec and raised findings. Nothing is owed when the spec is already folded against the review, or when the review describes the spec and raised none. `seed_route.py` § THE SPEC'S OWED MOVE states the order of those readings and what counts as a finding. When the walk reaches either stage, the chain launches its run only while its move is owed. Otherwise it passes the stage with no launch and records what it read: `spec-review passed — **Review folded:** <hash>` or `spec-review passed — spec-review.md describes change_spec.md` for Stage 1r, and `spec-fold passed — **Review folded:** <hash>` or `spec-fold passed — **Findings:** none` for Stage 1f. `<hash>` is the value on the spec's `**Review folded:**` line. Stage 1r counts as landed only once `spec-review.md` is committed in the change folder on the change branch, so the review is sealed into `trail/<key>/` with the change. Stage 1f counts as landed once the spec owes nothing. A run of either stage that ends without its landing halts the walk at that stage, so a fold run that refuses halts the walk at Stage 1f, and the walk does not go back to Stage 1r. A finding never halts the change. The fold is one round, and a folded spec is not reviewed again. A change already past these stages on disk is never entered at either one, even where a move reads as owed. What places it past them is evidence a later stage's run left: QA's committed record, `change_design.md`, `tl_instruction.md`, `change_text.md`, the developer's closing marker, the changelog, integrity or security report, an audit's findings, or the sealed folder. A stage the walk passed with no launch is not such evidence. No audit run is added for either stage.

**Stage 1a runs only where QA's step applies.** It applies to a change when the project card on `main` reads `**Behave:** behave` and the change's spec reads `**Behaviour:** changing`. QA's step never applies to a small change. On a small change the walk passes the step with no launch whatever the card and the request say, and records `red-behaviour passed — Lane: small`, so `no-way-in` never halts a small change (§ *The small lane*). On every other reading the walk passes the step with no launch, records `red-behaviour passed — <the line that decided it>`, and launches Stage 2. Where the step applies and the product's NFDR records no way in, the walk halts `no-way-in` before any launch. Otherwise QA writes the change's scenarios, commits them as its red and commits `qa_record.md`. Where the recorded way in reaches none of the behaviours the change adds, changes, or touches and keeps, QA writes no scenario and makes no red commit, and commits `qa_record.md` alone as a no-reach record, whose `No reach:` line says why. The chain then asks one verdict, which runs `uv run --locked behave` on a throwaway copy of the code before the change, and the stage passes when it accepts the red. The same verdict passes the stage on a no-reach record it accepts, and the walk records `red-behaviour passed — "<the No reach: line>"` and launches Stage 2. When the verdict answers that `main` is red, the chain launches `dependency-repair` in place of halting. A run that ends with neither a red commit nor a no-reach record the verdict accepts is run once more, and every other refusal halts (`step_outcome_contract.md` § *The halts*). A change already past Stage 1a on disk is entered there only while an ask it accepted has not yet returned to the step that asked. Two later seats may each send the walk back to this stage once, and must say why: the developer, from `implementation`, and the Architect, from `design`. An ask is a reason the run leaves, uncommitted, at the place the chain's `--qa-ask-place <key>` command prints, and the chain answers it when that run ends, before it judges the step's own evidence. An ask is turned down when it comes from any other step, when the walk passed this stage with no QA launch, when it gives no reason, or when its seat already had an ask accepted, and the walk then goes on as if no ask had been left. An accepted ask runs this stage again and nothing else, judged by the same verdict, and only QA's commits made after the ask count as its red. A no-reach record passes the re-run only when a commit made after the ask changed it. Once the verdict accepts that red or that no-reach record, the walk returns to the step that asked, and after the developer's ask the plan written before it stands. A re-run that passes on a no-reach record records `red-behaviour passed — "<the No reach: line>" — back to <asker>`. QA's step runs at most six times on one change, counted across all its walks, and the walk halts `qa-runs-spent` rather than start a seventh run. Each seat's skill makes that seat's ask. No later stage reads QA's files, and the audit does not cover this stage.

**Stage 3 runs only when the design says the build needs a plan.** The architect writes a
`Needs a plan:` line in `change_design.md`, after its `Publishes text:` line, and the chain reads its
first word when the walk reaches the step. `yes` runs the step once: the Tech Lead writes
`tl_instruction.md`. `no` passes the step with no launch, records `plan passed — Needs a plan: no`, and
leaves no `tl_instruction.md` on the branch. A line that is missing, or whose first word is neither
`yes` nor `no`, halts the walk before any launch, with the reason `missing-plan-verdict`. A change
already past Stage 3 on disk is never entered there. A walk started on a change whose design reads
`Needs a plan: no`, before its implementation has landed, enters at Stage 3 and passes it. On such a
change, Stages 5, 6, 7 and 9 read `change_design.md` where they read `tl_instruction.md`, or read
nothing in its place, and none of them halts for the missing plan. The audit runs no
`development-plan` audit for it. What the walk does with a change whose design reads both
`Needs a plan: no` and `Publishes text: yes` is not yet decided, and the owner rules it.

**An ask of the architect sends the walk back to Stage 2, once on a change, for an import cycle between parts.** Two seats may each ask: the developer, from `implementation`, and the Senior Engineer, from `code-integrity`. A seat asks when the cycle check fails on an import cycle whose modules lie in two or more parts, because such a cycle is topology and not the asker's to break (`<CORE>/doctrine/engineering/languages/developer_standards.md` § *Topology and layout*). An ask is a reason the run leaves, uncommitted, at the place the chain's `--architect-ask-place <key>` command prints. Its reason names the parts the cycle runs through and each import that closes it. The run ends at the ask. It makes no commit after the ask and writes no `halt_report.md` for it. The chain answers the ask once, when that run ends, before it judges the run's own evidence. It turns the ask down when the ask comes from any step other than `implementation` and `code-integrity`, when the change's lane runs no design step, or when the ask gives no reason. The walk then records `<step> asked the architect — turned down: <why>` and goes on as if no ask had been left. The chain accepts one ask of the architect on a change at most. A later ask, from either seat, is turned down, and the walk halts `cross-part-cycle-remains` at the step that asked and launches nothing. An accepted ask is recorded as `<step> asked the architect — <reason> — running design again`. Stage 2 then runs again as an amendment of `change_design.md`, given the ask's reason. Stage 3 runs or passes as the amended design's `Needs a plan:` line decides, and where it runs it amends `tl_instruction.md`. The walk then returns to the step that asked and records `<last step run> landed — back to <asker>`. No other stage runs between the ask and the return. The amended design keeps the first words of its `Publishes text:` and `Needs a plan:` lines. An amendment counts as landed only when a commit made after the ask changed its file. A re-run that leaves its file unchanged since the ask, or that changes either first word, halts the walk `no-amendment`. Whether an ask was accepted, which seats asked, and how each ask was answered are kept per change, across every walk of it. A walk entered while an accepted ask has not yet returned to its asker enters at the step that ask owes. When one run leaves both an ask of QA's step and an ask of the architect, the chain answers the ask of the architect first. When that ask is accepted, the ask of QA is turned down as `<step> asked QA — turned down: an ask of the architect from the same run was accepted`, and the seat's ask of QA stays unspent. When the ask of the architect halts the walk, the ask of QA is turned down as `<step> asked QA — turned down: the run's ask of the architect halted the walk`. When the ask of the architect is turned down, the ask of QA is answered as Stage 1a states. Each seat's skill makes that seat's ask.

**Stage 4 runs only for a change that publishes text.** The architect writes a `Publishes text:` line in
`change_design.md`, and the chain reads its first word when the walk reaches the step. `yes` runs the
step once: the Content Editor writes `change_text.md`, and the Developer places that text and writes none
of its own. `no` passes the step with no launch, and a resume finds it done. A line that is missing, or
whose first word is neither `yes` nor `no`, halts the walk before any launch, with the reason
`missing-text-verdict`. A change already past Stage 4 on disk is never entered there. A small change has no `change_design.md`, and the walk reads no `Publishes text:` line for it. It passes the step with no launch and records `content passed — Lane: small`, so `missing-text-verdict` never halts a small change.

**Stage 6 runs for every change, whether or not Stage 4 did.** `changelog-line` is a separate capability
of the Content Editor from `development-content`: Stage 4 writes the words one change publishes, and
Stage 6 keeps the product's changelog and what-left file true to what the change built. It runs on the
change's branch once Stage 5 has landed. On a small change it judges what was built from `change_request.md` and the branch, because no spec, design or plan is written. The walk counts it done when its `changelog-report.md` is
committed on that branch, whatever the run changed in the product (`step_outcome_contract.md`). The
audit still covers the five producers it covered before this stage existed, and not this one.

**The close runs after Stage 8, before the audit and Stage 9, and launches no run.** On a small change, which runs no audit, it runs between Stage 8 and Stage 9. In every walk that reaches the audit or Stage 9, the chain runs the close before it launches the first of them, and no walk takes the close's verdict or its record from an earlier one. The close is the one step that runs the change's whole suite, the command the project card's `Test command:` names, and it runs it once. It checks three things in order, and the first stop ends it.

First, on a project card on `main` that reads `**Behave:** behave`, the close reads the commits of the change branch in the product's repository. A commit carrying `Role: Developer` that changed anything under the product's `.behave` stops the walk `close-refused`, and nothing runs. Two other stops end the close here, before any whole-suite run, and nothing runs after either. A path tool that cannot resolve the change's product stops the walk `behave-unavailable — <the path tool's message>`. Git that cannot list the paths a commit of the change branch changed stops it `behave-unavailable — git could not list the paths commit <short sha> changed in <repo>`.

Second, on a card on `main` whose `Test command:` names a command, the chain makes one run of it through the gate tool. The run issues the command on `main`'s card, the same value the close read to decide that a suite exists. Where the run acts on a `Dependencies command:`, in a container or the macOS guest, it acts on the one `main`'s card names, and it runs none where that card names none. What the change branch's copy of the card says on either line changes nothing. The run is made at the change branch's tip, in a throwaway copy of the product's repository placed beside the product's worktrees. It is made whatever the card's `**Behave:**` line and the spec's `Behaviour:` line say, on both lanes, and whether or not the card names a unit-tier command. Its environment is the one `<CORE>/doctrine/engineering/languages/README.md` § *Gate environment defaults* decides for the product, from the gate environment inputs the change recorded: the plan's, or the developer's `gate_inputs.md` on a change with no plan written. On a walk started with the owner's ask, the run is made on the owner's Mac and reads no inputs. The run passes only when it was issued, every environment it declared was ready, and it exited `0`. A run that declared any environment not ready stops the walk `environment-not-ready`. A run that issued no command stops it `suite-unavailable`. A close that cannot make a run stops it `suite-unavailable` too: the card on `main` cannot be read or has no `Test command:` line, the branch has no commit in the product's repository, the product's paths cannot be resolved, the recorded inputs are missing or malformed, or the copy cannot be made. On a card reading `**Behave:** behave`, a path tool that cannot resolve the product at the first check stops the walk `behave-unavailable` there, before any whole-suite run. A branch with no commit in the product's repository is `suite-unavailable — no branch <key> in <repo>` on any card whose `Test command:` names a command, a `**Behave:** behave` card included. On such a card no run is made and Behave does not run. Any other run that did not exit `0` stops it `close-suite-red`, whatever `Deferred:` lines the developer's closing marker carries. On a card reading `Test command: none` the close makes no run and passes this part.

Third, on a card that reads `**Behave:** behave`, the chain runs `uv run --locked behave` over every scenario under `.behave`, in a throwaway copy of the change branch's tip, whatever the spec's `Behaviour:` line says. This part passes only when Behave reports at least one scenario and every reported scenario `passed`. Any other status stops the walk `close-red`, and so does a report naming no scenario. No report at all stops it `behave-unavailable`. On a card reading `Test command: none`, a branch with no commit in the product's repository stops the walk here, `behave-unavailable — no branch <key> in <repo>`. The close reads a report the way Stage 1a's verdict reads its run on the code before the change, and it reads no QA record, no QA commit and no note.

`step_outcome_contract.md` § *The halts* names what each stop carries. A stop ends the walk at once: the close is not retried, QA's step is not run, `dependency-repair` is not launched, and neither `development-audit` nor Stage 9 runs. No step waits on another walk for the run, and nothing raises the suite's own hang limit for it. The close commits nothing and needs no provider entry, and its copies are removed whatever the outcome. The one file it writes is the whole-suite run's output, kept under the instance's `system/logs/`, which git ignores, so a red can be read in full after the copy is gone. `--describe` runs neither the suite nor Behave.

When the close passes, it records one line, `close passed — <suite part>; <behave part>`. The suite part is `whole suite green at <short sha>`, or `Test command: none` on a card that reads it. The behave part is `<n> scenarios passed at <short sha>` (`1 scenario passed at <short sha>` for one) on a card that reads `**Behave:** behave`. On any other card it is the card's reading, in the words Stage 1a's pass gives for the same card. When the close made a run, the chain hands Stage 9 its record. After a whole-suite run, the record is `Whole-suite run: close — <the command>`, then each `Environment:` line the run declared, whole and in the order printed, then the `close passed — …` line. After a Behave run alone, the record is the `close passed — …` line alone. Stage 9 writes the record, unchanged and ending in one newline, to `close_verdict.md` in the sealed folder under `trail/<key>/`, in its own seal commit. A close that made neither run hands Stage 9 no record. A Stage 9 handed none writes no `close_verdict.md`. A Stage 9 handed no record, or a record with no `Whole-suite run: close — ` line, seals only when the project card on `main` reads `Test command: none`. On any other card it halts `deliver-precondition-failed` before it takes `main`'s advance, whether a walk launched it or it was launched by hand. It makes no whole-suite run to make up for the missing record.

A product with no code has no suite. Its card reads `Test command: none`, and the close passes the suite part of its work for it with no run (`change_classification.md` § *A product with no code*).

The flow carries **one Tobiishi at a time**: each stage adds its artifact to the Tobiishi, QA
commits the change's scenarios into the product (Stage 1a), the developer writes code into the codebase (Stage 5), the Content Editor records it in the changelog
(Stage 6), the Senior Engineer proves it against its intent (Stage 7), the Senior Engineer reviews its
security (Stage 8), the close runs the whole suite once and every scenario the product holds, on the finished code, and `tobiishi-seal` merges it (Stage 9). How the
Tobiishi's artifacts pass between stages: `folder_state_handoff.md`.

## The small lane

**The PM labels a change small when it opens the change**, and the label is carried in the change's
`change_request.md` — the owner's call, 2026-11-14. The relabel and the size record are from that
ruling, and so is drawing the test for small from changes already sealed, which the six clauses below
are. The ruling did not place Stage 1a, Stage 4, Stage 5, Stage 6 or the
close. Their placements below were settled on 2026-11-18, when the chain was made to carry the lane,
and each carries its reason. This section calls the lane the stage table above describes the full lane.

The label is one line of the request's header: `**Lane:** small` or `**Lane:** full`. The PM writes it
through `tobiishi-open`, from the line `core/templates/change_request_template.md` carries. The chain
reads the line's first word, with any inline comment and any bold or code markup set aside. Exactly
`small` puts the change on the small lane. Every other reading puts it on the full lane, with no halt
and nothing rewritten: `full`, an empty value, any other word, no `**Lane:**` line, or more than one.
Once the change has a branch, the chain reads the request's copy on that branch.

A change is small when the short path would build what the full lane builds: when nothing is left
for a spec, a design, a plan or an audit to settle or catch. It is judged on the request and the
places it names, and all six of these clauses hold together:

1. **The request settles the result, or the work is mechanical.** It gives the result as exact words,
   values, cases and the test that shows it, or as a rule the result must meet; or the work is a
   version bump, a format or lint sweep, regenerated goldens, a move that keeps behaviour, tests
   only, a record only, or a proving run. A proving run runs machinery the product already has on a
   real case and records what it did. A change to a document's words is not mechanical: its request
   gives the words or the rule they meet.
2. **The request leaves nothing open about what is built.** It hands no decision to the spec or the
   design about what the product does, shows or delivers, how the product's own code does it, or what
   a test, check or gate it adds checks, and a request that fixes a fault names its cause. A request
   that leaves any of these to a later step, or says the cause is not yet known, fails this clause. A
   choice the request is silent on is the developer's, as on every change. Where every place the
   request changes is a test, a check, CI or the build, it may also hand on the how: the mechanism the
   test or the step uses, and a default or a name nothing the product ships carries. The developer
   settles those and records them in its review notes, and Stage 7 reviews them.
   The form a record takes is the developer's choice, and is not a decision left open about what is
   built. A request for a record or a proving run that leaves the record's form (its file, its
   headings, its layout) to a later step does not fail this clause for that. The record meant here
   is the one the change writes as its work. A line, a mark or a file format that the product's own
   code writes or reads is not such a record. A request that leaves the form of such a line, mark or
   format open still fails this clause. A choice the existing code already forces is not an open
   decision. Where a request leaves a choice to a later step, and the code on `main` at the places
   the request names allows only one way, this clause does not fail for that choice. A prose,
   template or doctrine change leaves nothing open about where it applies when its request names
   every file and place it touches. A place is named when the request names its file and either the
   place in that file (a section, a line, a sentence) or a rule whose reach stops at that file, such
   as "every line of `<file>` the change makes false". A request that states a rule with no bound on
   where it applies fails this clause. A rule has no bound when its reach is not limited to the
   files the request names.
3. **Its premises hold.** Every claim the request makes about the code, the diagnosis and the check
   it names included, holds on `main`.
4. **It builds nothing new.** No first code in an area, no new package or module, and no work across
   several layers that has to be ordered. A test file, or a file a mechanical change needs, is not
   something new.
5. **It touches no risky ground**: no saved data or its format, no concurrency or timing, and nothing
   of security, sign-in or credentials.
6. **The product's documents ask nothing more of it.** No requirement in the product's definition
   documents (its FDR, NFDR, SDD, ADR records, `DESIGN.md` and `CONTENT.md`, whichever it has)
   applies to the places the request names that the request does not carry.

Size is no clause. The changes behind this test, the ones that would have been short and the ones
that would not, and which finding each clause stands for, are in the record `short_path_evidence.md`.

**Clauses 3 and 6 are judged at open, before any spec exists.** For clause 3, the PM reads each place
the request names, as it stands on `main`, and confirms that every premise the request states about
it holds; where the request names a check or a command as its proof, the PM may run it on `main`. A
premise that only the built change shows false is caught by Stage 7's lane check, and the change is
relabelled. For clause 6, the PM reads the product's definition documents for the entries that govern
those places, and confirms the request carries each one that applies. Clauses 1 and 4 are read off
the request, and clauses 2 and 5 off the request and the places it names. Clause 2 is read off those
places because a choice the existing code already forces shows only in the code at those places.

**The lane is judged on the least change that reaches the station.** The request carries what the
change needs to reach its station, and no more. A fallback is an edit the station allows but the
least change does not need, such as a seam in a file the station otherwise holds as it is: it stays
out of the request and out of the lane, and no clause fails for it. The station's requirements stay
in the request, the files it holds as they are among them. Where the PM's reading at open shows the
station cannot be reached without the edit, it is not a fallback: it is part of the change and is
judged with it. Where the developer makes a fallback, the diff shows it, and Stage 7's lane check
judges the six clauses of the request and the branch's diff; clause 2's allowance for a how holds
only while every place the diff changes is a test, a check, CI or the build, so a fallback in any
other file relabels the change full.

Stage 7, `development-code-integrity`, reviews a small change in a fresh run, and the same review
checks that the change was rightly labelled small. Its report says so in one line: `Lane check: small`
when all six clauses hold of the request and the branch's diff, or `Lane check: full — <reason>`,
naming each clause that fails by number. A small change whose closing marker defers a task is reported
`Lane check: full`, because a deferral is checked against a plan's tasks and a small change has no
plan.

A small change runs no spec, no review or fold of a spec, no design, no plan and no audit: Stages 1,
1r, 1f, 2 and 3 and `development-audit` do not run for it, and its walk records no history line for
Stage 1r or 1f. It still runs Stage 8, `development-security`, and it takes
Stage 9, `tobiishi-seal`, the seal and merge every change takes. With no Stage 1 to open it, the chain
makes the change's branch and worktree itself, before the first stage that needs them, with the
command Stage 1 runs. Where they already stand, as on a resumed walk, they are used as they stand.
Where they cannot be made, the walk halts `worktree-not-created` before any launch.

**The other five stages the ruling did not name are placed as follows**, each by the clause or the duty
that decides it:

- **Stage 1a, QA's `red-behaviour`, is passed on a small change.** Clause 1 has the request settle the
  result or name mechanical work, so what shows it right is already stated: the cases and the test the
  request gives, which the developer writes with the change, or, for a rule, mechanical work or a
  document, the diff and the suite the product already has. No scenario is written first. The close
  still runs every scenario the product holds. The walk records `red-behaviour passed — Lane: small`.
- **Stage 4, `development-content`, is passed.** Clause 1 has the request give the result as exact
  words or as a rule the result must meet. Where it gives exact words, the words the change publishes are
  already written. Where it gives a rule, the developer writes the words to that rule and to the
  product's `CONTENT.md`, as on any change that runs no Stage 4. The walk records
  `content passed — Lane: small`.
- **Stage 5, `development-implementation`, runs.** It is the stage that writes the change, and on this
  lane its instruction is the request.
- **Stage 6, `changelog-line`, runs.** The changelog and the what-left file stay true to what every
  change built. On this lane it judges what was built from the request and the branch.
- **The close runs.** It launches no run, and it is what holds every scenario the product has against
  the finished code. On this lane it runs between Stage 8 and Stage 9.

**A change found not to be small is relabelled and walks the full lane from its start, Stage 1.** The
walk does not halt for the relabel. The relabel runs one way only: a change on the full lane is never
relabelled small.

The relabel follows Stage 7 when its report on a small change does not halt the walk and does not
carry exactly one line reading `Lane check: small`, a report with no such line included. In one commit
on the change branch, the chain rewrites the request's `**Lane:** small` to `**Lane:** full`, changing
nothing else in the request, and moves the small run's `changelog-report.md` and
`code-integrity-report.md` under `small_lane/` in the change folder. The walk's history records
`relabelled full — <the report's Lane check line, or "no Lane check line">`. No message is sent, and
Stage 1 is launched next. Every full-lane stage then runs, Stages 5 to 8 again and the audit after the
close. The small run's records count for no stage, and the code it committed stays on the branch.
Every later reading of the label, in that walk and in any later one, is `full`. A report that halts the
walk, such as one reading `Integrity: stopped`, halts it as on any change, and nothing is relabelled.

**No size limit is set.** Each small change records the files and the lines it touched, so that a
limit can later be set from what small changes did. The record is `files_and_lines.md`, which Stage 9
writes into the sealed folder under `trail/<key>/`, in its own seal commit. For each repository that
holds the change's branch, the instance first and then the product's own repository when it has one,
the record carries a `Repository: instance` or `Repository: product` line. The lines
`git diff --numstat main...<key>` prints in that repository follow it, unaltered. A change that walked
the full lane leaves no record, a relabelled one included, because it was not small.

## Code goes where the parts table puts it

**A change that adds logic puts it in the part that owns it, in the change that writes it** — the
owner's call, 2026-10-01: *"Code goes where the architecture says it goes, in the change that writes
it."* The owner's ruling names the table the *module table*. This file calls it the parts table, after
the template's own heading.

The parts table is `docs/SDD.md` § 3, *The parts, and the seams between them*
(`<CORE>/templates/product-templates/sdd_template.md` § 3). Each row is one part. `Owns` and
`Must not own` say which logic belongs to it. `Lives in` names the unit its code sits in, and several
parts may share one unit.

**The owning part** of a piece of logic is the part whose `Owns` covers it and whose `Must not own`
does not name it. **A misplacement** is new logic written into code outside its owning part. The usual
case is logic written inline where it is first called. On this reading of the ruling, which covers
logic "the product's module table assigns", logic that no part owns is outside the rule.

**The import graph does not show a misplacement.** `docs/nfdr.md` § 1.2 is the import graph
(`<CORE>/templates/product-templates/nfdr_template.md` § 1.2, "Forbidden imports"). On this reading,
misplaced logic usually needs no import the graph forbids, so a check run over the graph passes it.
Placement is checked by reading the parts table, at these stages:

- **Stage 2, `development-design`,** names the owning part of each new piece of logic in the blast
  radius.
- **Stage 3, `development-plan`,** puts each piece of logic in the task that writes its owning part's
  code.
- **Stage 5, `development-implementation`,** writes each piece of logic in its owning part's code,
  including logic the instruction placed elsewhere.
- **Stage 7, `development-code-integrity`,** moves any misplacement still in the code, in the same
  change and before it seals.
- **`development-audit` on the implementation step** records a misplacement still in the code as a
  `blocking` finding.

**What no stage after the design does to place logic: create a unit the design did not list, or add
an import `docs/nfdr.md` § 1.2 forbids and the design did not allow.** Both are design decisions, made
at Stage 2 and recorded there. A later stage that would need one to place a piece of logic records the
case in its own output and leaves the placement as it found it. At Stage 7
the same case is a redesign, and code-integrity stops under its existing condition for one. The
stopped walk then waits for the owner.

**The audit does not block; the PM reads it** — the owner's call, 2026-10-01. The chain records the
audit's findings without reading them (`<CORE>/tools/chain_development.py` `_settle_audit`), so a
`blocking` finding does not hold the seal. It reaches the PM through `shukuba-refine`, whose method
takes the `blocking` findings first (`<CORE>/../skills/pm/.claude/skills/shukuba-refine/prompts/rich.md`, "A `blocking` finding is
the first thing to account for").

A product with no `docs/SDD.md` § 3 parts table has nothing to check placement against. Each stage
above says so in its output rather than inferring a table.

## Every file a change touches ends within its budget or smaller than at the change's base

**Each stage from the design to code integrity acts on a file's size, and the rule each one carries
out is `developer_standards.md` § *One job, within a budget*.** Which files are production files and
which are test files, what a counted line is and what each budget is come from the resolved language
guide's `conventions.md` § *File and function budget*. What a unit with one job is, what a split is
and when a split stays layout are `developer_standards.md` § *One job, within a budget* and §
*Topology and layout*. Each stage below names those two places and restates neither.

- **Stage 2, `development-design`,** names, for each part the change touches, every production file
  and every test file the change creates or touches, with its path, its one job in one sentence
  without "and", and its budget: a production file's language's file budget, or a test file's
  language's test file budget. Each one's size once the change has landed meets
  `developer_standards.md` § *One job, within a budget*. A file of no registered language is named
  with its job and no budget. Where a file the design names is over budget at the change's base, the
  design names its shrink before the work. A production file's shrink is its split: at least one
  piece that moves out of it, and each file a piece goes to, with path, job and budget. For each
  piece that moves out, the design names the test file the piece's tests move into, the one that
  mirrors the piece's new file (`<CORE>/doctrine/engineering/testing_doctrine.md`, "A moved piece's
  tests move with it"). A test file's shrink is the test files it splits into by topic, or the
  production pieces whose tests leave with them. The rule holds in both `Behaviour`s and not on a
  product with no code.
- **Stage 3, `development-plan`,** names the target files of every task, each one a file the design
  names or one an earlier split or shrink task creates, and no task touches a production file or a
  test file over its budget unless an earlier task shrinks it. Where the design names such a target
  with no shrink, the plan adds the shrink task before it and logs the addition in `## TL Review
  Notes`. `ad-hoc-plan` shares the planning body and follows the same rule. The task that moves a
  piece out moves the piece's tests with it, into the piece's own test file. A test file's shrink is
  the preserving relocation shape too: it moves tests between test files, every assertion unchanged.
- **Stage 5, `development-implementation`,** may split files in any registered language, where
  `developer_standards.md` § *Topology and layout* lets it, and logs each split in its Developer
  Review Notes: the file, the files it became and each new file's one job. In a split it makes, it
  moves each moved piece's tests into that piece's own test file in the same commit, every assertion
  unchanged. Before a split's commit, and before its closing commit, it runs the size guard and the
  moved-tests check over the change branch with `--branch` and fixes every line they list, recording
  each fix in its Developer Review Notes.
- **Stage 7, `development-code-integrity`,** shrinks every touched production file and every touched
  test file that ends the developer's work over its budget and no smaller than at the change's base,
  in a commit of its own, until the file is within its budget or smaller than at the base. A
  production file shrinks as pieces move out of it, and a function longer than the file budget is
  split with it. A test file shrinks as a piece moves out of the production file it tests, or as it
  is split by topic into test files of its own. Each moved piece's tests move with it into that
  piece's own test file, in the split's commit, every assertion unchanged. The tests that reach the
  moved code run before and after, with every case as before; where none reaches it, the card's
  whole `Test command:` runs in their place. Before the commit, it runs the size guard and the
  moved-tests check over the change branch with `--branch` and fixes every line they list. The
  report's split entry records each split, and reads **none** when no touched file needed one.

**What no stage does.** A file is split only when a change touches it, so no sweep splits a file
that no change reaches. Two things fail for size. The size guard, which both of core's commit hooks
run, refuses a commit that breaks the rule of `developer_standards.md` § *One job, within a budget*,
whatever the product's `size_budget` setting reads. It judges a commit on the files whose content
that commit changes from the last commit and that also differ from the base, and a merge into `main`
on every file the branch changed. The `code-quality` step (Stage 7q) judges by the same rule: where
the product's `code-quality.json` sets `"size_budget": "fail"`, it fails on a production file or a
test file the change touched and left over its budget with no fewer counted lines than at the
change's base. It lists without failing a file over its budget that the change did not touch, and
every file over its budget where the setting is `"report"`. The setting decides that and nothing
else: where it reads `report`, a production file or a test file over budget still ends the change
that touches it smaller. One thing fails for where tests sit. The moved-tests check, which both
commit hooks run, refuses a commit that moves a piece out of a production file and leaves its tests
behind (`testing_doctrine.md`, "A moved piece's tests move with it"). It judges a commit on the
pieces that commit moves, and a merge into `main` on every piece the branch moved. Neither check's
refusal of the branch halts a walk at once. The chain judges the branch by both in front of the
`code-quality` step and at the close, and sends a refusal back to the developer once at each of
those two points. A seal that ends without sealing on a branch the checks refuse goes back through
the close. A file of no registered language has no budget.

## Where it's going
- **More stages + a merge ceremony** — the flow gains steps and logic beyond the happy path.
- **The selection layer** — a PM loop that decides the next Tobiishi from the project's Shukuba +
  finish line, places it, and approves the result before choosing the next.
  (Direction: hoshin `product-leadership` · kaizen `pm-two-mode`.)
