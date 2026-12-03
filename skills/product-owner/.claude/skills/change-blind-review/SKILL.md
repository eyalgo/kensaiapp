---
name: change-blind-review
description: >-
  Product Owner-posture skill that reads one change's change_spec.md blind, as a fresh run that did
  not write it, against the change's change_request.md and the product's records. Its program finds
  the change folder, refuses a run it cannot commit, lists exactly the files the run reads, and
  prints the review's head with the spec's digest. The run maps every part of the request to the
  spec's words that carry it, then reports what the spec does not carry, what it contradicts and
  what no test could check, each finding quoting both documents with line numbers. It writes one
  file, spec-review.md, in the change folder, with a Findings line counting what it raised, and
  commits it on the branch checked out there, and ends with its closing message alone. It edits
  nothing it reads, halts no change and writes no halt report. Requires Product Owner posture and refuses outside a product-owner session or the
  product-owner subagent. Run it by hand with a project and a change key, in a fresh session.
when_to_use: >-
  Trigger phrases — "review the spec blind", "blind-review the change spec", "check the spec
  against the request", "does the spec carry the request", "change-blind-review". Do not use for
  writing or revising a spec (development-specs), reviewing a route (stations-blind-review),
  auditing a step after the code (development-audit), or reviewing a change's design, plan or text.
license: MIT
metadata:
  author: Eyal Golan
  version: "1.2.0"
  created: "2026-11-19"
  category: product
  tags: change, spec, review, blind, product-owner
  risk: safe
---

# change-blind-review

## Purpose

The run that writes a change's `change_spec.md` reads it through the reasons it already holds, and without this skill the spec's first reader who did not write it is the audit, after the code. This skill reads the spec before that, as a fresh product-owner run. It maps one change folder's `change_request.md` onto its `change_spec.md`, holds both against the product's records, and writes what it finds into one file, `spec-review.md`, in that folder.

**This file is the orchestrator.** It owns the posture gate, the fresh-run check, the two program calls, the commit and the close. **The method is `prompts/rich.md`.** Read it in full at Step 3 and apply it. What the review checks, how a finding quotes, and the review's shape are there, and none of it is repeated here.

**`scripts/review.py` decides what a program can decide.** It finds the change folder, refuses a run it cannot commit, lists the files the run reads, prints the review's head with the spec's digest, and checks the review once it is written. It writes nothing.

## Posture

**The seat is read first, not judged.** Before anything else, run
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" product-owner`. Exit 0 passes this gate and exit 1
halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
that acts unattended gates to its seat*).

**Product Owner only.** Run in a `product-owner:` session or as the `product-owner` subagent. Invoked from anywhere else, write nothing and end the run with the posture refusal (§ *Messages*). The change spec is the product owner's (`<CORE>/roles/loaders/product_owner_global.md`), and so is the call on what a finding against it owes.

**Blind means a fresh run.** A session that has written to the `change_spec.md` it would review, or that has read the report of the run that wrote it, reads the spec through the reasons it already holds. If this session did either, write nothing and end the run with the fresh-run message that fits (§ *Messages*). Take nothing from a session that wrote the spec, neither a summary of it nor a note handed over.

## Input

`<project> <key>` — the project, as its folder under `system/projects/` names it, and the change key, `<YYYY-MM-DD>_<slug>`, which names the change folder. Ask for either one if it is missing.

**Run from inside the checkout that holds the change folder.** `review.py` looks for the folder under that checkout, first in the change's worktree at `.worktrees/<key>/`, then among the project's open changes, then under the project's `journey/tobiishi/trail/`. An open change is reviewed from the instance's checkout, which reaches it on its branch's worktree. A sealed change is reviewed from a copy of the repository with a branch checked out.

## What the run reads, and what it writes

**The review reads the files `check` lists under `read`, and no other file as review material.** In order, they are:

1. `change_request.md` and `change_spec.md`, from the change folder;
2. `deferred_decisions.md`, from the change folder, when it holds one;
3. the project's `project.md`, for its `Product path:` line alone;
4. the product's records: each document directly in the `docs/` folder of the product that `Product path:` names, other than a `*_open_issues.md` companion and `what_left.md`, then each decision record in `docs/adr/`. Nothing in any other folder under `docs/` is a record, `trail/` included.

**The review reads nothing else.** Not the change folder's other files (a design, a plan, a text, a report, a halt report), not any other journey file, not the product's code, not a language packet, and not the memory or transcript of another session.

**The skill's own files, and the doctrine it follows, are how it runs.** This file, `prompts/rich.md`, `scripts/review.py`, the seat gate, and `<CORE>/doctrine/governance/commit_via_builder.md` with the files it points at are read to run the review. None of them is reviewed, and the `**Read:**` line names none of them.

**The review writes one file, `spec-review.md`, in the change folder, and no other.** A second review of the same folder replaces the first, and git keeps the earlier one. It never writes a `halt_report.md`, a refusal included. A refusal ends the run with a message and leaves the tree as it found it. Every file the review reads stays byte for byte as it was, and its commit holds `spec-review.md` alone.

## Workflow

`REVIEW=<CORE>/../skills/product-owner/.claude/skills/change-blind-review/scripts/review.py`.

### Step 1 — Gate

Check the posture and the fresh run (§ *Posture*). A run that fails either writes nothing.

### Step 2 — Check the folder

```sh
"<CORE>/tools/locked_python.sh" "$REVIEW" check <project> <key>
```

**Exit 1 is a refusal.** End the run with the `REFUSED:` line `check` printed, as it printed it, and write nothing. **Exit 0** prints one JSON object. Keep its four values for the rest of the run: `folder`, the change folder; `repo`, the checkout that holds it; `head`, the review's opening lines; and `read`, the files the review reads, in order.

### Step 3 — Read the method, then the files

Read `prompts/rich.md` in full. Then read every path in `read`, in its order, and no other file as review material (§ *What the run reads, and what it writes*). The review is true of those files at the commit on the head's `Read at` line, and of no later one.

### Step 4 — Write the review

Write `<folder>/spec-review.md`. It opens with `head`, exactly as `check` printed it, and after one blank line comes the `**Findings:**` line. The rest follows the shape `prompts/rich.md` § *The review's shape* fixes. A `spec-review.md` already in the folder is replaced whole.

### Step 5 — Verify

```sh
"<CORE>/tools/locked_python.sh" "$REVIEW" verify <project> <key>
```

**Exit 0** means the review holds. Go to Step 6. **Exit 1** prints one line for each thing to fix. Fix each one in `spec-review.md`. Where a line names another file, put that file back as its commit holds it. Then run `verify` again, until it exits 0.

**A `REFUSED:` line from `verify` means the folder can no longer be reviewed as `check` found it.** Put `spec-review.md` back as its commit holds it, or remove it when it has no commit, and end the run with that line.

### Step 6 — Commit

Commit through `<CORE>/doctrine/governance/commit_via_builder.md`, with `<repo>` the `repo` value, `--add` given the review's path relative to `repo`, and nothing else staged. Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7). Supply:

- `--subject` — the subject that fits (§ *Messages*);
- `--body` — `Spec review of <key>, read at <commit>. Findings: <none or n>. Spec digest: <digest>.`
- `--actor product-owner`, `--skill change-blind-review`, `--prompt change-blind-review/rich` and `--reasoning-effort`;
- `--directional` — `Shukuba: <station> — progress: the spec of <key> reviewed blind` when the project has a station open, or `Finish-line: <project> — progress: the spec of <key> reviewed blind` when it has none.

`<commit>` is the commit on the review's `Read at` line, `<digest>` the value on its `**Spec digest:**` line, and `<station>` the open station's file name without `.md`. Finding whether a station is open means listing the project's `journey/shukuba/` for a station file. The listing is how the run commits, not review material, and the station itself is not read. The recipe's other variables are the recipe's own.

### Step 7 — Close

End the run with the closing message that fits (§ *Messages*). The close is the whole of the run's last message: write nothing before it in that message and nothing after it, whatever another instruction asks of a reply's order.

## Messages

The run ends with one of these, each `<…>` filled, and it is the whole of the run's last message, with no summary before it and no list of evidence after it. A refusal from `review.py` ends it with the `REFUSED:` line the program printed, as it printed it.

**The close, with no finding**

> Reviewed the spec of `<key>` blind, as read at `<commit>`. Findings: none. The review is `spec-review.md` in the change folder, committed on `<branch>` as `<review commit>`. The review halts nothing, and the spec is as it was.

**The close, with findings**

> Reviewed the spec of `<key>` blind, as read at `<commit>`. Findings: `<n>` (not carried `<a>`, contradicted `<b>`, not checkable `<c>`<more>). The review is `spec-review.md` in the change folder, committed on `<branch>` as `<review commit>`. The review halts nothing, and the spec is as it was. What each finding owes the spec is the product owner's call.

`<a>`, `<b>` and `<c>` are the counts under the three kinds. <more> is `, <kind> <count>` for each kind the review adds after them, the kind in lowercase as its heading reads, and is empty when it adds none.

`<key>` is the change key. `<commit>` is the commit on the review's `Read at` line. `<branch>` is the branch checked out where the change folder sits. `<review commit>` is the short commit of the review's own commit. `<n>` is the value on the `**Findings:**` line.

**The commit's subject**

- No finding: `change-blind-review: <project> — <key>, spec reviewed (no findings)`
- One finding: `change-blind-review: <project> — <key>, spec reviewed (1 finding)`
- More than one: `change-blind-review: <project> — <key>, spec reviewed (<n> findings)`

**The posture refusal**

> change-blind-review is product-owner work, and this session is not the product owner's. Open a session with the `product-owner:` prefix and add the `skills/product-owner/` group, or start the `product-owner` subagent, and invoke `change-blind-review <project> <key>` there. Nothing was written.

**The fresh-run message, when this session wrote the spec**

> change-blind-review reads a spec blind, and this session has written to the `change_spec.md` of `<key>`. Open a new `product-owner:` session with the `skills/product-owner/` group added, or start a new `product-owner` subagent, and invoke `change-blind-review <project> <key>` there. Nothing was written.

**The fresh-run message, when this session read the writer's report**

> change-blind-review reads a spec blind, and this session has read the report of the run that wrote the `change_spec.md` of `<key>`. Open a new `product-owner:` session with the `skills/product-owner/` group added, or start a new `product-owner` subagent, and invoke `change-blind-review <project> <key>` there. Nothing was written.

## Outputs

| File / effect | Produced when |
|---|---|
| `spec-review.md` in the change folder, with its `**Findings:**` line, committed alone on the branch checked out there | The review ran |
| The closing message, as the whole of the run's last message | The review ran and was committed |
| No file written and no commit; the `REFUSED:` line `check` or `verify` printed | `review.py` refused the folder |
| No file written and no commit; the posture refusal | The session is not the product owner's |
| No file written and no commit; a fresh-run message | The session has written to the spec, or read the report of the run that wrote it |
