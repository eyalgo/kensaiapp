---
name: tobiishi-seal
description: |
  PM-posture terminal pipeline step. Validate the developer marker and real deferrals, take
  main's advance for one repository, and join the audit set on both topologies.
  Invoke the delivery executable with the complete contract, independent role metadata and a
  literal caller-owned bookkeeping action. The tool owns delivery merges and delivery worktree/ref
  removal; the caller owns audit cleanup after proved success. Retain terminal output, exit,
  diagnostics and read-only recovery observations in halt_report.md on a delivery halt.
  Halt without prompting. Use when the chain reaches sealing after its audit fan-out ends.
  Do not use for an earlier stage or an interactive hand-driven merge.
license: MIT
metadata:
  version: "5.3.2"
  category: delivery
  risk: safe
---

# Tobiishi Seal

## Purpose

Seal the caller's change through `<CORE>/tools/deliver_change.py`, using the public interface in
`<CORE>/tools/deliver_change.md` § Invoke the executable and § Supply merge metadata and a literal
seal action. This skill owns readiness, advance policy, audit joins, bookkeeping, terminal
validation, recovery reporting and audit cleanup. The executable owns delivery merges and removal
of delivery worktrees and their exact branch refs.

A real developer deferral is recorded verbatim as *sealed with deferrals*. Step 1 checks that it
is real; it does not decide whether it is right. The bookkeeping seal travels into instance `main`
through its delivery merge. Make no further commit on `main` after delivery.

**Produces:** the sealed carving and findings on instance `main` (with `close_verdict.md` in the
sealed folder when the chain handed this run the record of the close it ran before this seal, and with `files_and_lines.md` there when the chain told this run that the change walked the small lane),
delivery merges and proved worktree/ref absence, followed by joined-audit cleanup on success; an
existing-folder `halt_report.md` with retained terminal and recovery evidence on halt.

## Input

**The seat is read first, not judged.** Before anything else, run
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" pm`. Exit 0 passes this gate and exit 1
halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
that acts unattended gates to its seat*).

**PM role only.** It runs under the `pm` agent (`<CORE>/tools/chain_development.py:160`, the `seal` step). If invoked outside a PM session,
stop and say: "tobiishi-seal is PM work — the flow's terminal seal+merge step."

- **The change key** `<YYYY-MM-DD>_<slug>` — the branch name, worktree suffix, and Tobiishi folder
  name. You know it from the invocation (the change you were asked to deliver).
- **The project name** `<project>` — the `system/projects/<project>/` folder (passed by the
  orchestrator). Needed to locate the right Tobiishi at Step 2
  (`system/projects/<project>/journey/tobiishi/<key>/`).

## One repo or two — resolve once, retain the complete contract

After locating the instance change worktree in Step 1, capture this command's complete JSON in a
stable directory outside every worktree scheduled for removal:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/development_path.py" resolve --strict --format json \
  --worktree "$WORKTREE" --project "<project>" --key "<key>"
```

Use the returned object whole in the configuration below, including every alias and
`delivery_repos`. The contract is owned by `<CORE>/tools/development_path.py` `build_contract`;
the accepted delivery domain is `<CORE>/tools/deliver_change.md` § Supply all contract fields.
A nonzero resolver exit halts `deliver-precondition-failed` before joining, sealing or delivery.

- **Relative:** run Steps 1, 1a and 1b, then the common caller. The executable runs seal → instance
  delivery → instance cleanup.
- **Fixed:** run Steps 1 and 1b, with no advance on either repository, then the same caller.
  The executable runs product delivery → product cleanup → seal → instance delivery → instance
  cleanup. Use separate metadata for each role; no cross-repository merge occurs. When delivery
  declares the product change branch empty, the product step removes it without a merge, and the
  seal then proves `delivered: instance` with `empty: product`.

Both paths delegate their complete delivery sequence to the executable. Its ordering and recovery
boundary are `<CORE>/tools/deliver_change.md` § Validate targets, observe landing, then remove only
delivered worktrees and § Read the terminal result and retained recovery state.

## Workflow

`<key>` below is the change key; `<project>` the project, both passed by the orchestrator.

### Step 1 — Derive paths and confirm preconditions

Read `git worktree list --porcelain` and locate the entry whose branch is
`refs/heads/<key>`. Record that entry's literal absolute worktree path as `WORKTREE`, including
spaces; never reconstruct it from a guessed directory. Resolve the contract above from that path.
Set `REPO_ROOT` to its `instance_repo`, and `TOBIISHI` to
`system/projects/<project>/journey/tobiishi`. Keep these absolute paths for all preceding gates.

**Move an earlier halt's uncommitted report aside first.** A seal that halted before its seal commit
wrote `halt_report.md` into `$WORKTREE/$TOBIISHI/<key>/` and left it uncommitted (§ *Where a halt
writes its report*); an earlier step's own report at that path is uncommitted too. Delivery
refuses a change worktree holding any untracked file, so a report left there halts every re-run of
this seal on its own report. Before any gate below, when
`git -C "$WORKTREE" status --porcelain -- "$TOBIISHI/<key>/halt_report.md"` prints `?? …`, move that
file to `$REPO_ROOT/system/logs/seal-halt-<key>-<UTC timestamp>.md` (ignored by git, kept for
reading) and name the new path in the outcome. A `halt_report.md` git tracks — a step
committed it — is left where it is.

The caller action runs in the instance change worktree on `<key>`. The executable runs from its
stable invocation directory and targets the contract's main checkouts. Confirm:

- `REPO_ROOT` has `main` checked out (`git -C "$REPO_ROOT" rev-parse --abbrev-ref HEAD` is `main`) —
  the merge target.
- The recorded worktree exists and is registered on `refs/heads/<key>` in
  `git -C "$REPO_ROOT" worktree list --porcelain`; the exact branch ref exists
  (`git -C "$REPO_ROOT" show-ref --verify --quiet refs/heads/<key>`).
- The active Tobiishi folder exists on the branch (`$WORKTREE/$TOBIISHI/<key>/change_request.md`).
- **The developer's closing marker commit is on the branch:**

  ```bash
  git -C "$WORKTREE" log main..<key> --format='%s' | grep -q "implementation complete"
  ```

  `development-implementation` `prompts/closing_commit.md` § *The closing commit* owns that commit and its subject
  (`developer: <key> — implementation complete`). It is an empty marker commit whose body carries the
  run's whole record — the language resolution, the Step 1b review, and the developer's divergence
  notes — so its absence is not a missing formality but the loss of everything the developer stage
  produced besides code. It lands on the **pipeline** worktree for an external product too — the
  instance branch (`development-implementation` § *Where each commit goes*) — so this one check covers
  both paths.

- **Every deferral on the marker is real.** Read the marker's `Deferred:` lines — the bare lines of the
  body of the newest `developer: <key> — implementation complete` commit
  (`git -C "$WORKTREE" log -1 main..<key> --grep='<key> — implementation complete' --format=%B`). The
  `-1` and the `<key>` are both load-bearing. The key keeps out another change's marker carried onto
  the branch by a merge, which the chain also ignores. A re-closed branch carries more than one marker, and the newest supersedes the rest
  (`development-implementation` `prompts/close.md` § *A re-close makes a new marker*), so every mention of "the
  marker" in this skill means that newest one, which is also the one the chain read. A marker with none
  has nothing to check. Run the same four checks `development-code-integrity` § *Deferrals* runs, on each
  line, reading the same repositories — this is a check that the deferral is *real*, never that it is
  *right*:

  1. task `<N>` is a `### Task <N>` in `tl_instruction.md`;
  2. no delivered task is deferred, checked by `development-code-integrity` § *Deferrals*, check 2,
     including the evidence required when an earlier landing subject is corrected;
  3. a blocked task's case is in the tree as `change_spec.md` and `tl_instruction.md` state it, and a
     dependent task's `task <M>` is itself named by another `Deferred:` line;
  4. the `<record>` path exists on the branch.

  On a change whose `change_design.md` reads `**Needs a plan:** no`, the four checks read
  `change_design.md` wherever they read `tl_instruction.md`, as `development-code-integrity`
  § *Deferrals* does. A design names no `### Task <N>`, so every `Deferred:` line on such a change fails
  check 1. A marker with no `Deferred:` line has nothing to check, and the absence of
  `tl_instruction.md` is not a halt for these checks.

- **The close ran the whole suite, or `main`'s card says there is none.** Before anything is advanced
  or joined, write the close-check block (§ *Runnable caller recipes*) to its file and run it on the
  project card on `main`:

  ```bash
  "<CORE>/tools/locked_python.sh" "/absolute/stable/caller-close-check.py" \
    --card "$REPO_ROOT/system/projects/<project>/project.md"
  ```

  The block passes when that card's `Test command:` reads `none`, in any letter case, or when a line
  of the record the chain handed this run begins `Whole-suite run: close — `. Otherwise it exits
  non-zero and prints why on standard error. It reads the card and the record and nothing else. It
  runs no suite and calls no gate tool, so this step never makes up for a missing record. The cure
  for a refusal is a walk, whose close makes the run.

**Halt** (`deliver-precondition-failed`) if `main` isn't checked out, or the branch/worktree/Tobiishi
folder is missing, **or a `Deferred:` line on the marker fails one of the four checks**, **or the close
check refuses** → write `halt_report.md` (for a deferral, naming the `Deferred:` line and the check it
failed, and for the close check, quoting what the block printed, whole), do not seal, do not merge,
return `status: halt`. No new halt code. An unreal deferral is a precondition the branch does not
meet. So is a seal with no record of the close's whole-suite run, on a card that does not read `none`.

**Halt** (`missing-implementation-marker`) if the marker commit is absent → same treatment: no join,
no seal, no merge, no teardown. It carries its own reason code rather than
`deliver-precondition-failed` because the two are repaired by different people in different places —
a missing worktree is re-run upstream, a missing marker is the developer stage's record to reconstruct
— and the code is what the orchestrator hands the human. Sealing anyway is what happened once: the
substance sat scattered across per-task commit bodies in the **product** repository while this branch
carried nothing from the developer, and nothing between the two stages noticed.

### Step 1a — Take main's advance

The advance runs in `$WORKTREE`, on branch `<key>`, on the one-repo path only. This step runs no suite and calls no gate tool, on either path. The close ran the change's whole suite at the branch's tip before this seal was launched, and this run reads nothing of that run but the record the chain hands it (Step 2).

**The advance.** Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it
when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7). That holds
for every builder call here and for the `reasoning_effort` field of the records below. Take `main`'s
advance onto the branch through the builder:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py" --repo "$WORKTREE" advance --from main --actor pm \
  --surface "<supplied surface>" --co-authored-by "<supplied model identity>" \
  --reasoning-effort "<resolved runtime effort>"
```

An exit of `0` — with or without a commit — ends the advance. It carries no `--bump`: a
branch never edits a version marker, the same reason Step 1b gives.

**A failed advance.** On a non-zero exit, read two things before aborting anything:

```bash
git -C "$WORKTREE" rev-parse -q --verify MERGE_HEAD          # a merge in progress?
git -C "$WORKTREE" diff --name-only --diff-filter=U          # its unmerged paths
```

Then, when a merge is in progress, `git -C "$WORKTREE" merge --abort`. Halt:

- `merge-conflict` — unmerged paths are present.
- `merge-hook-failed` — a merge is in progress with no unmerged paths.
- `deliver-precondition-failed` — no merge is in progress; quote the builder's stderr.

Write `halt_report.md`, return `status: halt`, and join, seal, merge and tear down nothing. It aborts
rather than leaving the merge in progress because the seal is halt-don't-ask — the branch owner
repairs the branch with the same `advance`.

**No suite after the advance.** The seal does not run the suite on the branch as it stands after the advance, and it does not notice a combined tree that would fail. That is the accepted cost, the owner's call of 2026-11-28 (`<CORE>/doctrine/governance/commit_format.md` § *A branch's merge to `main` is owed `main`'s advance first*).

**A product with no code.** The close reads only `none` as a card with no suite and runs any other value as the command, so a product with no code has its card set to `none`. On a `none` card with a `Behaviour: preserving` change on this path, re-run every after-check in `tl_instruction.md`'s `#### Invariant gate` blocks that is a command, in its between-two-commits form (the before-checks are meant to fail once the change has landed), from the product root `tl_instruction.md` names (`$WORKTREE/<Product path>`), after the advance. A product in its own repo takes no advance here, so code-integrity's re-check is its last. A reading-only check is not re-run. A failing command halts `deliver-precondition-failed`, naming the command and the invariant (`<CORE>/doctrine/flow/change_classification.md` § *A product with no code*).

**Why.** A conflict found here sits on the branch, where the work is, not on `main`'s checkout after the seal. `commit_format.md` § *A branch takes `main`'s advance through `advance`* states the rule.

### Step 1b — Join the audit branches

Runs on **both** paths (§ *One repo or two*). Run **in the worktree** (`$WORKTREE`, the instance
worktree, on branch `<key>`), **before** Step 2's folder move — every
`development-audit` branch carries `flow_findings/<step>.md` at the change-work folder's **pre-move**
path (`$TOBIISHI/<key>/flow_findings/<step>.md`); joining after the move would land it at a path that
no longer exists on the change branch.

**A missing audit branch is not a failure.** `development-audit is not a gate`
(`<CORE>/tools/chain_development.py` `gates=False`, `:157`) — an auditor may have died and the join may
find fewer branches than the audit launched (or none). Join whatever branches the join finds; an empty
set joins nothing and the step goes on.

One call joins them. The tool takes the set from the key alone — every local branch named
`<key>__audit-` plus at least one more character — and merges each into `<key>` through the builder,
one merge per branch, never an octopus merge and never a cherry-pick. It reports the joined list. Write
its standard output to `audit-join.json` and its standard error to `audit-join.err`, in the stable
directory Step 2 names, outside every delivery worktree:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/seal_audits.py" join \
  --worktree "$WORKTREE" --key "<key>" --builder "<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py" --actor pm \
  --surface "<supplied surface>" --co-authored-by "<supplied model identity>" \
  --reasoning-effort "<resolved runtime effort>" \
  > "/absolute/stable/audit-join.json" 2> "/absolute/stable/audit-join.err"
```

**No join merge carries a bump.** The tool merges into the change branch `<key>`, never `main` — a
branch never edits a version marker (`<CORE>/doctrine/governance/doctrine_structure.md`
§Versioning); the commit that lands a version bump on `main` is the executable's delivery merge, not this one.

A non-zero exit halts the seal with the code at the head of `audit-join.err` (`merge-conflict`,
`merge-hook-failed` or `deliver-precondition-failed`): write `halt_report.md` quoting that line, leave
every worktree and branch intact, return `status: halt`, and do **not** go on to Step 2.

### Step 1c — Judge the branch as its merge will be judged

Runs on both paths, after Step 1a and Step 1b and before Step 2, in the change's worktree in the
repository its code lands in (`$WORKTREE` on the one-repo path). Run both commit checks over the
change branch:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/check_size_guard.py" --branch <key> --repo "<code worktree>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/check_moved_tests.py" --branch <key> --repo "<code worktree>"
```

Run the second whatever the first answers. Each writes its refusal lines to standard error and exits
1 when it refuses. An exit of 1 from either halts the seal `branch-refused`: write `halt_report.md`
with every line both checks wrote, return `status: halt`, and make no seal commit, no delivery and no
merge into `main`. The report is not committed, so the seal's next run moves it aside (Step 1). An
exit of 0 from both goes on to Step 2.

The report reads, `{lines}` being every line both checks wrote, the size guard's first, one line per
line of the report:

```markdown
**Halt Reason:** branch-refused

The size guard or the moved-tests check, run with --branch on the change branch after main's advance and the audit join, refused the branch. No seal commit was made, nothing was delivered and nothing was merged into main. Each refusal line follows, as the check wrote it.

{lines}

What is needed to proceed: every line above fixed on the change branch, and then the close and the seal run again. A walk does this itself once, by sending the branch back to the developer through the close.
```

**Why here.** A refusal caught after the seal commit, or inside the delivery merge, would leave the
change folder moved to `trail/` on the branch, or a merge in progress in `main`'s checkout, and
neither the walk's go-back to the developer nor a re-run can walk past either. Checked after the
advance and the join, the branch is judged as its merge will be judged, and a refusal leaves only an
uncommitted halt report.

### Step 2 — Prepare the common delivery invocation

Steps 1/1a/1b/1c must finish before this recipe runs. Its bookkeeping input receives only the ordered
`Deferred:` lines already validated in Step 1; acceptance supplies an empty array.

Use one existing absolute directory outside every delivery worktree for the caller configuration
and a materialized `caller-delivery.py`. Write the exact `caller-delivery` block below into that
script, retaining its bytes. The configuration is a JSON object with these fields:

| Field | Supplied value |
|---|---|
| `core` | The executing run's resolved absolute `<CORE>`, outside delivery cleanup; its `tools/deliver_change.py`, `tools/kensai/entrypoints/commit_builder/commit_builder.py` and dependencies remain reachable. |
| `caller_source` | Absolute path of the adopted `SKILL.md` actually read, not an older pinned caller. Preparation extracts its `caller-seal-action` bytes once. |
| `contract` | The entire resolver JSON object from above. No projection or alias removal. |
| `merges` | An object keyed by exactly the contract roles: `instance`, or `product` and `instance`. Each record has the public shape below. |
| `bookkeeping` | The object below, using the executing run's supplied values. |

Each independent merge record requires string `description`, `merge_context`, `surface`, and
exactly one string `actor` or `authorizer`. The automated PM run supplies `actor: "pm"`.
Optional strings are `co_authored_by`, `reasoning_effort`, `claude_session` and `user_invisible`. Optional arrays of
strings are `branch_commits` and `bump`. Retain supplied values and order, empty arrays and optional
absence. Do not copy attribution from an example or fill omitted fields with defaults. These
fields and the builder's `path=patch|minor|major` bump format are owned by
`<CORE>/tools/deliver_change.md` § Supply merge metadata and a literal seal action.

Read preparation-time commit entries separately for each role with
`git -C "<that role's repo>" log main..<key> --oneline`. Choose each role's merge description and
context from its verified change; when real deferrals are present, the instance context says
*sealed with deferrals* and makes no green-suite claim. Obtain changed versioned files with
`git -C "<that role's repo>" diff --name-only main...<key>` and supply a bump entry for each one
under `core/`, `.claude/`, `skills/` or `system/` per
`<CORE>/doctrine/governance/versioning.md` § Bump semantics; skill levels follow
`<CORE>/doctrine/kaizen/skills.md` § The version's three digits. Keep branch markers unchanged.
**No bump names a product's file** — not in the `product` record, and not under `products/` in an
instance record. A product's version lines are its own content, which its tasks set, and the
builder refuses a bump on them (`<CORE>/doctrine/governance/versioning.md` § Whose artifacts).
No supplied commit list predicts the seal SHA: the action records its actual SHA after committing,
and the executable observes the new instance tip for landing.

`user_invisible` is a one-line string saying why that role's merge is user-invisible, which means
it changes nothing a user sees. The builder refuses a merge to `main` whose branch adds no entry
under a `CHANGELOG.md`'s `## [Unreleased]`, unless the merge carries this declaration. An entry
counts when a commit the role's branch carries since it left `main` adds it under
`## [Unreleased]`, in a file named exactly `CHANGELOG.md`, and it is not blank and does not start
with `#`. Read each role's branch for such an entry with
`git -C "<that role's repo>" diff main...<key>`.

Supply `user_invisible` only for a role whose branch adds no such entry, and only in one of two
cases:

- (i) The change folder's `changelog-report.md` § *Changelog* says the change earns no entry, or
  that the product path keeps no changelog. The reason is that section's reason, on one line.
- (ii) The role is `instance` in a two-repository delivery, and every path the instance branch
  changes either lies under the change's own `system/projects/<project>/journey/` or is that
  project's `system/projects/<project>/contexts/CONTEXT_PM.md`. Both sides of a rename count as
  changed paths. The PM context counts as part of the change's record because it holds the change's
  own item. This seal's bookkeeping always flips that item from `Open` to `Sealed` on the branch, and
  a hand-opened change also has the item written to `Open` there. The reason is
  `the instance merge carries only the change's journey record`.

In every other case supply no `user_invisible`. That includes a report saying an entry was
written, over a branch that adds none. Never supply the field on a judgement of your own that no
user sees the change. Without it, the builder's refusal halts the delivery
`deliver-precondition-failed` with nothing merged. Quote the builder's standard error.

Bookkeeping requires `date` (the run's seal date), `deferred` (the validated ordered line array),
`directional` (the full resolved directional line), `surface` and `co_authored_by`. Include
`reasoning_effort` (the level exactly as the run's bootstrap names it) only when the bootstrap names one.
Include `claude_session` only when the run supplies one. Resolve `directional` under `<CORE>/doctrine/governance/commit_format.md`
§ Directional trailer; preserve its literal value. Preparation hands it to the builder's
`check-directional` before the tool runs, because the seal commits only after a product merge: a
line the builder would refuse halts `deliver-precondition-failed` with nothing merged.

Invoke the materialized block with the configuration path as one literal argument, and keep its
standard output as `delivery-outcome.json` in the stable directory, for Step 4:

```bash
"<CORE>/tools/locked_python.sh" "/absolute/stable/caller-delivery.py" "/absolute/stable/configuration.json" \
  > "/absolute/stable/delivery-outcome.json"
```

The script creates and retains one absolute temporary directory. It copies the complete contract
and independent merge records without schema defaults, materializes the adopted action and action
configuration, and creates `seal.json` with an absolute Python executable and literal action argv.
Preparation executes no action; its one builder call is the read-only directional check. On the small lane, preparation also reads the size record before the delivery executable starts. That read runs `git diff --numstat main...<key>` in the instance's change worktree and, when the product is in its own repository, in the product's. It is neither an action nor a builder call. When either read exits non-zero, preparation refuses and the seal halts `deliver-precondition-failed` with nothing merged. Both change branches and both change worktrees are still in place. The halt report says the size record could not be read and names the repository, `instance` or `product`. Off the small lane, preparation runs no `git diff`. The actual tool invocation in `Caller.prepare` supplies
`--contract`, `--merges`, `--seal-action` and explicit `--builder`; `Caller.deliver` runs it once
from the stable temporary directory. Keep that directory, its input/configuration/action files,
`before.json`, `invocation.json`, `seal-evidence.json` and `result.json` through outcome handling.
No caller value is shell source.

The `caller-seal-action` block owns bookkeeping only: before it creates or moves anything, create the trail parent if absent, move the whole folder before appending the result to the destination request — the `**Sealed:**` line, then any deferral lines — retain every carving/finding, mark only the existing current PM-context item Sealed, and use the builder to commit on the instance branch. It declares both move prefixes and adds the edited request and existing context. It creates no context when one is absent. The close is the chain's own run of the change's whole suite, once, and of every scenario the product holds, on the change's finished code, before the audit and this seal. When it passes having made a run, the chain hands this run the close's record, in the run's launch environment. After a whole-suite run the record is `Whole-suite run: close — <command>`, the run's `Environment:` lines and the `close passed — …` line, one per line. After a Behave run alone it is the `close passed — …` line alone. The action writes that record, unchanged and ending in one newline, to `close_verdict.md` in the sealed folder under `trail/<key>/`, and adds the file to the same seal commit. That record replaces any `close_verdict.md` that came across in the move. Beyond whether it carries a `Whole-suite run: close — ` line, which Step 1 reads, this run judges nothing in it. A run handed no record, or a blank one, writes no `close_verdict.md`. It seals with no refusal only on a project card on `main` that reads `Test command: none`. On any other card Step 1 has already refused it, whether the chain launched it or it was launched by hand. On a small change the chain also tells this run, in its launch environment, that the change walked
the small lane. Preparation then reads the size record before delivery starts, while both change
worktrees still exist. The record is a `Repository: instance` line, followed by the lines
`git diff --numstat main...<key>` prints in the instance's change worktree, unaltered and in the order
printed. When the change's product is in its own repository, a `Repository: product` line and the
lines the same command prints in the product's change worktree follow. A product change branch that
carried no commits of its own prints no lines, so its `Repository: product` line ends the record.
Delivery adds no commit to either change branch before the seal commit, so nothing it does before
that commit changes the numbers. Preparation hands the record to the action in the action
configuration. The action writes it, byte for byte, to `files_and_lines.md` in the sealed folder
under `trail/<key>/`, and adds that file to the same seal commit. The action reads no worktree to
write it, so the record is written even after delivery has removed the product's change worktree.
The action refuses a size record that is not text, before it creates or moves anything. A run the
chain did not tell reads no numbers and writes no `files_and_lines.md`. That covers a full-lane
change, a relabelled one, and a seal launched by hand. The action emits the actual clean seal
commit SHA. The executable verifies that it extends the recorded instance tip before merging
(`<CORE>/tools/deliver_change.md` § Supply merge metadata and a literal seal action).

### Step 3 — Read the terminal result and retained recovery state

Read `result.json` and the returned JSON outcome, the `delivery-outcome.json` file Step 2 wrote, from the actual process. Success requires exit zero
and the exact topology-appropriate three-line block from `<CORE>/tools/deliver_change.md`
§ Read the terminal result and retained recovery state. For a product in its own repository, one
second complete result is also proved: the four-line block `delivery: complete` /
`delivered: instance` / `empty: product` / `cleanup: complete`, each line ending in a newline, with
exit zero. `empty: product` is delivery's declaration that the product change branch carried no
commits of its own and was removed without a merge. A product inside the instance has no such second
result: the four-line block there halts `delivery-failed`, unproved. Only proved success makes audit
cleanup eligible. A valid halt retains its actual public code, delivered-role prefix, incomplete cleanup,
stdout, stderr and process exit. A missing, malformed or exit-inconsistent result halts
`delivery-failed`, marks landing unproved, and retains raw observations; launch failure has no
invented exit status.

On halt, return the actual `halt_report` path. The report retains recorded main/change tips and
read-only post-call disk, registration, exact-ref, merge-head and unmerged-index evidence, plus
observed main SHAs and their ordered parents. Failed observations are unavailable with diagnostics;
they do not prove absence. Intended landing is proved only when the observed ordered parents match
recorded old main and intended product tip or observed seal tip, with no merge in progress.
These observations never replace the tool's terminal verdict.

Stop the delivery path on any halt. Do not abort conflicts, roll back a landed product, retry the
seal/tool call, remove recovery worktrees/branches, or clean up audits. Preserve `teardown-failed`
after product landing. Advance and audit-join failure policy remains confined to Steps 1a/1b.

### Step 4 — Clean up joined audits only after proved delivery success

The executable has proved delivery worktree/ref absence. Remove only the audit branches the join
reported in Step 1b: the removal reads that report, `audit-join.json`, and never finds a set again by
name. It removes nothing unless the delivery outcome from Step 3 shows proved success, validates the
entire set before removing anything, and rechecks each entry immediately before removal. An empty
report means no cleanup effects.

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/seal_audits.py" remove \
  --repo "$REPO_ROOT" --key "<key>" \
  --joined "/absolute/stable/audit-join.json" --outcome "/absolute/stable/delivery-outcome.json"
```

A nonzero exit halts `teardown-failed`; record stderr and the surviving audit branches in the halt
report. Preserve already-delivered history and remaining audit state; never force deletion.
Delivery-worktree cleanup is never repeated here.

### Step 5 — Return the outcome

Return the step-outcome message under `<CORE>/doctrine/flow/step_outcome_contract.md`, using the
actual report path for halt. Make no further commit on `main` after delivery.

## Where a halt writes its report

**A record names no machine.** The terminal output and recovery evidence a halt report keeps are copied with the home folder and the login name of the machine the run is on, and the repository's own `<owner>/<name>` address, replaced by the placeholders `<CORE>/doctrine/governance/records_name_no_machine.md` gives, and with nothing else in them changed. The same holds for every other line this skill writes into a record. The pre-commit hook refuses a commit that adds a line naming any of them.

Use existing destinations only: the retained instance worktree's active change folder before the
move, or its trail folder after the move. If the delivery worktree is absent, use the primary
instance's existing active folder; if that is absent too, use the existing project's tobiishi root.
Recreate neither a removed worktree nor an active change folder. A report in the worktree's active
change folder is not committed, so a re-run of this seal moves it aside before its first gate (Step 1). The `Caller._report_directory`
recipe below implements this order and returns the path actually written. The same placement
applies to pre-delivery halts in Steps 1/1a/1b/1c, and `Caller.refuse` applies it when preparation
refuses before the executable runs.

## Outputs

| Effect | Produced when |
|---|---|
| Main's advance on the branch | Relative path, Step 1a |
| Audit findings joined on the instance branch | Both topologies, Step 1b |
| Whole-folder seal, acceptance or verbatim deferrals, existing PM item Sealed, clean new branch commit | Caller action invoked by the executable |
| `close_verdict.md` in the sealed folder, holding the close's record, in the same seal commit | Caller action, only when the chain handed this run the close's record (Step 2) |
| `files_and_lines.md` in the sealed folder, the files and lines the change touched in each repository holding its branch, in the same seal commit | Caller action, only when the chain told this run that the change walked the small lane (Step 2) |
| Delivery merges and proved delivery disk/registration/ref absence | Executable complete result |
| Joined audit cleanup | Proved delivery success only, Step 4 |
| Existing-folder halt report, raw terminal observations and read-only recovery evidence | Any halt; delivery halts perform no automatic recovery or audit cleanup |

## Critical Rules

- PM posture only; no seal without the newest developer closing marker or over an unreal deferral.
- Resolve the complete development-path contract once. Both topologies use the same tool invocation.
- Keep relative advance policy and both-topology audit joins before invocation. This skill runs no suite and calls no gate tool.
- Keep the builder, inputs, action and its dependencies outside delivery cleanup. Execute from a
  stable absolute directory; materialize the adopted action once before its source can disappear.
- Keep supplied runtime attribution, optional absence, role-specific values and ordered entries.
- Caller bookkeeping moves the whole carving before editing the destination; it commits only on
  the instance branch and emits its actual seal SHA. It performs no delivery merge or cleanup.
  It writes `close_verdict.md` only from the close's record the chain handed this run, unchanged, and no other step of this skill writes one. A run handed no record writes none. Step 1 refuses it for that absence unless the project card on `main` reads `Test command: none`. It writes `files_and_lines.md` only from the size record preparation read before delivery started, unchanged, and reads no worktree to write it. Preparation reads that record only when the chain told this run that the change walked the small lane, and copies each repository's `git diff --numstat main...<key>` lines into it unaltered. A read that fails halts the seal before anything is merged. A run not told reads no numbers, writes no `files_and_lines.md`, and refuses nothing for its absence.
- Delivery merges and delivery-worktree/ref removal belong exclusively to the executable.
- Read the complete terminal block together with process exit. Keep every public halt code distinct
  and preserve raw unproved results and unavailable evidence.
- Delivery halt means no abort, rollback, retry, recovery teardown or audit cleanup. Report partial
  landings without rewriting the tool verdict.
- Audit cleanup follows proved delivery success only. No post-delivery commit on `main`.
- Halt without prompting, write in an existing destination, and return the actual report path.

## Runnable caller recipes

These are the executed subject, not illustrative pseudocode. Materialize `caller-delivery` as
specified in Step 2. It extracts and materializes `caller-seal-action` from `caller_source`.
The process and filesystem ports are supplied to their callers; production builds them only at the
entry point, and controlled-result tests supply recording fakes through those same parameters.

<!-- caller-close-check -->
```python
#!/usr/bin/env python3
"""Refuse a seal handed no record of the close's whole-suite run, unless the card has no suite."""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

__version__ = "1.0.0"

# The close's record, as the chain hands it to this run, and the head of its line for the
# whole-suite run (`chain_development.py` names the same variable and writes the same line).
CLOSE_VERDICT_VARIABLE = "KENSAIAPP_CLOSE_VERDICT"
WHOLE_SUITE_PREFIX = "Whole-suite run: close — "

# The seal calls no tool to read the card, so the line is read here the way the run that issued the
# command reads it. A missing line and an empty value stay two answers: the report says which.
_CARD_LINE = re.compile(r"^\s*\**Test command:\**\s*(.*)$")
_CARD_COMMENT = re.compile(r"\s*<!--.*?(?:-->|$)")
_NO_SUITE = "none"

_HANDED_NO_RECORD = "The seal was handed no record of the close's whole-suite run."
_NOTHING_MOVED = "Nothing was advanced, joined, sealed, merged or removed."
NAMES_A_COMMAND = (
    f"{_HANDED_NO_RECORD} The project card on `main` reads `Test command: {{command}}`. On a card "
    "that names a command, the seal takes a change to `main` only with the record of the "
    "close's whole-suite run. "
    f"{_NOTHING_MOVED} Walk the change again. Its close runs the whole suite once, and a close "
    "that passes hands the seal the record.")
EMPTY_VALUE = (
    f"{_HANDED_NO_RECORD} The project card on `main` has a `Test command:` line with an empty "
    "value. An empty value names no command, and only `none` says that the product has no whole "
    f"suite. {_NOTHING_MOVED} Write the whole suite's command on that line, or `none` for a "
    "product with no suite, then walk the change again.")
CARD_UNREADABLE = (
    f"{_HANDED_NO_RECORD} The project card on `main` cannot be read, so the seal cannot tell "
    f"whether the product has a whole suite. {_NOTHING_MOVED} Make the project card on `main` "
    "readable, with a `Test command:` line that names the whole suite or reads `none`, then "
    "walk the change again.")
NO_COMMAND_LINE = (
    f"{_HANDED_NO_RECORD} The project card on `main` has no `Test command:` line, so the seal "
    f"cannot tell whether the product has a whole suite. {_NOTHING_MOVED} Add a `Test command:` "
    "line to that card that names the whole suite or reads `none`, then walk the change again.")
USAGE = "usage: {program} --card <the project card on main>"


class Files:
    def read(self, path: Path) -> str | None:
        """The text at `path`, or `None` when it cannot be read."""
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None


def card_test_command(card: str) -> str | None:
    """The value of the card's first `Test command:` line, its markup and comment cut. Empty when
    the line names nothing, `None` when the card has no such line."""
    for line in card.splitlines():
        found = _CARD_LINE.match(line)
        if not found:
            continue
        value = _CARD_COMMENT.sub("", found.group(1)).strip()
        if len(value) > 1 and value.startswith("`") and value.endswith("`") \
                and "`" not in value[1:-1]:
            value = value[1:-1].strip()
        return value
    return None


class CloseCheck:
    def __init__(self, *, files: Files, environ: Mapping[str, str]) -> None:
        self.files = files
        self.environ = environ

    def refusal(self, card: Path) -> str | None:
        """`None` when the seal may go on: it was handed the close's whole-suite run, or the card
        at `card` reads `none`. Otherwise the text the halt report quotes."""
        record = self.environ.get(CLOSE_VERDICT_VARIABLE, "")
        if any(line.startswith(WHOLE_SUITE_PREFIX) for line in record.splitlines()):
            return None
        text = self.files.read(card)
        if text is None:
            return CARD_UNREADABLE
        command = card_test_command(text)
        if command is None:
            return NO_COMMAND_LINE
        if not command:
            return EMPTY_VALUE
        if command.lower() == _NO_SUITE:
            return None
        return NAMES_A_COMMAND.format(command=command)


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 2 or arguments[0] != "--card":
        print(USAGE.format(program=Path(sys.argv[0]).name), file=sys.stderr)
        return 1
    refusal = CloseCheck(files=Files(), environ=os.environ).refusal(Path(arguments[1]))
    if refusal is None:
        return 0
    print(refusal, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
```

<!-- caller-delivery -->
```python
#!/usr/bin/env python3
"""Materialize a literal bookkeeping action and retain delivery observations outside cleanup."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

__version__ = "1.0.0"

# The lane the chain tells this run a change walked (`chain_development.py` names the same
# variable and value). Only a run told `small` reads the size record.
LANE_VARIABLE = "KENSAIAPP_LANE"
LANE_SMALL = "small"


class State(str, Enum):
    COMPLETE = "complete"
    HALT = "halt"


class Role(str, Enum):
    PRODUCT = "product"
    INSTANCE = "instance"


class Halt(str, Enum):
    PRECONDITION = "deliver-precondition-failed"
    CONFLICT = "merge-conflict"
    HOOK = "merge-hook-failed"
    PARTIAL = "instance-merge-after-product"
    TEARDOWN = "teardown-failed"
    DELIVERY = "delivery-failed"


def terminal_result(observation: dict, roles: tuple[Role, ...]) -> dict:
    """Recognize only a complete public block for these roles and its matching process exit."""
    delivered = ",".join(role.value for role in roles)
    completes = {f"delivery: complete\ndelivered: {delivered}\ncleanup: complete\n": delivered}
    if roles == (Role.PRODUCT, Role.INSTANCE):
        completes["delivery: complete\ndelivered: instance\nempty: product\n"
                  "cleanup: complete\n"] = Role.INSTANCE.value
    if observation["exit"] == 0 and observation["stdout"] in completes:
        return {"state": State.COMPLETE, "delivered": completes[observation["stdout"]],
                "cleanup": "complete", "code": None, "proved": True}
    prefixes = ["none"] + [",".join(role.value for role in roles[:size])
                            for size in range(1, len(roles) + 1)]
    if observation["exit"] == 1:
        for code in Halt:
            for prefix in prefixes:
                block = (f"delivery: halt\nhalt: {code.value}\ndelivered: {prefix}\n"
                         "cleanup: incomplete\n")
                if observation["stdout"] == block:
                    return {"state": State.HALT, "delivered": prefix, "cleanup": "incomplete",
                            "code": code, "proved": True}
    return {"state": State.HALT, "delivered": "unproved", "cleanup": "unproved",
            "code": Halt.DELIVERY, "proved": False}


class Files:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def write(self, path: Path, content: str) -> None:
        path.write_text(content, encoding="utf-8")

    def directory(self) -> Path:
        return Path(tempfile.mkdtemp(prefix="seal-caller-", dir=self.root)).resolve()

    def exists(self, path: Path) -> bool:
        return path.exists()

    def is_directory(self, path: Path) -> bool:
        return path.is_dir()


class Processes:
    def run(self, argv: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True)


@dataclass(frozen=True)
class Prepared:
    directory: Path
    configuration: dict
    argv: list[str]
    before: dict


class Caller:
    def __init__(self, *, files: Files, processes: Processes, environ: dict[str, str]) -> None:
        self.files = files
        self.processes = processes
        self.environ = environ

    def _json(self, path: Path, value: object) -> None:
        self.files.write(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")

    def _observe(self, repo: Path, *arguments: str) -> dict:
        argv = ["git", "-C", str(repo), *arguments]
        try:
            result = self.processes.run(argv, cwd=self.files.root)
            absence_check = arguments[:3] == ("show-ref", "--verify", "--quiet") or (
                arguments == ("rev-parse", "-q", "--verify", "MERGE_HEAD")
            )
            available = result.returncode == 0 or (absence_check and result.returncode == 1)
            return {"argv": argv, "available": available,
                    "exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
        except OSError as error:
            return {"argv": argv, "available": False, "exit": None,
                    "stdout": "", "stderr": str(error)}

    def _snapshot(self, contract: dict) -> dict:
        records = {}
        for role in ("product", "instance") if contract.get("kind") == "fixed" else ("instance",):
            if not all(isinstance(contract.get(f"{role}_{name}"), str)
                       for name in ("repo", "worktree")):
                continue
            repo, worktree = Path(contract[f"{role}_repo"]), Path(contract[f"{role}_worktree"])
            try:
                disk = {"available": True, "present": self.files.exists(worktree)}
            except OSError as error:
                disk = {"available": False, "present": None, "diagnostics": str(error)}
            records[role] = {
                "repo": str(repo), "worktree": str(worktree), "disk": disk,
                "main_head": self._observe(repo, "rev-parse", "--verify", "refs/heads/main"),
                "change_head": self._observe(worktree, "rev-parse", "--verify", "HEAD"),
                "main_parents": self._observe(repo, "show", "-s", "--format=%P", "main"),
                "registrations": self._observe(repo, "worktree", "list", "--porcelain"),
                "change_ref": self._observe(repo, "show-ref", "--verify", "--quiet",
                                            "refs/heads/" + str(contract.get("key", ""))),
                "primary_merge_head": self._observe(
                    repo, "rev-parse", "-q", "--verify", "MERGE_HEAD"
                ),
                "primary_unmerged": self._observe(repo, "ls-files", "-u"),
                "change_merge_head": self._observe(
                    worktree, "rev-parse", "-q", "--verify", "MERGE_HEAD"
                ),
                "change_unmerged": self._observe(worktree, "ls-files", "-u"),
            }
        return records

    def _numstat(self, role: Role, worktree: Path, key: str) -> str:
        argv = ["git", "-C", str(worktree), "diff", "--numstat", f"main...{key}"]
        result = self.processes.run(argv, cwd=self.files.root)
        if result.returncode:
            message = (f"the size record could not be read for the {role.value} repository, "
                       f"because git diff --numstat main...{key} exited {result.returncode} "
                       "in its change worktree")
            detail = result.stderr.strip()
            raise OSError(f"{message}: {detail}" if detail else message)
        return result.stdout

    def size_record(self, contract: dict) -> str | None:
        """Each delivery repository's numstat against `main` as printed, the instance's first;
        `None` unless the chain told this run the change walked the small lane."""
        if self.environ.get(LANE_VARIABLE) != LANE_SMALL:
            return None
        key = contract["key"]
        record = "Repository: instance\n" + self._numstat(
            Role.INSTANCE, Path(contract["instance_worktree"]), key)
        if Role.PRODUCT.value in contract.get("delivery_repos", []):
            record += "Repository: product\n" + self._numstat(
                Role.PRODUCT, Path(contract["product_worktree"]), key)
        return record

    def prepare(self, path: Path) -> Prepared:
        """Copy public inputs unchanged; extract the adopted action once without executing it."""
        configuration = json.loads(self.files.read(path.resolve()))
        contract = configuration["contract"]
        directory = self.files.directory()
        core = Path(configuration["core"]).resolve()
        builder = core / "tools/kensai/entrypoints/commit_builder/commit_builder.py"
        delivery = core / "tools/deliver_change.py"
        for name in ("instance_worktree", "product_worktree"):
            value = contract.get(name)
            if isinstance(value, str):
                removed = Path(value).resolve()
                if any(location.is_relative_to(removed) for location in (directory, core)):
                    raise ValueError("caller inputs, executable and builder must survive cleanup")
        # The seal commits after the product merge, so a directional the builder would refuse
        # is refused here, while nothing has landed.
        check = self.processes.run(
            [sys.executable, str(builder), "--repo", contract["instance_worktree"],
             "check-directional", "--directional", configuration["bookkeeping"]["directional"]],
            cwd=directory,
        )
        if check.returncode:
            raise ValueError(f"bookkeeping.directional refused: {check.stderr.strip()}")
        # Read while both change worktrees exist, before the first file is written, so a refused
        # read leaves nothing half-prepared and the delivery command is never issued.
        size_record = self.size_record(contract)
        for name in ("contract", "merges"):
            self._json(directory / f"{name}.json", configuration[name])
        source = self.files.read(Path(configuration["caller_source"]))
        matches = re.findall(r"<!-- caller-seal-action -->\n```python\n(.*?)\n```", source, re.S)
        if len(matches) != 1:
            raise ValueError("adopted source must contain exactly one caller-seal-action block")
        self.files.write(directory / "action.py", matches[0] + "\n")
        self._json(directory / "action-config.json", {
            "contract": contract, "bookkeeping": configuration["bookkeeping"],
            "builder": str(builder), "evidence": str(directory / "seal-evidence.json"),
            "size_record": size_record,
        })
        self._json(directory / "seal.json", {"argv": [
            sys.executable, str(directory / "action.py"), str(directory / "action-config.json"),
        ]})
        argv = [sys.executable, str(delivery), "--contract", str(directory / "contract.json"),
                "--merges", str(directory / "merges.json"),
                "--seal-action", str(directory / "seal.json"), "--builder", str(builder)]
        self._json(directory / "invocation.json", {"argv": argv, "cwd": str(directory),
                                                   "caller_source": configuration["caller_source"]})
        before = self._snapshot(contract)
        self._json(directory / "before.json", before)
        return Prepared(directory, configuration, argv, before)

    def _seal_evidence(self, prepared: Prepared) -> dict:
        path = prepared.directory / "seal-evidence.json"
        try:
            if not self.files.exists(path):
                return {"available": False, "diagnostics": "no action evidence recorded"}
            return {"available": True, **json.loads(self.files.read(path))}
        except (OSError, ValueError, TypeError) as error:
            return {"available": False, "diagnostics": str(error)}

    def _recovery(self, prepared: Prepared, evidence: dict) -> dict:
        records = self._snapshot(prepared.configuration["contract"])
        for role, record in records.items():
            prior = prepared.before.get(role, {})
            old = prior.get("main_head", {})
            intended = (prior.get("change_head", {}).get("stdout", "").strip()
                        if role == "product" else evidence.get("seal_sha"))
            head, parents = record["main_head"], record["main_parents"]
            merge_head = record["primary_merge_head"]
            known = (old.get("exit") == 0 and head["exit"] == 0 and parents["exit"] == 0
                     and bool(intended) and merge_head["available"])
            record["intended_landing"] = (
                head["stdout"].strip() != old.get("stdout", "").strip()
                and parents["stdout"].split() == [old["stdout"].strip(), intended]
                and merge_head["exit"] == 1
            ) if known else None
            record["intended_tip"] = intended
        return records

    def _report_directory(self, contract: dict) -> Path:
        worktree = Path(contract["instance_worktree"])
        root = Path("system/projects") / contract["project"] / "journey/tobiishi"
        key = contract["key"]
        if self.files.is_directory(worktree):
            candidates = [worktree / root / key, worktree / root / "trail" / key]
        else:
            candidates = [Path(contract["instance_repo"]) / root / key]
        candidates.append(Path(contract["instance_repo"]) / root)
        for candidate in candidates:
            if self.files.is_directory(candidate):
                return candidate
        raise OSError(
            "no existing change folder or primary tobiishi root can hold halt_report.md"
        )

    def _report(self, contract: dict, outcome: dict) -> None:
        path = self._report_directory(contract) / "halt_report.md"
        outcome["halt_report"] = str(path)
        content = (f"# Delivery halt — {outcome['halt_reason']}\n\n"
                   f"Delivered: {outcome['delivered']}\nCleanup: {outcome['cleanup']}\n"
                   f"Terminal landing proved: {outcome['landing_proved']}\n\n"
                   "The captured terminal verdict is retained. Recovery observations below are "
                   "read-only; unavailable observations carry their diagnostics.\n\n```json\n")
        content += json.dumps(outcome, indent=2, ensure_ascii=False) + "\n```\n"
        self.files.write(path, content)

    def refuse(self, path: Path, error: Exception) -> dict:
        """Report a preparation refusal where a delivery halt would go; no tool ran."""
        contract = json.loads(self.files.read(path.resolve()))["contract"]
        outcome = {"step": "tobiishi-seal", "key": contract.get("key"), "artifact": None,
                   "status": "halt", "halt_reason": Halt.PRECONDITION.value,
                   "observations": {"exit": None, "stdout": "",
                                    "stderr": f"preparation refused before delivery: {error}"},
                   "delivered": "none", "cleanup": "incomplete",
                   "audit_cleanup_eligible": False, "landing_proved": False}
        self._report(contract, outcome)
        return outcome

    def deliver(self, prepared: Prepared) -> dict:
        """Invoke once; accept proved terminal results and perform no recovery effects on halt."""
        try:
            result = self.processes.run(prepared.argv, cwd=prepared.directory)
            observation = {
                "exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
            }
        except OSError as error:
            observation = {"exit": None, "stdout": "", "stderr": str(error)}
        contract = prepared.configuration["contract"]
        roles = (
            (Role.PRODUCT, Role.INSTANCE) if contract.get("kind") == "fixed" else (Role.INSTANCE,)
        )
        terminal = terminal_result(observation, roles)
        success = terminal["state"] == State.COMPLETE
        outcome = {"step": "tobiishi-seal", "key": contract.get("key"), "artifact": None,
                   "status": "ok" if success else "halt", "observations": observation,
                   "delivered": terminal["delivered"], "cleanup": terminal["cleanup"],
                   "audit_cleanup_eligible": success,
                   "landing_proved": terminal["proved"]}
        evidence = self._seal_evidence(prepared)
        outcome["seal_evidence"] = evidence
        if not success:
            outcome["halt_reason"] = terminal["code"].value
            outcome["recorded_before"] = prepared.before
            outcome["recovery"] = self._recovery(prepared, evidence)
            self._report(prepared.configuration["contract"], outcome)
        self._json(prepared.directory / "result.json", outcome)
        return outcome


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("error: supply the caller configuration JSON path", file=sys.stderr)
        return 1
    caller = Caller(files=Files(Path(tempfile.gettempdir())), processes=Processes(),
                    environ=dict(os.environ))
    try:
        prepared = caller.prepare(Path(arguments[0]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        try:
            outcome = caller.refuse(Path(arguments[0]), error)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as unplaced:
            print(f"error: {error}; no halt report placed: {unplaced}", file=sys.stderr)
            return 1
        print(json.dumps(outcome, ensure_ascii=False))
        print(f"error: {outcome['halt_reason']}; inspect {outcome['halt_report']}",
              file=sys.stderr)
        return 1
    try:
        outcome = caller.deliver(prepared)
        print(json.dumps(outcome, ensure_ascii=False))
        if outcome["status"] != "ok":
            print(f"error: {outcome['halt_reason']}; inspect {outcome['halt_report']}",
                  file=sys.stderr)
            return 1
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
```

<!-- caller-seal-action -->
```python
#!/usr/bin/env python3
"""Caller-owned bookkeeping; delivery and recovery remain outside this action."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

__version__ = "1.0.0"

# The close's record, handed to this run by the chain after a close that made a run
# (`chain_development.py` names the same variable), and the file it is written to in the sealed
# folder.
CLOSE_VERDICT_VARIABLE = "KENSAIAPP_CLOSE_VERDICT"
CLOSE_VERDICT_FILE = "close_verdict.md"

# The file the size record preparation handed this run is written to in the sealed folder.
SIZE_RECORD_FILE = "files_and_lines.md"


class Processes:
    def run(self, argv: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True)


class Files:
    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def write(self, path: Path, content: str) -> None:
        path.write_text(content, encoding="utf-8")

    def exists(self, path: Path) -> bool:
        return path.is_file()

    def ensure_directory(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)


class SealAction:
    def __init__(self, *, files: Files, processes: Processes, environ: dict[str, str]) -> None:
        self.files = files
        self.processes = processes
        self.environ = environ

    def _run(self, worktree: Path, argv: list[str]) -> str:
        result = self.processes.run(argv, cwd=worktree)
        if result.returncode:
            raise OSError(f"{argv!r} exited {result.returncode}: {result.stderr}")
        return result.stdout

    def seal(self, configuration: Path) -> dict:
        supplied = json.loads(self.files.read(configuration))
        contract, bookkeeping = supplied["contract"], supplied["bookkeeping"]
        worktree = Path(contract["instance_worktree"])
        project, key = contract["project"], contract["key"]
        size_record = supplied.get("size_record")
        if size_record is not None and not isinstance(size_record, str):
            raise ValueError("size_record must be a string or null: preparation hands this "
                             "run the record as text")
        root = Path("system/projects") / project / "journey/tobiishi"
        source, destination = root / key, root / "trail" / key
        self.files.ensure_directory(worktree / destination.parent)
        self._run(worktree, ["git", "-C", str(worktree), "mv", str(source), str(destination)])
        request = destination / "change_request.md"
        deferred = bookkeeping["deferred"]
        verdict = "sealed with deferrals" if deferred else "accepted"
        record = (f"\n**Sealed:** {bookkeeping['date']} — {verdict}; "
                  "merged to `main` via `--no-ff`.\n")
        record += "".join(line + "\n" for line in deferred)
        self.files.write(worktree / request, self.files.read(worktree / request) + record)
        edited = [str(request)]
        close_record = self.environ.get(CLOSE_VERDICT_VARIABLE, "")
        if close_record.strip():
            record_path = destination / CLOSE_VERDICT_FILE
            self.files.write(worktree / record_path, close_record.rstrip("\n") + "\n")
            edited.append(str(record_path))
        if size_record is not None:
            size_path = destination / SIZE_RECORD_FILE
            self.files.write(worktree / size_path, size_record)
            edited.append(str(size_path))
        context = Path("system/projects") / project / "contexts/CONTEXT_PM.md"
        if self.files.exists(worktree / context):
            content = self.files.read(worktree / context)
            heading = "## Current change — PM view"
            position = content.find(heading)
            if position < 0:
                raise ValueError("existing PM context has no current change item")
            end = content.find("\n## ", position + len(heading))
            end = len(content) if end < 0 else end
            item = content[position:end]
            updated, count = re.subn(r"(?m)^\*\*Status:\*\* Open$", "**Status:** Sealed", item)
            if count != 1:
                raise ValueError("existing current change must have exactly one Open status")
            self.files.write(worktree / context, content[:position] + updated + content[end:])
            edited.append(str(context))
        argv = [sys.executable, supplied["builder"], "--repo", str(worktree), "commit",
                "--staged", str(source), str(destination), "--add", *edited,
                "--subject", f"seal: {key} — {verdict}, moved to trail/", "--actor", "pm",
                "--directional", bookkeeping["directional"]]
        for name in ("surface", "co_authored_by", "reasoning_effort", "claude_session"):
            if name in bookkeeping:
                argv.extend(["--" + name.replace("_", "-"), bookkeeping[name]])
        self._run(worktree, argv)
        seal_sha = self._run(worktree, ["git", "-C", str(worktree), "rev-parse", "HEAD"]).strip()
        if self._run(worktree, ["git", "-C", str(worktree), "status", "--porcelain"]):
            raise OSError("seal commit left an unclean worktree")
        evidence = {"seal_sha": seal_sha}
        self.files.write(Path(supplied["evidence"]), json.dumps(evidence, indent=2) + "\n")
        return evidence


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("error: supply the action configuration JSON path", file=sys.stderr)
        return 1
    try:
        action = SealAction(files=Files(), processes=Processes(), environ=dict(os.environ))
        print(json.dumps(action.seal(Path(arguments[0]))))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
```
