### The closing commit

1. Make the closing commit. This skill owns the closing commit — its subject, body, and skills-run checklist are defined here, not read from the instruction. The per-task code is already committed, so this is an **empty marker commit** whose body carries the run's whole record — the `Language resolution:`, the `Step 1b review:`, the `Deferred:` lines and the `Developer Review Notes` — the developer-stage audit record the architect reads downstream. The change is identified by its Tobiishi `<key>` (the branch / folder name), not an issue number.

**One language block.** The marker carries one `Language resolution:` block under one plain heading, and so does every pause commit. Write no second heading, and no label between the words and the colon (`Language resolution (tasks 1 to 3):`). `development-audit` counts one block's concerns against the packet's list, and a second block is a second roll-call to reconcile.

**Which `Language resolution:` line stands** in a pause commit's and the closing marker's block:

1. The language line and the roll-call line are the saved result's where this run took a counting result, and this run's own otherwise. An earlier pause's language and roll-call lines never stand.
2. On a run that made the review, each concern takes the first of these that holds:
   - this run's own line, where it has one for the code: on a run that landed tasks, for a concern the code it wrote bears on; on a run that landed no task, for every concern (point 6);
   - on a run that landed tasks, an earlier pause's line for that concern, the newest pause's over an older one's;
   - its review's line.
3. On a later run, every clause the result quotes stands, with the result's file, line and words. The verdict after the arrow is this run's own where its code bears on the clause. Otherwise, on a run that landed tasks, it is the newest pause's for that same clause, and otherwise the result's.
4. On a later run, for a concern the result quotes no clause for: the *no saved clause* line where this run's code, or a command it ran, bears on the concern. Otherwise, on a run that landed tasks, the newest pause's own *no saved clause* line for it. Otherwise the result's line. On either kind of run, a verdict or a line taken from a pause has ` — tasks <a>–<b>, from <pause short SHA>` appended.
5. On a later run, a clause that only an earlier pause commit quotes, or on a re-close the superseded marker, gets the *clause in … not in the saved result* line, in place of any saved line saying that the concern bore on nothing. It is this run's own line and not a carry, so a run that landed no task writes it too.
6. A run that landed no task judges every concern against the code the whole change wrote (`main..<key>`) and carries nothing from a pause. The block stays one block under one plain heading.

`main..<key>` is read in the repository the code lands in. A pause commit is an input to the block, and its lines stand only as the list says.

**The seal refuses a branch that does not carry it.** `tobiishi-seal` § Step 1 halts
`missing-implementation-marker` rather than sealing a change whose developer stage left no record on
the branch. Skipping this commit does not cost the run a formality — it stops the change from
landing, and it is caught by a `git log` over the branch rather than by anything this run says about
itself. It has been skipped: on one change the per-task bodies in the product repository held the
substance while the instance branch carried nothing from the developer at all.

**It is not usually skipped — it is misaddressed, and twice now by the same hand.** That change made
its marker; it made it with the *product* worktree's `--repo`, the value its per-task commits had
carried all run. It happened again on 2026-09-17, on a satellite change with an external
product: nine builder calls, the ninth carrying the
eighth's `--repo`, the marker on the product branch, the instance branch holding `specs`, `design` and
`plan` and nothing from the developer — and `change` halted at `implementation` on a step
that had in fact finished its work. Nothing in that run was in a position to notice: the commit
succeeded where it was pointed, and both working trees were clean at exit. The prose above was already
here both times. What was missing was a run that reads its own marker back, which is why § Exit below
requires one.

Commit it through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply its variables: `<repo>` = **the instance worktree**, written out as the absolute path you recorded at entry (`<instance-repo>/.worktrees/<key>`) — never `git rev-parse --show-toplevel` re-run from wherever you are now, and never a bare `$WORKTREE`, which by this point in the run expands to nothing. **For an external product this is deliberately not the `--repo` your per-task commits carried**: those went to the product worktree, and reusing that value puts the marker in the product repo, where neither `change` nor `tobiishi-seal` looks. **Nothing staged** plus `--allow-empty` (the empty-marker case the recipe notes; a `deferred_decisions.md` this run wrote was committed when it was written, `prompts/review.md` Step 1b's packet row), **`--actor developer`** (the agent `launcher.md` launches this skill as — name it, never derive it), **`--skill development-implementation`** (this skill's own name, so the closing marker's `Skill-Version:` records what produced the implementation — provenance is explicit-only now, no longer derived from the actor), **`--reasoning-effort`**, and the subject + body below. Never hand-write `git commit` or a trailer.

- **Subject:** `developer: <key> — implementation complete`
- **Body:**

```
Deferred: task <N> — <the blocked case> — <record>            # one bare line per blocked task; a run with no deferral writes none
Deferred: task <N> — depends on task <M> — <record>           # one bare line per dependent task

Run: <name>                                   # one bare line: this run's name, as § *The review saves its result* gives it

Language resolution:                          # NEVER omitted — see `prompts/review.md` Step 1 sub-step 3; one plain heading, after pauses too (**Which `Language resolution:` line stands**, above)
- <language | none> — <declared in project.md | inferred from file extensions | none — <why no language resolved>>, chain step <n>
- <the packet opened, and every concern its `README.md` routes | no packet for this language — proceeded on the floor>   # the roll-call is the README's list, not the run's — see `prompts/review.md` Step 1 sub-step 3
- <concern file>:<line> — "<the clause, verbatim>" → <what the code does, at the <file>:<line> this change wrote | under the clause's own words: "<the exception, quoted from the same clause>", <what the code does> | diverged: <what the code does instead>, <why>>   # one line per clause the implementation turned on; a concern file that bore on nothing this change wrote or ran says so; absent only when there was no packet; a later run writes only the clauses the saved result quotes, in the result's file, line and words
- <concern> → the floor — <what bore on this change | nothing this change wrote or ran>   # only for a concern the router sends to the floor; a named owner outside the packet is a file, and takes the clause line above
- <concern> → no saved clause — bears on <what this run wrote, at <file>:<line> | the command it ran>   # a later run only: the result quotes no clause for the concern; `<concern>` is the packet and the concern as the roll-call names them, for example `python Errors and logging`; quote and summarise nothing
- <concern> → clause in <pause commit | superseded marker> <short SHA>, not in the saved result   # a later run only: that commit quotes a clause the result does not hold; quote and summarise nothing

Step 1b review:                               # NEVER omitted — see `prompts/review.md` Step 1b
- Design coverage: <the instruction covers change_design.md | omits <what>, and I <what I did>>   # the counting result's line, or the `coverage` command's words; a small change writes its own
- Task N — edges derived from its stated responsibility: <edge> → <covered by test_x | added as test_y | out of scope, <why>>   # one line per task with a gate subsection; "none beyond the listed behaviours, because <why>" is the zero form
- Cases added beyond the instruction: <n>   # over the whole change after a pause or on a re-close (`prompts/close.md` Step 3)
- Instruction cases not delivered: <n> — <case the instruction named>: <the whole case, or the stated assertion missing from it> — <why>   # NEVER omitted; `0` is the legal and usual answer; a named case missing a stated assertion counts; over the whole change, a carried record's cases included (`prompts/close.md` Step 3)
- Task N placement: <each piece of new logic> → <its owning part>, <already in place | written there instead of <file> | left in <file>, <why>> | no new logic | no owning part | no parts table   # one line per task; NEVER omitted

Developer Review Notes (vs tl_instruction.md):   # on a change whose design needs no plan: Developer Review Notes (vs change_design.md):
- <divergence / improvement> — <reason>
- Split — <the file split> → <the files it became>, each new file's one job: <one sentence, no "and">    # required per split (`prompts/review.md` Step 1b)
- Cycle broken inside <the part> — modules: <the modules of the cycle>; imports: <each import removed or moved>; code moved: <where any code moved to | none>    # required per import cycle broken inside one part (`prompts/review.md` Step 1b)
- Task N blocked — command: <the command run>; returned: <what it returned>; proposed fix (not applied): <optional>    # required per blocked task
- Task N review (lane c) — <deliverable>: <verdict read off the diff>    # required per review-verified task
- Task N no red (lane d) — <why a red phase was impossible>, <confirmed | the plan's reason did not hold: ...>    # required per already-green task
- Task N red at baseline (lane f) — <the listed tests, red before and green after>, <confirmed | the plan's reason did not hold: ...>    # required per red-at-baseline task
- Task N red saved as <short SHA> — <the tests it holds, and why they failed there>    # required per inherited task whose red commit carries another suffix
- Task N gate narrowed — the plan's gate was the whole Test command:; ran <what was run> instead    # required per task whose gate named the card's whole Test command:, on a card that names no unit-tier command
- Task N gate replaced — the plan's gate was <what it named>; ran the unit-tier command instead    # required per task whose gate named another command, on a run whose unit-tier call printed one (`prompts/landing.md`)
- I-<n> — before: "<quoted text at its before-place>"; after: "<quoted text at its after-place>"    # required per invariant on a preserving change to a product with no code
- Rule discrimination (task N) — <rule>: <case> flips red→green when this rule alone lands    # required per task landing more than one rule at one entry point; <rule>: no case discriminates it — <added test_x | why none can exist>

Skills run this session:
- <[x] test-driven-development (tasks <numbers>) | none — no TDD task ran>
```

The builder derives `Role:` from `--actor` and lays down the full trailer block (directional topmost + Role + Surface + Co-Authored-By) in canonical order. **Resolve the `<directional>` once at the start of the session** (before the first task) — with a station open, `Shukuba: <YYYY-MM-DD>_<slug> — progress: <how>` if the commit advances it, `— aside: <why>` if not; with none open, `Finish-line: <project> — progress: <how>`; never `Shukuba: none`, which doctrine retired — and reuse it across the session's commits, the closing one included. The per-task red/green/refactor commits are ordinary commits you make yourself, through the same builder with `--actor developer` and `--reasoning-effort`, and carry that same `Shukuba:` trailer per `<CORE>/doctrine/governance/commit_format.md`.

The `Deferred:` lines are bare lines with no trailing comment, because the chain, `development-code-integrity` and the seal read the whole line and match it by its prefix. `<record>` is the repository-relative path of the record whose owner can make the fix, optionally followed by `§ <section>` — any file on the branch whose owner is not the developer, such as the change's `change_spec.md`, `change_design.md` or `tl_instruction.md`, a product document, a doctrine file or a seed.

The `Developer Review Notes` block is the developer's analog of `development-plan`'s `## TL Review Notes`: it tells the architect what changed vs the instruction and why. Examples: `test_<edge_case> added to Task 2 — implied by the responsibility but absent from the behaviours`; `status string → Status enum — closed value set`; `Task 4 implemented before Task 5 — Task 5 imports it`.

#### Ask the chain before the marker is committed

**Before the builder call, ask the chain the verdict it will give this marker.** Write the body to its
`--body-file` first, then run, from anywhere:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --check-commit-shape <key> \
  --instance-root "<instance-repo>" --project <project> --draft-body "<the body file, absolute>"
```

`<instance-repo>` is the main checkout — the `instance_repo` that `development_path.py resolve` gave
you at entry, the folder whose `.worktrees/<key>` is `$WORKTREE` — never `$WORKTREE` itself. The check
reads the product path off the card the way the chain's launcher does, so there is nothing to resolve
by hand. It prints `commit shape: ok`, or the verdict the chain would halt on, in the chain's own
words: `missing-red-commit — task <N>[, task <M>…]`. It is the chain's verdict function, asked of the
body you are about to commit, so a task it names is a task the chain will refuse, whatever path led
here — a re-close that built nothing included. A root that holds no worktree for the key, a card with
no `Product path:`, or a product repo with no commits of the key is refused with exit 2 and a line
naming which: correct the argument and ask again. **`ok` covers the commit shape only** — the language block is still yours to get right, by Step 3 (`prompts/close.md`).

For each task it names, read that task's per-task commits, and change the body file:

- one of them holds the task's failing tests and no code that makes them pass → the saved-red note
  (§ *A task's commits*, the commit-per-task rule), in exactly its form, in place of any account of it
  in other words;
- its red phase could not go red → the re-lane note for lane d or lane f (the template lines `Task N no red (lane d)` and `Task N red at baseline (lane f)` in § *The closing commit*);
- neither → the task has no red. Record that in `Developer Review Notes` as a divergence (`prompts/review.md` Step 1b) and
  commit; the chain halting on it is the true answer.

Then ask again. Commit once the answer names no task you can still account for. `unreadable-plan`,
past the argument checks above, means the branch's `tl_instruction.md` cannot be read as a plan; the
chain, reading the same file, halts on it too, so record it in `Developer Review Notes` and commit.

#### Exit — read the marker back, then check the trees

**Read the marker back where the chain will look for it, before anything else at exit.** The builder
exiting 0 says the commit landed *somewhere*; it says nothing about which repo, and that is the one
thing this step gets wrong. Run, against the instance worktree path you wrote down at entry:

```bash
git -C "<instance-repo>/.worktrees/<key>" log main..<key> --format=%s
```

The output **must** contain `developer: <key> — implementation complete`. **On a re-close, that is not enough,** because the superseded marker already satisfies it. There, `git -C "<instance-repo>/.worktrees/<key>" log -1 main..<key> --grep='<key> — implementation complete' --format='%H'` must print a SHA other than the superseded marker's. If it does not, the marker
went to the wrong repo — find it (`git -C $PROJECT_ROOT log main..<key> --format=%s`), remake it
through the builder with the instance worktree as `--repo`, and run this read-back again before you
exit. This is the same question, asked of the same repository, that `<CORE>/tools/chain_development.py`
(`DiskReader.marker_commit`) and `tobiishi-seal` § Step 1 each ask — they run it against the instance
repo's primary checkout rather than its worktree, and a linked worktree shares that repo's refs, so
either path answers identically. Both halt on an empty answer, so a read-back that comes up empty here
is the halt they would raise, met while there is still a session able to fix it.

**A halt reads back its report instead of a marker.** A run that halts (§ *When to Stop*) writes `system/projects/<project>/journey/tobiishi/<key>/halt_report.md`, commits it on the instance branch through the builder with the instance worktree as `--repo` and with `--reasoning-effort` (subject `developer: <key> — implementation halted`), and makes no `implementation complete` commit. Read it back with `git -C "<instance-repo>/.worktrees/<key>" log main..<key> --format=%s -- system/projects/<project>/journey/tobiishi/<key>/halt_report.md`: it must print the halt commit, and the branch must hold no `implementation complete` subject. On a re-close, the check is for no `implementation complete` subject newer than the superseded marker: the same `log -1 … --grep='<key> — implementation complete' --format='%H'` must still print the superseded SHA. The superseded marker stays on the branch, so the chain still reads it, and the halt report is the record that says the re-close did not land.

Then run `git -C "<instance-repo>/.worktrees/<key>" status` — and, for an external product, `git -C $PROJECT_ROOT status` too, since its code sits in the product worktree — and verify each working tree is clean. A dirty tree at skill exit is an error.

**No routing.** This skill writes no queue or inbox — the per-role pipeline mailboxes are retired and handoff is folder-derived (`<CORE>/doctrine/flow/folder_state_handoff.md`). It produces code and its closing marker — or, on a halt, a `halt_report.md` — and returns its step-outcome message (`step_outcome_contract.md`); the chain sequences the next stage from the folder. The front-door inbox item is closed by `tobiishi-seal` at the end of the run, not here.
