---
version: "3.3.2"
---

# Step outcome contract

How a flow-* step reports its result. The chain
(`core/launchers/change/launcher.sh` → `core/tools/chain_development.py`, run via
`change` / `walk`) is this pipeline's orchestrator, and it **never receives** the
message below — it reads a step's outcome off disk instead, per § *The chain's on-disk transport*,
below.

The message this document defines is what a step returns to whatever session ran it — the human or
subagent that invoked it, not an orchestrator reading it as a spawn contract.

This is layered on, not a replacement: `halt_report.md` (the human-readable halt detail) and the
action-file pattern (`folder_state_handoff.md`) are unchanged. The contract
adds the machine-readable return value that sits on top of them.

---

## The message

Every flow-* subagent ends its run by returning this object as its final output:

```
{
  step:        "development-specs" | "red-behaviour" | "development-design" | "development-plan" | "development-content" | "development-implementation" | "changelog-line" | "development-code-integrity" | "tobiishi-seal",
  status:      "ok" | "halt",
  key:         "<YYYY-MM-DD>_<slug>",   // development-specs discovers it (the active folder name); every later step echoes it
  artifact:    "<filename>" | null,     // the file written on success; null when output is code/merge
  halt_reason: "<code>",                // present only on halt
  halt_report: "<path to halt_report.md>", // present only on halt — a pointer, not content
  language:    { resolved, via, packet } // development-implementation only — required, never null
}
```

- **`status: "ok"`** — the step produced its result with no unresolved blocker.
- **`status: "halt"`** — the step stopped short of its result; `halt_reason` and `halt_report` name why.
- **`key`** — the change key. development-specs discovers it (the single active `<key>/` folder name under
  `journey/tobiishi/`); every later step receives it and echoes it back.
- **`artifact`** — the file written on success (`change_spec.md`, `change_design.md`, …). `null` for
  steps whose output is not a folder artifact: development-implementation writes code, tobiishi-seal seals + merges.
- **`halt_reason` / `halt_report`** — present only on a halt: the reason code, and a **pointer to**
  `halt_report.md` — content, not a value carried in the message itself. A human reads the file for
  detail.
- **`language`** — development-implementation only, and the one field with no `null` case: `resolved` (the
  language, or `"none"`), `via` (`"project.md"` | `"plan"` | `"inference"` | `"none"` — which step of the
  chain answered), and `packet` (the packet's folder, or `null` for the floor; a run that took a
  saved review result names that result's folder and reads no packet). **`packet: null` is a real
  answer; an absent `language` is not.** The chain's equivalent fact is a `Language resolution:` line
  in the closing commit's body (§ *The chain's on-disk transport*); its absence is what halts
  `missing-language` there. This field is required rather than optional because the two states it
  distinguishes are indistinguishable in prose: on 2026-08-21 an implementer skipped language
  resolution entirely, recorded nothing, and read exactly like a run that resolved and had nothing to
  report. A field the schema forces cannot be answered by silence. Added 2026-08-21 with the mandate
  in `<CORE>/doctrine/engineering/languages/README.md` § The resolution chain.

---

## The chain's on-disk transport

The chain (`core/tools/chain_development.py`) never receives the message above. It reads the same
outcome off **declared lines** that the steps already write into their artifacts. The one outcome it reads off a `halt_report.md` instead is `records-owed`, as that halt's row in § *The halts* states. The closing marker carries `Language resolution:`, with its `Deferred:` lines beside it. The code-integrity report carries `Integrity:`. The chain reads no `Suite:`, `Environment:`, `Failing:` or `Whole-suite run:` line from either, whatever such a line says, so a marker written before the close ran the whole suite is read the same way as any other. The design carries
`Needs a plan:` and `Publishes text:`, which the chain reads before the step each line gates runs. Each is read from
the place the list below names:

- **`Language resolution:`** is read from the body of the newest commit in
  `main..<key>` whose subject contains `implementation complete` — development-implementation's
  closing marker (`.claude/skills/development-implementation/prompts/closing_commit.md`
  § *The closing commit*). Newest, because the
  chain walks `git log`'s own order (`chain_development.py`'s `DiskReader.marker_commit`, over
  `Git.commits_ahead`), so a re-implementation's later marker is the one read.
- **`Deferred:`** lines are read from that same marker body, in body order (`chain_development.py`'s `DiskReader.deferrals`), wherever each stands in the body. A `Deferred:` line is the developer's declaration that it could not land a task (`Deferred: task <N> — <the blocked case> — <record>`, or `— depends on task <M> —`). The chain reads them to decide which tasks the commit-shape read leaves unjudged.
- **The commit shape** is read once that marker passes on `Language resolution:`, from
  three more inputs. The branch's `tl_instruction.md` gives each task's lane: a `### Task <N>` block
  with a `#### Behaviours to verify` heading and none of the five one-commit markers in its
  `#### Implement` body is TDD-lane (`DiskReader.tdd_lane_tasks`). On a change whose design reads `Needs a plan: no`, the commit shape is not read, because no `tl_instruction.md` is written for it. The per-task subjects on
  `main..<key>` of the repo the change's code lands in give each task's red and landing commits, in
  that branch's own order (`DiskReader.landed_without_red`, on `DiskReader.code_repo`). And the
  marker body's re-lane note lines, `- Task <N> no red (lane d) — <reason>` or
  `- Task <N> red at baseline (lane f) — <reason>`, each with a non-blank reason, name the tasks the
  developer re-laned (`DiskReader.relaned_tasks`). A task named by a
  `Deferred:` line or a re-lane note is not judged. A saved-red note,
  `- Task <N> red saved as <commit> — <reason>`, names the commit of 7 to 40 hex characters that
  holds that task's red under another suffix (`DiskReader.saved_red_commits`). It counts as the red
  only when it is a non-landing commit of that task, older than its first landing, with a pause
  commit of the change between the two (`DiskReader.paused_between`).
- **`Integrity:`** is read from the first line of `code-integrity-report.md`, on the change branch,
  that starts with it.
- **The changelog step's completion** is read from the change branch's tree, with no declared line.
  The step `changelog-line` succeeds with `artifact: "changelog-report.md"`, and the chain counts it done
  when that file is **committed** on the instance change branch at the change folder's path
  (`chain_development.py`'s `Evidence.COMMITTED_CHANGE_FILE`, read through `Git.branch_has_path`). A
  report that is only in the working tree or only staged does not count. The same committed report
  completes the step when it wrote an entry, when it only reduced the what-left file and when it changed
  no product file, because the report is the evidence the run finished and not a verdict on its
  edits. A run that ends without that committed report takes the existing missing-artifact halt path:
  the walk halts at this step and launches nothing after it. The report carries no declared prefix and
  no verdict vocabulary, so nothing in `record_declarations.py` reads it.
- **`Publishes text:`** is read from the first line of `change_design.md`, on the change branch, that
  starts with it, when the walk reaches the `content` step. Its value is read by first word, which must be
  exactly `yes` (run the step) or `no` (pass it with no launch). `Yes`, `maybe`, an empty value, a missing
  line and a missing file are none of these, and the walk halts `missing-text-verdict` before any launch
  (`chain_development.py`'s `DiskReader.run_verdict`). Adding the line and starting again resumes it.
- **`Needs a plan:`** is read from the first line of `change_design.md`, on the change branch, that
  starts with it, when the walk reaches the `plan` step. Its value is read by first word, as
  `Publishes text:`'s is, and the word must be exactly `yes` (run the step) or `no` (pass it with no
  launch, recording `plan passed — Needs a plan: no`). `Yes`, `maybe`, an empty value, a missing line
  and a missing file are none of these, and the walk halts `missing-plan-verdict` before any launch
  (`chain_development.py`'s `DiskReader.run_verdict`). Adding the line and starting again resumes it.

**The scan.** `core/tools/record_declarations.py` parses a record's text once, with `parse`, into an
immutable `ParsedRecord`. Its table `FIELDS` has one row per declared field, and the row owns that field's prefix,
and how many of its lines are read. This paragraph states none
of those, so the table is the one place to look. A line counts for a field when its own start matches
the row's prefix, after whitespace and then `*`, `_` and `` ` `` are stripped from both ends of the line
and whitespace is stripped again (`record_declarations.py`'s `EMPHASIS` and `parse`). A mention of the
prefix elsewhere in a line does not count. Stripping the wrapping characters means `**Integrity: pass**`
is read as `Integrity: pass`. It does not widen what counts as the value that follows the prefix:
`Integrity: Pass` is a different string from `Integrity: pass` and still fails the pass check below.
One line is read more loosely than that. The language line still counts with a
parenthesised label between the words and the colon, `Language resolution (tasks 1 to 3):`
(`chain_development.py`'s `_LANGUAGE_HEADING`). The developer skill forbids the label, but a
finished, green change does not halt on it.

**What passes:** a `Language resolution:` line, labelled or not, present with any value; on that marker, a red commit older than its oldest landing for every judged TDD-lane task that landed; `Integrity: pass`; and on `security-report.md`, `Security: clean`, `Security: fixed` or `Security: reported`. A `Deferred:` line is a declaration the chain reads, not a halt and not the origin of one. It changes nothing but leaving its task out of the commit-shape read, and a `Deferred:` line whose task cannot be read defers nothing. It never passes a red whole suite: the close's run decides that, under `close-suite-red`.

**The halts**, each against the value on disk that gives it:

| Halt | On disk |
|---|---|
| `missing-language` | no `Language resolution:` line, labelled or plain |
| `missing-red-commit — task <N>[, …]` | a TDD-lane task, neither deferred nor re-laned, landed with no red commit older than its first landing — a `— red` subject, or a commit a saved-red note names — every such task named once, ascending. Never read on a small-lane change, or on a change whose design reads `Needs a plan: no`, because neither has a plan. |
| `unreadable-plan` | `tl_instruction.md` on the branch unreadable when the check runs. Never read on a small-lane change, or on a change whose design reads `Needs a plan: no`, because neither has a plan. |
| `integrity-stopped` | `Integrity: stopped` |
| `missing-integrity` | any other `Integrity:` value, or no `Integrity:` line |
| `security-stopped` | `Security: stopped` |
| `missing-security` | any other `Security:` value than `clean`, `fixed`, `reported` or `stopped`, or no `Security:` line |
| `missing-text-verdict` | `change_design.md` with no `Publishes text:` line, a first word that is neither `yes` nor `no`, or no such file, when the walk reaches `content`; the engine writes a `halt_report.md` and launches nothing |
| `missing-plan-verdict` | `change_design.md` with no `Needs a plan:` line, a first word that is neither `yes` nor `no`, or no such file, when the walk reaches `plan`; the engine writes a `halt_report.md` and launches nothing |
| `no-way-in` | at `red-behaviour`, on a change QA's step applies to, the product's `docs/nfdr.md` on `main` absent, its `**Behave:**` line missing or not reading `behave`, or its `Behave way in` line missing, empty or still holding its three forms; the walk launches nothing, runs QA's step not again, and halts as `no-way-in — <what docs/nfdr.md held> — the product's architecture run (product-architecture) records the way in` |
| `behave-unavailable` | `uv run --locked behave` gave no report of the scenarios' outcomes in the throwaway copy, of QA's verdict or of the close — the command missing, `--locked` refusing an out-of-date `uv.lock`, the scenario folder missing, Behave stopping before it reports, or the copy itself not made; halts as `behave-unavailable — <the command, its exit status and the first line it printed>`, with no new QA run. On a card reading `**Behave:** behave`, the close also halts `behave-unavailable`, before its whole-suite run, when the path tool cannot resolve the change's product (`behave-unavailable — <the path tool's message>`) and when git cannot list the paths a commit of the change branch changed (`behave-unavailable — git could not list the paths commit <short sha> changed in <repo>`). When the change branch has no commit in the product's repository, the halt depends on the card's `Test command:`. On a card that names a command, the close halts `suite-unavailable — no branch <key> in <repo>`, with no run and no Behave. On a card reading `none`, Behave's part halts `behave-unavailable — no branch <key> in <repo>`. |
| `missing-qa-red` | a second end of QA's step with no commit carrying `Role: QA` that changes the scenario folder on the change branch of the product's repository, a commit of QA's record alone not counting; the first such end runs QA's step once more, and a stopped walk started again keeps the count. A run that commits a no-reach record the verdict accepts (QA's record with a `No reach:` line and no `Red commit:` or `Scenario:` line) is not one of these ends, and the walk passes the step on it. On the re-run an accepted ask starts, only such commits made after the ask count, a no-reach record counts only when a commit made after the ask changed it, and the re-run has one retry of its own, whether or not QA's first run spent its retry |
| `qa-record-refused — <reason>` | QA's record at `system/projects/<project>/journey/tobiishi/<key>/qa_record.md` not committed on the instance's change branch, 0 bytes, a slot missing or empty, its `Change:` not the change's key, its `Red commit:` not a commit of the product repository's change branch, or a `Scenario:` line unreadable or naming a scenario Behave did not report for the red commit. A no-reach record halts as `qa-record-refused — the record's No reach: line is empty` when its `No reach:` line carries no value, and as `qa-record-refused — the record carries a No reach: line beside a red` when it also carries a `Red commit:` or `Scenario:` line. Otherwise it is refused for the same defects as a red record when one of its other four slots is missing or empty, or its `Change:` is not the change's key. On the re-run an accepted ask starts, a `Red commit:` naming a commit made before the ask halts as `qa-record-refused — the record's Red commit: <value> was made before the ask`, with no further QA run |
| `qa-red-refused — <reason>` | in the run of the red commit's scenarios, a `new or changed` scenario reported `passed`, or any outcome but `failed`; a `kept` scenario reported any outcome but `passed` or `failed`; no `new or changed` scenario in the record; or a `Role: QA` commit newer than the red commit, or an uncommitted change, touching the scenario folder's `pyproject.toml` or `uv.lock` |
| `qa-main-red — <scenarios>` | a scenario `main` holds not passing at the base, or a `kept` scenario failing in the red run, after the walk's one `dependency-repair` has run. Before that, the chain launches `dependency-repair` once and reads its new report's `Repair:` line: `merged` takes `main`'s advance onto the branch and asks the verdict again, with no new QA run; no new report halts as `qa-main-red — <scenarios>`; any other word halts as `qa-main-red — dependency-repair <word>: <report>`; a refused advance halts as `qa-main-red — main's advance refused after dependency-repair merged (<why>)` |
| `qa-runs-spent — QA's step has run 6 times on <key>` | the change's ask record, `system/logs/chain-qa-<project>-<key>.json`, counting six runs of QA's step across every walk of the change, when QA's retry, an accepted ask or a walk entering at QA's step would start a seventh; the walk launches nothing. A launch the walk's stop command ended is not counted, and neither is a pass of the step with no launch or the verdict asked again after a `merged` repair. An ask accepted when six runs are spent still spends the asking seat's one ask |
| `close-refused — the scenario folder is QA's to change, and the developer changed it in <commits>` | at the close, on a project card on `main` reading `**Behave:** behave`: a commit of the change branch in the product's repository whose body carries `Role: Developer`, and that adds, modifies or deletes a path under the scenario folder, or renames a path from or to it. A merge commit counts only for a path whose content differs from every one of its parents. Each such commit is named newest first, as `<short sha> (<path>, …)`, with `; ` between two. Behave does not run, nothing is launched, and a `tl_instruction.md` task that orders such a commit changes nothing |
| `environment-not-ready — <the Environment: not-ready line, whole>` | at the close, in its whole-suite run at the change branch's tip in a throwaway copy, on a project card on `main` whose `Test command:` names a command: any `Environment:` line the run declared whose text after `Environment: ` begins `not-ready`, whether or not the test command ran, and a test command that exited `127` among them. Where several were not ready, the first in the order printed is the one named. It is read before `suite-unavailable` and `close-suite-red`. Behave does not run, nothing is launched, and the close is not retried |
| `suite-unavailable — <why>` | at the close, on a project card on `main` whose `Test command:` names a command or that cannot be read: a whole-suite run that issued no command and declared no environment not ready, named by the first line the gate run wrote to standard error (a refusal, or an environment unresolved or out of reach), or `the gate tool issued no command and wrote nothing to standard error` when it wrote none. It also covers a close that cannot make a run, named by why: `the project card on main cannot be read`, `the project card on main has no Test command: line`, `no branch <key> in <repo>`, `the product's paths cannot be resolved: <the path tool's message>`, the inputs stops of the plan or of `gate_inputs.md`, `the throwaway copy at <short sha> could not be made: <git's reason>` and `the gate tool could not make the run: <its message>`. These are examples, not the set. A run whose command was issued is never `suite-unavailable`. Behave does not run, nothing is launched, and the close is not retried |
| `close-suite-red — <the whole suite> exited <status> at <short sha> — <what failed> — the full output is in <log>` | at the close: a whole-suite run whose command was issued, that declared no environment not ready, and that did not exit `0`. `<status>` is the exit status, or `without a status` for a run that ended with none, one stopped at its hang limit or killed among them. `<what failed>` is `failing: <test ids>`, each test a pytest short test summary in the run's output names on a `FAILED` or `ERROR` line, the first ten named and the rest counted. On a run that names none it is `its last line: <the run's last non-blank line on standard output, the gate tool's own lines passed over>`, on a run that printed nothing there `its first line on standard error: <that line>`, and it is left out when the run printed nothing at all. `<log>` is the run's whole output under `system/logs/`, and that part is left out when the file could not be written. It stops whatever `Deferred:` lines the developer's closing marker carries, so a red owned by deferred tasks stops the walk too. Behave does not run, nothing is launched, `dependency-repair` is not launched, and the close is not retried |
| `close-red — <scenarios>` | at the close, in its run of every scenario at the change branch's tip in a throwaway copy: any scenario Behave reports with a status other than `passed`, each named as `<location>: <status>` in Behave's report order, the same reading QA's verdict applies to its run on the code before the change. A report naming no scenario halts as `close-red — Behave reported no scenario in the scenario folder at <short sha>`. Nothing is retried, QA's step is not run, and `dependency-repair` is not launched |
| `worktree-not-created — <the worktree command's report>` | on a small-lane change, before the first launch that needs the change's branch and worktree: `create_change_worktree.py`, the command Stage 1 runs on the full lane, exited non-zero and made neither in one of the repositories the change needs. The reason carries the command's `error`, `message`, `changed` and `repos` as it printed them. Nothing is launched, and a half-made pair is not repaired. Where both already stand, as on a resumed walk, they are used as they stand and nothing halts |
| `relabel-failed — <what failed>` | on a small-lane change whose `code-integrity-report.md` calls for the relabel (`development_flow.md` § *The small lane*): a part of the relabel failed. That is a report's move under `small_lane/`, the rewrite of the request's label, the provider's surface, or the commit builder's commit, named as `<command> exited <code>`, `moving <report> failed: <reason>`, `writing change_request.md failed: <reason>` or `no surface for provider <provider>`. The chain first puts back what it changed: the request as it was, both reports in place, nothing staged. What it could not put back follows in parentheses. The walk halts at `code-integrity`, and the label still reads `small`. A start after the halt runs `code-integrity` again, and its landing relabels |
| `records-owed` | a run of `specs`, `design` or `plan` that ended without its artifact and left a `halt_report.md` whose first non-blank line under `## Halt Reason` is exactly `records-owed`, read with HTML comments removed and with its surrounding whitespace, backticks and `**` stripped. The report's `Raised item:` lines name the items the step raised, each read as `<companion path> § <item number> — <item title>` and quoted byte for byte wherever a reason names it. On a project card on `main` whose `**Definition:**` is not exactly `full`, the walk halts as it does on any other halt report. On a `full` card, before it launches `product-docs`, the chain copies each named item that the main checkout's companion does not hold open from the change worktree's companion onto the main checkout's, at the end of its *Raised from downstream* section. Where the main checkout has no companion for the item, the chain first creates one from that companion's template, the file in the templates layer's `product-templates/` folder of the core the walk runs on whose name is the companion's with `_template` before `.md`, the two compared without regard to case. The created companion holds the template's title with its `<…>` token replaced by the project's name, the template's lines before its first `## ` heading, every `## ` heading of the template in order, `None.` under each heading but *Raised from downstream*, and the copied items under *Raised from downstream*. Where the main checkout's companion has no *Raised from downstream* section, the chain first adds the template's heading for that section at the end of the file. The chain commits every companion it writes in one commit on the main checkout's `main`. That commit's `Role:` is the halting step's seat. An item the main checkout already holds open is not copied. An item whose companion has no template stays off the main checkout. The chain writes nothing for it and goes on with the other items, and once the sweep ends, that item is named in `records-owed — not folded`. The chain then launches `product-docs` once per walk, after recording which named items the product's main checkout holds open under *Raised from downstream*. An item has folded when it was held open at that launch and is held open no longer. When the sweep ends `settled` with every item folded, the chain removes the change's worktree and branch in each repository that has them, leaves the change folder on `main` as it is, and launches `development-specs` again. Otherwise it halts at the halting step as `records-owed — the halt report names no raised item: halt_report.md at <path>`, `records-owed — unreadable raised item: <value>`, `records-owed — product-docs already ran in this walk: halt_report.md at <path>`, `records-owed — cannot carry onto main: <repository> is on <branch>` (`detached` when no branch is out), `records-owed — cannot carry onto main: <companion path> has uncommitted changes`, `records-owed — cannot carry onto main: git could not read the status of <companion path>`, `records-owed — cannot carry onto main: no surface for provider <provider>`, `records-owed — carrying onto main failed: commit_builder exited <code>[ (restoring <companion path> exited <code>[; …])]`, `records-owed — product-docs launcher exited <code>`, `records-owed — not folded: <value>[; <value>…]`, `records-owed — product-docs ended <end>` or `records-owed — the old change branch could not be deleted (<why>)` |
| `cross-part-cycle-remains — <step> asked the architect again on <key>: <reason>` | an ask of the architect with a reason, left by a run of `implementation` or `code-integrity` on a full-lane change whose ask record, `system/logs/chain-architect-<project>-<key>.json`, already holds an accepted ask of the architect from either seat. The walk first records `<step> asked the architect — turned down: <step> has spent its one ask` where the asking seat's own ask was the accepted one, and `<step> asked the architect — turned down: the architect's pass has already run on this change` where the other seat's was. It launches nothing |
| `no-amendment — <what was not amended>` | on the way back from an accepted ask of the architect: a re-run of `design` after which no commit made since the ask changed `change_design.md`, or after which that file's `Publishes text:` or `Needs a plan:` first word differs from the one recorded at the ask; or a re-run of `plan` after which no commit made since the ask changed `tl_instruction.md`. `<what was not amended>` is `no commit since the ask changed <file>`, or `the amended design's <line> line reads <now> where it read <then>` |

No value the code does not read produces a halt this table does not list.

`core/tools/chain_development.py` is the reader. Its `DevelopmentChain._bad_verdict` method owns every reason in the table except `missing-text-verdict`, `missing-plan-verdict`, `records-owed`, the seven QA halts, the close's five and the two halts of an ask of the architect, and it owns their order. The two small-lane halts, `worktree-not-created` and `relabel-failed`, are not among them either. They come from the two moves the chain makes on a small-lane change itself: making the branch and worktree before the first launch that needs them, and the relabel after `code-integrity`. The QA halts come from the one verdict that judges QA's red, which fixes their order, and, for `no-way-in`, from the walk reaching QA's step. `qa-runs-spent` comes from the walk about to launch QA's step a seventh time. On the re-run an accepted ask starts, `missing-qa-red` and the `qa-record-refused` reason for a red made before the ask come from two checks the chain makes before it asks the verdict. The two halts of an ask of the architect are `cross-part-cycle-remains` and `no-amendment`. `cross-part-cycle-remains` comes from the answer to an ask of the architect, which the chain gives when the asking run ends and before it judges that run's evidence. `no-amendment` comes from the check that an amended design or plan has landed, which the chain makes when the re-run ends. `records-owed` is read in `DevelopmentChain._settle`, when a run has ended without its artifact, so before `_bad_verdict` has one to judge. The close's five are `close-refused`, `environment-not-ready`, `suite-unavailable`, `close-suite-red` and `close-red`, and the close also gives `behave-unavailable` when the path tool cannot resolve the change's product, when git cannot read the branch's commits, or when it cannot run Behave. The close runs before the audit or the seal is launched, so before `_bad_verdict` has an artifact of either to judge. It checks the developer's commits first, then runs the whole suite, then runs Behave.
`missing-text-verdict` and `missing-plan-verdict` are the gate in `DevelopmentChain._launch_step`, which runs before a step launches and so before `_bad_verdict` has an artifact to judge. On the closing marker, `_bad_verdict` checks `missing-language`. Only a marker that passes it has its commit shape read, through `_commit_shape_verdict`, which returns `unreadable-plan` or `missing-red-commit`. On a small-lane change, and on a change whose design reads `Needs a plan: no`, the commit shape is not read. On `code-integrity-report.md`, `integrity-stopped` is checked before `missing-integrity`. The security report's two reasons, `security-stopped` and `missing-security`, come after the integrity report's.
`DevelopmentChain.describe`, which `start` calls first, refuses a relaunch: it calls `_bad_verdict`
for each step before the entry it would otherwise resume at, and raises rather than passing silently
over a step that declared a bad verdict. `describe` takes the product path the start takes, so a dry
run judges the commit shape on the same repo.

Every declared line except `Publishes text:` and `Needs a plan:` is read only once a step's artifact is on disk, and those two are each read before the step it gates (above). A run that ended without its artifact has none of its declared lines read, whether or not it left a `halt_report.md`. Where the report it left is a `records-owed` report from `specs`, `design` or `plan`, the chain answers it as that halt's row in § *The halts* states. Where it is any other report, the chain names it in the halt (`DevelopmentChain._settle`; `DiskReader.halt_report`).

---

## Constraints (standing rules)

- **Message for the machine, file for the person.** `halt_report.md` is human-facing — the message
  merely points at it, content rather than a value in the message itself. The chain decides from the
  declared lines instead (§ *The chain's on-disk transport*). The one exception is a `records-owed` report, whose halt reason and `Raised item:` lines the chain reads, as that halt's row in § *The halts* states.
- **The skill stays orchestration-blind.** Returning a typed outcome is a pure function stating its
  result; it does not imply the skill knows an orchestrator called it (`system_anatomy.md`: a hand
  names no muscle).
- **No `Project:` header, on either side.** A step never reads one, and a step's artifact never
  carries one. Per-stage re-derivation of that header is what caused the diagnosed `/development`
  resolver halt. That origin sat in `.claude/skills/development-specs/SKILL.md` from this repo's
  initial commit `5e275b5a` until it moved here.

---

*Sibling to `folder_state_handoff.md` (the blackboard handoff) — that doc owns *what state
exists*; this one owns *how a step reports its result* — by declared line to the chain.*
