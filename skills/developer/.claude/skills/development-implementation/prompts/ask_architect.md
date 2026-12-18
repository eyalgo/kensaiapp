---
version: "1.0.2"
---

# Ask — the architect, for a cycle between parts

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the ask of the architect.

#### Asking the architect, for a cycle between parts

**Ask the architect when the cycle check fails on an import cycle whose modules lie in two or more parts.** The cycle check is the unit's cycle-rule command, which runs within the product's `Test command:`. A part is a row of the product's parts table, `docs/SDD.md` § 3. Where the product has no parts table, a part is a unit the design's blast radius lists. A cycle between parts is topology, and it is not the developer's to break (`<CORE>/doctrine/engineering/languages/developer_standards.md` § *Topology and layout*). A cycle whose modules all lie inside one part is not asked about. Break it, as `prompts/review.md` Step 1b says.

**The ask is made only on a change whose lane runs a design step.** A small change, whose `change_request.md` reads `**Lane:** small`, runs none, and the chain turns its ask down. On a small change the run makes no ask. It records the cycle in `Developer Review Notes` and goes on as a run that left no ask.

**The developer asks at most once on one change, and the chain accepts one ask of the architect on a change.** After an ask of the architect has been accepted, from the developer or from code integrity, a later ask from either seat is turned down and halts the walk. Ask anyway when the cycle check still fails on a cycle between parts after the architect's pass. The halt is how that cycle reaches the owner.

**The ask says why.** Its whole text is its reason, in plain text. The reason names the parts the cycle runs through and each import that closes it: the importing file, the line and the module it imports. The chain turns down an ask with no reason. An ask whose text is only spaces and blank lines has no reason.

**Write the ask at the path this command prints, and at no other:**

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --architect-ask-place <key> \
  --instance-root "<instance-repo>" --project <project>
```

<!-- closing commit text -->
Given the change worktree, the command exits 2 and prints no path. The run composes no path for the ask of its own. Leave the ask uncommitted. The chain reads it when the run ends.

**When that command exits non-zero, the run leaves no ask.** It writes the reason at no other path. It records the command's message in `Developer Review Notes` and goes on as a run that left no ask.

**The ask is the run's last act.** Before writing it, commit what the run has, in the forms `SKILL.md` § *Commit forms*, `A task's commits`, states: a task's failing tests under `— red`, and any work after them under `— in-progress`. The commits made before the ask stand. After the ask the run makes no commit: no `implementation complete` closing commit, and no pause commit. An ask is not a halt, so the run writes no `halt_report.md` for it. Then end the run.

**The chain answers the ask when the run ends.** An accepted ask runs the design step again as an amendment, then the plan step where the amended design reads `Needs a plan: yes`. The walk then comes back to the developer in a new run of this skill, which builds the amended plan's new tasks, or the amended design where no plan ran. A turned-down ask lets the run's end count as it would with no ask left.

**An ask of QA in the same run.** Where the run also leaves an ask of QA's step, the chain answers the ask of the architect first. When the ask of the architect is accepted, the ask of QA is turned down, and the developer's ask of QA stays unspent.

## Critical Rules

- **An ask of the architect is the developer's only way to an import cycle between parts.** It is made only as § *Asking the architect, for a cycle between parts* says: on a change whose lane runs a design step, with its reason, at the path `--architect-ask-place` prints, and left uncommitted. The run ends at the ask, makes no commit after it and writes no `halt_report.md` for it.
