---
name: dependency-repair
description: >-
  Repairs a product's main gone red by itself — a dependency audit reading advisories published after
  the last green run — on a branch off main, and merges it. It runs the audit the product's NFDR names
  and answers every advisory by the rules development-security uses — an allowed fix (a bump to the
  fixed release, a renamed identifier, a major bump), an exception for an advisory the product does
  not reach (in the product's exception record, with a row in the instance upkeep register), and a
  question for the owner where the only fix is forbidden. It makes no suite run, so the close of the
  walk that launched it is the first whole-suite run its repair meets. It writes a committed report
  whose first line says merged or stopped, or closes with nothing-to-repair when main is not red from
  its audit. Halts outside a senior-engineer session or the senior-engineer subagent.
when_to_use: >-
  Use when a product's main is red with no commit behind it and the cause is its dependency audit —
  "main went red by itself", "repair main", "the audit turned main red", "fix the advisories on main",
  "dependency-repair". Do not use on a change's branch (development-security reviews that), for a red
  a commit made (that is the change's own), for holes in the code, or to decide what to do with what
  the repair leaves (the PM's).
license: MIT
metadata:
  author: Eyal Golan
  version: "2.1.2"
  created: "2026-10-24"
  category: execution
  tags: dependencies, advisories, repair, main, senior-engineer
  risk: safe
---

# Dependency Repair

## Purpose

A product's `main` can turn red with nobody committing to it: its dependency audit reads advisories
published after the last green run. This skill repairs that red on a branch off `main`, under the
owner's rules, and merges the branch. It makes no suite run. A `merged` repair is taken onto the branch
of the change whose walk launched it, so that walk's close is the first whole-suite run the repair
meets, after the repair is already on `main`.

**The rules are not here.** Which audit runs, the rules a repair is held to, the one answer each
advisory takes, the exception record, its window and the upkeep row, and how a forbidden move waits for
the end are `<CORE>/prompts/senior_engineer_repair_dependencies.md` — the same file
`development-security` reads for its dependency half. Read it in full before Step 3 and apply it. This
file owns only the run: the posture gate, the branch, the report, the merge and the commits.

**Announce at start:** "I'm using the dependency-repair skill to repair `main`'s dependency audit on a
branch off `main`."

## Posture

**The seat is read first, not judged.** Before anything else, run
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" senior-engineer`. Exit 0 passes this gate and exit 1
halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
that acts unattended gates to its seat*).

**Senior Engineer only.** Run in a `senior-engineer:` session or as the `senior-engineer` subagent.
Invoked from anywhere else, halt at once, say the posture is wrong, and name the way in. The seat's
contract is `<CORE>/roles/loaders/senior_engineer_global.md`. The gate is here because the run commits
and merges into `main` with nobody answering
(`<CORE>/doctrine/setup/authoring_layers.md` § *A skill that acts unattended gates to its seat*).

## Input

**The project** — `system/projects/<project>/`. Everything else is resolved from it.

**A relaunch** names the last report, `system/projects/<project>/docs/dependency-repair/<key>_report.md`,
and carries **the owner's answers**, each naming the question it answers in that report's § *Why the
run stopped*: the move allowed, or declined. Read the report first.

- **After `stopped`** the allowed repairs are already on `main`: open a fresh branch (Step 1) and
  answer only the questions.
- **After `unmerged`** the allowed repairs are only on that report's branch: continue on it — skip
  Step 1's branch, resolve its worktrees with the `development_path.py` call, and go to Step 3 with the
  questions answered — so the repairs reach `main` with the rest.

## The work, in order

### 1. Open the repair's branch

The key is `<YYYY-MM-DD>_dependency-repair`, today's date; where a branch of that name already exists in
the instance or the product's repository, add `-2`, `-3` and so on until none does. Open it with the
command the chain uses for a change:

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/create_change_worktree.py" \
  --instance "$(git rev-parse --show-toplevel)" --project <project> --key <key>
```

It cuts branch `<key>` from `main`'s `HEAD` and makes the instance worktree, and a second worktree in
the product's own repository when it has one, then runs the card's `Setup command:` there. A non-zero
exit is a stop: report its `error`, `message`, `changed` and `repos` as printed. Then resolve the path
contract from the instance worktree:

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/development_path.py" resolve --format json \
  --worktree "<instance worktree>" --project <project> --key <key>
```

Its `code_worktree` holds the product's code and its `pipeline_worktree` the instance's files; for a
product inside the instance they are one. Read the product's `docs/nfdr.md` from the `code_worktree`. A
product with no NFDR names no audit.

**Never run the product's code in its main checkout** — every command below runs in the worktrees
(`<CORE>/roles/CROSS_ROLE.md` § *Every seat — a run leaves the product's main checkout as it found it*).

### 2. Check that `main` is red, and that the red is its audit's

The branch is `main` as it stands. **The red is the audit's** — the red this skill exists for is the
audit reporting advisories, whether or not the product's suite runs the audit. Run the audit the shared
file's § *The audit command is the product's, not yours* names, in the `code_worktree`, with its standard
output and its standard error each captured to its own file in `<scratch>`, a folder made with
`mktemp -d` outside the worktrees. **Where the NFDR's audit is `cargo audit`**, the audit of a Rust
product's dependencies, add `--json` to the command unless it already asks for JSON output, with
`--json` or any other spelling. Adding `--json` is the one change you make to the NFDR's command. Every
other word of it runs as the NFDR writes it. Give both files to `normalise`, then give its list and the
product's exception record to `find-lapsed`, with the NFDR's window as `--window` where it names one.
A `cargo audit`'s two files go to `normalise` with `--from cargo-audit`. Every other audit's two files
go to `normalise` with no `--from`. The calls are the shared file's § *The bookkeeping goes through one
tool*. An advisory whose entry comes back **holding** is answered. Output that `normalise` refuses
counts as an audit that cannot run, and the closing message quotes the refusal. **No audit named, an
audit that cannot run, or no advisory it has not already answered** — an exception within its window is
answered — → there is no red of the audit's.

Then there is nothing this skill repairs: nothing has been committed, so remove `<scratch>`
(`rm -rf "<scratch>"`, in a command of its own), remove the worktrees
and delete branch `<key>` (Step 6's clean-up), write no report, and say in the closing message
`nothing-to-repair` and which case it was. Otherwise go on.

### 3. Answer every advisory

Apply `<CORE>/prompts/senior_engineer_repair_dependencies.md` to every advisory, in its order — except
an advisory the owner's answer on a relaunch settles: **allowed** → take that move, the owner's answer
lifting the rule that forbade it for that move only, and note the answer in the report; **declined** →
report it for the PM. Make the fixes in the `code_worktree`. Write each exception through the tool, as
the shared file's § *The exception record* says: `lapse-date` for its lapse date, `write-record entry`
or `write-record renewal` for the entry in the `code_worktree`, then `write-upkeep` for its row in
`system/upkeep.md` in the `pipeline_worktree`. A refusal from the tool is never made up for by hand.
Once every advisory is answered, remove `<scratch>` (`rm -rf "<scratch>"`, in a command of its own).
A forbidden move is noted as a question and the run carries on. Commit the changes in the `code_worktree` (§ *Commit*, the `dependencies` row).

### 4. No suite run

This skill makes no run of the card's `Test command:` (`<CORE>/doctrine/flow/development_flow.md` § *The stages*, the close paragraph). A bump it takes stays, a major bump included, and nothing here undoes it. Re-run the audit once the repairs are in, and keep that output.

### 5. Decide the outcome, write the report and commit it

The outcome is decided now, before anything merges, the first that applies:

- **`stopped`** — the report lists a question for the owner; the allowed repairs still merge in Step 6, since they already help `main`;
- **`merged`** — nothing is asked.

A report from before the close ran the whole suite may read `unmerged`, the verdict a red suite run gave then. No run writes it now, and a relaunch after one continues on its branch (§ *A relaunch*).

Write `system/projects/<project>/docs/dependency-repair/<key>_report.md` in the `pipeline_worktree`
(§ *The report*) with that verdict, then check its verdict line with the tool:

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" check-verdict \
  --report "<pipeline_worktree>/system/projects/<project>/docs/dependency-repair/<key>_report.md"
```

Where the tool refuses the line, correct it to the bare form § *The report* gives and check again. The
report is never committed with a verdict line the tool refuses. Then commit it with the upkeep rows
(§ *Commit*, the `report` row).

### 6. Merge, then clean up

On `merged` or `stopped`, merge branch `<key>` into `main` in each repository that committed on it,
through the builder — **the product's repository first, the instance last**, so the report lands only
once the code it describes has. `<repository>` is that repository's **main working tree**, standing on
`main` (the first entry `git -C <any worktree> worktree list` prints), because the merge runs there.

The builder refuses a merge to `main` whose branch adds no entry under `## [Unreleased]` in a
`CHANGELOG.md`, unless the merge declares `--user-invisible "<reason>"` (`<CORE>/tools/kensai/domain/commit_builder/changelog_contract.py`,
"A merge into `main` lands only when the branch adds an entry under `## [Unreleased]`"). So every merge
carries an entry or a declaration, and every repository is checked before any of them merges.

**(1) Decide each repository's changelog answer.** For each repository that committed on `<key>`, list
the paths its branch changes since it left `main`, with both sides of a rename counted:

```sh
git -C "<repository>" diff --name-only --no-renames main...<key>
```

The list is the branch's net change. The repository takes the first of these three answers that applies:

- **Declared: the report and its upkeep rows only.** Every listed path is the report,
  `system/projects/<project>/docs/dependency-repair/<key>_report.md`, or `system/upkeep.md`, an empty
  list included. The repository's check and merge carry
  `--user-invisible "the merge carries nothing beyond the dependency repair's report and its upkeep rows"`.
- **An entry.** Map each other listed path to the changelog that logs it. In the instance's
  repository, a root file that `<CORE>/doctrine/setup/kensaiapp_structure.md` § *The changelog — one
  file per product path records what changed for a user of a fresh clone* lists, `uv.lock` and
  `pyproject.toml` among them, maps to `core/tools/CHANGELOG.md`. Every other path maps to
  `<Product path>/CHANGELOG.md`, the exception record included. Each mapped `CHANGELOG.md` that exists
  on the branch gets an entry in (2), and the repository's check and merge carry no declaration. Read
  whether it exists with `git -C "<repository>" cat-file -e <key>:<file>`, where `<file>` is the
  changelog's path from that repository's top.
- **Declared: no changelog.** None of the mapped `CHANGELOG.md` files exists on the branch. The
  repository's check and merge carry `--user-invisible "the product path keeps no changelog"`.

No other case declares a merge user-invisible. Never pass `--user-invisible` on a judgement of your
own that no user sees the change.

**(2) Write the entries, and commit them.** For each `CHANGELOG.md` that (1) gives an entry, read
`<CORE>/templates/product-templates/changelog_template.md` and add one entry under `## [Unreleased]`,
in the form it gives one entry. File it under `### Upgrading` where a clone must act on the change to
keep working, and otherwise under `### Security`, the group Keep a Changelog keeps for vulnerabilities.
The entry names `<project>` in bold, says in your own words what the repair changed for a user of a
fresh clone, and cites each `dependencies` commit on `<key>` in that repository. Where two files in one
repository get an entry, each entry names `<project>`. Commit the entries in the worktree of the
repository that holds the file (§ *Commit*, the `changelog` row), before (3).

**(3) Check every repository before any merge.** Once the last commit on `<key>` has landed in every
repository, run the builder's check in each repository that committed on it, the product's repository
first and the instance last. Pass `--reasoning-effort` exactly as the run's bootstrap names the level,
and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7).

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py" --repo "<repository>" merge \
  --check-only \
  --branch <key> --target-branch main \
  --description "dependency-repair — <what was fixed and excepted, in a phrase>" \
  --branch-commits <each line of: git -C <repository> log main..<key> --oneline> \
  --actor senior-engineer \
  --merge-context "dependency-repair <key>" \
  --surface "<surface>" --co-authored-by "<runtime identity>" \
  --reasoning-effort "<resolved runtime effort>"
```

Where (1) gives the repository a declaration, add `--user-invisible "<reason>"` with (1)'s reason, to
its check here and to its merge in (5). The check writes nothing. Check every repository, even after
one refuses, and keep each exit code and standard error. Decide whether to merge only once every check
has run.

**(4) A refused check stops the run with nothing merged.** If any check exits non-zero, for any reason,
run no merge in any repository and no clean-up. Leave every branch and worktree as it is. Say in the
closing message that no repository merged, name each repository whose check refused, and quote the
builder's standard error for each.

**(5) Merge, once every check has passed.** Only when every check exited 0, run the same command in each
repository without `--check-only`, in the same order and with the same arguments as its check,
`--user-invisible` included. A merge the builder refuses stops the run there: leave every branch and
worktree as it is, and say in the closing message which repository merged and which did not.

**Clean-up.** In each repository, once `git -C <repository> merge-base --is-ancestor <key> main`
holds there — or, from Step 2, when nothing was committed — remove the worktree
(`git -C <repository> worktree remove <worktree>`) and delete the branch, naming the SHA it was checked
at (`git -C <repository> branch -d <key>`, after confirming `git rev-parse <key>` is that SHA).

## The report

Its reader is the owner, or the PM when nobody is watching. Use exactly this shape:

```markdown
# Dependency repair — <project>, <key>

Repair: <stopped | merged>

## Why the run stopped
<one question per forbidden move — the advisory, the move it needs, the record that forbids it, and
what would be done if allowed. Otherwise: none.>

## Left for the PM
<every advisory left unfixed and unexcepted, each exception under the default window ("default window
used — raise it into the NFDR"), each exception the audit does not read ("wire the audit to honor the
exception record"). Otherwise: none.>

## Dependency audit
<the command, cited to the NFDR line that names it, where it ran, and what it reported before and
after the repairs; or why it did not run, or that the NFDR names none.>

## Advisories
| Advisory | Dependency | Answer | What was done | Commit |
|---|---|---|---|---|
<one row per advisory: fixed · excepted · question for the owner · reported for the PM; an existing
exception that holds is a row too. "none" when the audit reported none.>

## Exceptions and upkeep rows
<each exception written, renewed or removed: the record and entry, its reason, its window and lapse
date, whether the audit reads the record, and the upkeep row. "record created", "default window used"
and "register created" where they apply. Otherwise: none.>

## Not checked
<everything the run could not cover and why. Otherwise: none.>
```

**The verdict line is bare**, the first line after the title, lower-case: `stopped` or `merged`, decided in Step 5. `nothing-to-repair` writes no report; it is said in the closing message.

## Commit

Through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply its
variables: **`--actor senior-engineer`**, `--skill dependency-repair`, `--reasoning-effort`, and the
directional resolved as that file says. Never hand-write `git commit` or a trailer.

| Commit | Lands in | Carries |
|---|---|---|
| `dependency-repair: <key> — dependencies` | `code_worktree` | the lockfile and pin bumps, the renamed identifiers, and the exception record's entries (or the record created). Only when Step 3 changed anything |
| `dependency-repair: <key> — report` | `pipeline_worktree` | the report and the `system/upkeep.md` rows (or the register created). Every run that reaches Step 5 |
| `dependency-repair: <key> — changelog` | the worktree of the repository holding the `CHANGELOG.md`: the `code_worktree` for `<Product path>/CHANGELOG.md`, the `pipeline_worktree` for `core/tools/CHANGELOG.md` (one worktree for a product inside the instance) | the entries Step 6 (2) writes under `## [Unreleased]`. Only on `merged` or `stopped`, and only where Step 6 (1) gives an entry. Once in each repository that holds one |

All commit on branch `<key>`, never on `main`; Step 6's merge carries them there.

## Critical rules

- **The rules are the shared file's**, applied as `development-security` applies them; nothing about
  answering an advisory is decided here.
- **Only a red that is the audit's.** No audit, or no advisory left to answer, is
  `nothing-to-repair`, and leaves no branch behind.
- **Merge with no suite run of its own**, product repository first, through the builder, as
  `senior-engineer`, and only once every repository's `merge --check-only` has passed. Each merge
  carries a changelog entry or a `--user-invisible` reason, decided by the paths its branch changes,
  never by a judgement of your own that no user sees it.
- **Never take a forbidden move** the owner has not allowed — gather every one, do all allowed work,
  then stop once.
- **Never run the product's code in its main checkout.**
- **Write and commit the report before the merge**, with the verdict Step 5 decided, on every run that
  reaches Step 5.
