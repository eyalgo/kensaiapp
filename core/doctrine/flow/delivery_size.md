---
version: "1.1.0"
---

# Delivery size — whether one walk can carry a change

How to judge, before a change is built, whether it fits one walk: one development flow, from spec to
sealed merge.

> **Owns:** the delivery-size measure, what can be judged of it at each of three moments, and how to
> measure it again. **Does not own:** what one change is and how it is cut smaller
> (`<CORE>/prompts/pm_right_size.md`), the stages of a walk (`development_flow.md`), the context cap
> and when a paused walk halts (`kensaiapp_structure.md` § *Shared-tools layer*, the change
> pipeline's entry), or what a step does with the answer (that step's own skill or prompt).

## The measure

Two measured quantities are compared:

- **Room** is the context one developer run has for tasks. It is the context cap, less what the run
  spends starting up, less what it spends on its pause or close.
- **Load** is the context one task adds to a run by the time the task lands.

**1. The largest task's load against the room of one run.** This comparison decides whether a change
does not fit. After a pause the walk starts a fresh developer run, and it goes on only while each
pause comes after a later task than the last one. A task larger than the room can use up a whole run
with nothing landed, and the walk then stops.

**2. The runs the change needs against the runs measured changes took to seal.** Fill one run's room
with tasks in order, then start the next run, and count the runs. Each run pays its start-up again.
The number of runs does not stop a walk by itself, so a higher count than any measured change took
does not show that the change is too big. It shows that nothing measured says it fits.

The answer is one of three:

- **Fits:** the largest task is within the room, and the runs are no more than a measured change took
  to seal.
- **Does not fit:** a task, or a piece that must land whole, is larger than the room. Name it.
- **Not shown:** anything else. Name what is missing: the figures, the tasks, or a measured change
  that took as many runs.

**"No obstacle was found" is the answer *not shown*, never *fits*.**

No figure is the measure. Room and load both move with the model, the effort, the cap and what a run
reads, so a limit copied from one measurement goes false without anyone editing it.

## What is not the measure

- **The number of tasks, or the length of the plan.** In the measurements behind this file, a change
  of six tasks and a change of twelve, with a plan nearly three times as long, each took four runs.
- **The total size of the change's documents.** A run is given each task's slice, so a document
  counts only as far as a task cites it.
- **A run that went over the cap.** The cap asks a run to pause, and the run first finishes or saves
  its task, so a run that meets the cap ends above it. A run of ordinary tasks does this too.

**A large start-up is a different fault.** A smaller change pays the same start-up as a larger one.
When start-up alone takes most of the cap, report that, and do not cut the change for it.

## What can be judged at each moment

What is judged is always a change, never an SDD slice, a seed or a station.

**Before a plan exists there are no tasks, so judge the largest piece that must land whole.** That is
the largest piece of work that cannot be divided into complete increments, each ending green
(`<CORE>/prompts/pm_right_size.md` § *The PM's size check* says what a complete increment is). Tests
that read the text or code being moved are part of the piece. No load or count of runs can be worked
out yet. So the answer is *fits* only when the whole change is plainly no larger than one measured task
that landed within the room.

| Moment | What is known | What to judge |
|---|---|---|
| The station cut | what the station must reach, the product entries it serves, and the code as it stands | Name the changes the station would take, since a station may take several. For each, name its largest piece that must land whole. A station that is one change only because nobody named its parts is caught here. |
| Before the change request is written | the change's own boundary, and the places it will touch | Open those places. For the largest piece, count the files that must change together, tests included, and set it beside the largest tasks of measured changes whose files are recorded. |
| Once a plan exists | every task: its text, the files its heading names, and its slice | Read the three signs below for every task, then make both comparisons. |

**The three signs of a task's load** are the share of the plan's text it holds, the number of files its
heading names, and the share of the design its slice hands over. `<CORE>/tools/kensai/entrypoints/task_slice.py`
prints a task's slice.

- **A task that stands far above the rest of its plan on the three signs is judged larger than the
  room**, until it is split or a measured task like it is shown to have landed within one run.
- **The signs find the task that stands out. They do not rank ordinary tasks**, whose loads followed
  the signs only loosely. Take ordinary tasks at the loads measured for ordinary tasks, lowest to
  highest, and give the count of runs as a range too.
- **A change with no plan is built as one task**, so the whole change is its largest task.

## An example, not a limit

One sealed change of twelve tasks, measured on 2026-12-17, on one model at one effort level, under a
cap of 250,000 tokens:

| | Tokens |
|---|---|
| Room, in each of its four runs | 89,468 to 133,546 |
| Load of each of eleven tasks | 3,248 to 46,826 |
| Load of the twelfth, across the two runs that built it | 218,579 |

The twelfth task held 28% of the plan's text and named 25 files, and its slice handed over 86% of the
design. It was a move that had to land together with every test that read the moved text. On this
measure the change did not fit. It sealed because the run that began that task had first landed two
others. Had it landed none, the walk would have stopped.

## How to measure again

Measure again when the developer's model or effort changes, when the cap changes, or when what a run
reads at start-up or for each task changes. Measure too when a change judged to fit did not.

1. **Take a sealed change that was owed anyway**, never one made up or re-cut for the figures. Include
   every developer run of it, a run that landed nothing included.
2. **Read the context at each turn from the run's own log**: all the input of that one turn, cached
   input included. Note it at four points: the first turn after the run is given the slice of its
   first task still to land, the first turn after each landing commit, the first turn after a commit
   that saves part of a task, and the highest turn.
3. **Take the landings from the branch's commits**, not from the run's own account.
4. **Work out room and load.** A run's start-up is its first point. Its pause or close is the highest
   turn less the last landing or save. A task's load is its landing less the point before it. For a
   task built across two runs, add the parts. Compare a task with the smallest room measured.
5. **Put the three signs beside each task's load**, so the next reader can see whether they still find
   the largest one.
6. **Commit the figures as a report** in the `docs/` folder of the project whose change was measured,
   with the date, model, effort and cap. A later judgement uses the newest report made under the
   conditions its own walk will run in. Where there is none, the answer is *not shown*, unless a task
   stands out on the signs.

Compare only runs on the same model and effort. Two providers count tokens differently.

## What the measurements do not cover

The measurements behind this file are two sealed changes, on one model at one effort level, and only
one task in them stood out on the signs. They measure the developer's step alone. So *fits* says that
the developer runs can carry the change, and says nothing about the walk's other steps.
