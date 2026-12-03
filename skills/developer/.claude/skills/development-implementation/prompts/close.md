---
version: "1.1.0"
---

# Close — the marker's record

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the close.

### Step 3 — Close

After every task has passed **A landing commit**'s completion check (`prompts/landing.md`) or been deferred. If preparing the closing record reveals missing work, return to that task; a green suite and an earlier landing subject do not discharge it. An explicit batch limit leaving later tasks untouched is not completion of the change.

**After a pause, the marker's record covers the whole change, not only this run.** Read the body of every pause commit on the branch (`git -C "<instance-repo>/.worktrees/<key>" log main..<key> --grep='<key> — implementation paused after task' --format=%B`). The grep carries `<key>` for the reason the marker's grep below does: another change's pause carried onto the branch by a merge is not this change's. On a re-close, read only the pause commits made after the superseded marker (**A re-close makes a new marker**, below): replace `main..<key>` with `<superseded marker>..<key>`, because the superseded marker already carries every pause made before it. A re-close with no pause after its superseded marker skips this paragraph. Carry their `Step 1b review:` task lines, `Deferred:` lines and `Developer Review Notes` entries into the marker's blocks, so a reader holding only the marker sees every task. Where this run re-derived a task's `Step 1b review:` line, only this run's line stays; a newer pause's line wins over an older pause's.

**The marker's counts cover the whole change, not only this run.** `Cases added beyond the instruction:` and `Instruction cases not delivered:` (`SKILL.md` § *The closing commit*) are counted over every task line the marker's `Step 1b review:` block holds, the carried ones and this run's together. Every case a carried record names as not delivered stays named on the marker's line, with its reason, unless this run delivered it since; then say so in `Developer Review Notes` with the test that now asserts it. A case a paused run dropped is the case these lines exist to show (`prompts/review.md` § *The pass leaves a record*), so a count of this run's tasks alone is a wrong count, not a partial one.

The language block is the next paragraph's.

**One language block** (`SKILL.md` § *Commit forms*, *The closing commit*). This replaces the earlier rule to carry pause clause lines into the block, which said neither where they go nor whether this run re-derives them. What fills the block depends on what this run built:

- **A run that landed no task**, because earlier runs committed every task, re-derives every line against the code the whole change wrote (`main..<key>` in the repo the code lands in). It carries nothing from the pause commits. They are its inputs, not its record.
- **A run that landed tasks** writes its own roll-call and its per-concern lines for the code it wrote. For a concern its code did not bear on, it adds the pause's line under the same heading with ` — tasks <a>–<b>, from <pause short SHA>` appended. A pause's roll-call lines are dropped, because this run's roll-call is the block's only one. Where this run and a pause both cover a concern, only this run's line stays.

**A re-close makes a new marker.** A run can reach Step 3 on a branch that already carries a `developer: <key> — implementation complete` commit. That happens when the owner starts implementation again, including a chain restart after integrity rejects a declared deferral. After the current completion checks, look for an earlier marker:

```bash
git -C "<instance-repo>/.worktrees/<key>" log -1 main..<key> --grep='<key> — implementation complete' --format='%H'
```

The grep carries `<key>` because the chain only counts commits whose subject names the key (`_own_commits`), and another change's marker carried onto the branch by a merge is not this change's. If it prints a SHA, record it as the **superseded marker** and make a new closing commit anyway. Never stop at the old marker, and never amend or rewrite it. The chain reads the newest marker (`<CORE>/tools/chain_development.py` `Git.commits_ahead` lists `main..<key>` newest first, and `DiskReader.marker_commit` takes the first match), and so do `tobiishi-seal` and `development-code-integrity`. The old marker stays in history, and the new one is the whole record:

- `Language resolution:` and `Step 1b review:` are this run's own. Step 1 and Step 1b ran on this launch (`SKILL.md` § *Which prompt a run reads, and when*, the every-run row), so their blocks replace the superseded marker's. Where the superseded `Step 1b review:` has a task line this run did not re-derive, carry that line over unchanged. The counts then cover the whole change, the superseded marker's named not-delivered cases included (**The marker's counts cover the whole change**, above).
- Carry the superseded marker's `Developer Review Notes` forward, then the notes of any pause made after it (**After a pause**, above), then this run's own. That marker already holds the records of every pause made before it. Leave out a `Task N blocked` note for a task that has landed since.
- Write `Deferred:` lines fresh from each task's current completion check and blocker, by `prompts/deferral.md` § *Deferring a task*. Include a reopened task that remains blocked despite an earlier landing subject. Drop an earlier deferral only when the task now passes the completion check, and name it on the re-close line below.
- Add one `Developer Review Notes` line: `Re-close — supersedes <superseded marker's short SHA>; <what changed since, or "no commits since">; <deferrals dropped as landed, or "no deferral dropped">`.

**A card whose command cannot pass is noted, not changed.** Where the card names a command that cannot pass on this product, for example `pytest tests/` over a product with no `tests/`, changing the card is not this run's to do. Say so in `Developer Review Notes`, so the card can be settled on `main`. The close runs that command and stops the walk on it.

**On a change with no plan, record the gate environment inputs.** A change with no plan written — a small change, or one whose design reads `Needs a plan: no` — has no `tl_instruction.md` to carry the evidence the close's whole-suite run is placed by. On such a change, when the card's `Test command:` names a command, write `system/projects/<project>/journey/tobiishi/<key>/gate_inputs.md` with one `## Gate environment inputs` section holding one JSON block. The block is the product's sourced evidence, read from the change's product worktree by `<CORE>/prompts/gate_suite.md` Steps 1, 3 and 4, with no owner's ask and with `"guest": null`. Where the product's CI gives a language several versions, the block carries one candidate per version, as that file's Step 3 says. A CI configuration you cannot read is recorded as unreadable, never as no CI. Write no `Environment:` line in it. Commit it on the instance branch through the builder, before the closing marker, with the subject `developer: <key> — gate inputs`. On a card reading `Test command: none` write none. A change with a plan written writes none either: the close reads the plan's section. You decide nothing from the evidence. The close stops the walk `suite-unavailable`, naming the file, when the file is missing or its block is malformed.

**This run makes no whole-suite run.** It never runs the card's whole `Test command:`, at a task, at the close or on a re-close. The chain's close runs it once, after the security step, and a red there stops the walk.

## Critical Rules

- **A run sent to Step 3 always makes a closing commit, even over an existing one.** A branch that already carries `implementation complete` is closed again. The run makes a new marker, and the old marker is never amended (Step 3 § *A re-close makes a new marker*). The chain, the seal and code-integrity all read the newest marker. A run that stops at the old one leaves the walk halted on a verdict that no longer holds.
- **No whole-suite run, and no suite verdict.** This skill never runs the card's whole `Test command:` and writes no `Suite:`, `Environment:`, `Failing:` or `Whole-suite run:` line on its marker. The close runs the whole suite once, after the security step, and the chain reads none of those lines.

## Error Handling

| Error | Likely Cause | Action |
|-------|-------------|--------|
| Step 3's earlier-marker read prints a SHA, meaning an `implementation complete` commit is already on the branch | Implementation was entered again with an inherited marker | **Not a reason to stop.** Make a new marker that carries the superseded record forward. Read it back against the superseded SHA (Step 3 § *A re-close makes a new marker*, `SKILL.md` § *Exit*) |
