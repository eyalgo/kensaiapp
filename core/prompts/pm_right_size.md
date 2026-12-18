---
version: "2.4.0"
---

# PM prompt — right-size a unit of work

**This file is the sizing test, and nothing else.** It holds no read-first input list, no set of
candidate changes to weigh, and no stop that waits on an owner. A run arrives here having already
settled *what* it is sizing; the only thing it takes away is whether that thing is the right size.

**Stations and changes have different scopes.** A station describes a reached-when; a change is
one deliverable increment toward it. Use the outcome boundary below when sizing either, and the
one-flow limit when sizing a change.

**Callers read this file.** It owns the sizing test; callers point here rather than quoting or
redefining it.

## Right-size to one honest merge

Establish the unit of acceptance **before** examining how the work could be split. Read the request
and the governing product contracts it cites. Name the user operation, workflow, or system
responsibility being delivered or repaired, and the conditions under which it is accepted as complete.
Use that same boundary for the whole sizing decision; do not redefine it around each requested edit.
A shared subsystem or a broad goal such as “improve quality” does not establish a unit of acceptance.
When no prior contract exists, derive the bounded capability and its completion conditions from the
request itself; a formal product document is not required.

Classify the requested work against that boundary:

- **One capability and its acceptance obligations:** keep its implementation, error paths,
  diagnostics, constraints and verification together. A repair can close several outstanding
  obligations of an existing capability even when those obligations need different code or tests.
  Neither separate test cases nor separate possible commits turn those obligations into new
  capabilities. An earlier merge does not make an unmet obligation cease to belong to its contract.
- **Separate capabilities:** split when the request introduces or repairs different user operations
  or system responsibilities, each with its own acceptance boundary. A shared screen, release,
  station or “remaining gaps” title is not evidence that they are one capability. Identify the
  separate operations or responsibilities and their source contracts; listing implementation tasks,
  diagnostic requirements or tests is not a sufficient reason to split. The operations of one workflow
  that is accepted as a whole are one capability. A change that only moves or reworks code, and
  preserves what it does, introduces and repairs no operation, so the operations that code serves are
  not separate capabilities.

Then check delivery size. The next change must fit one development flow, from spec to sealed
implementation. If the capability is too large, identify the concrete delivery obstacle and choose a
smaller complete increment with its own acceptance boundary. Keep that increment's implementation
and required proof together. A station may take several such changes to reach its reached-when.

**Only the PM judges that fit by the delivery-size measure**, before the change request is written,
by § *The PM's size check* below. A run that reads a request already written applies neither that
section nor the measure. The size answer it finds in the request, *not shown* and *does not fit*
included, is the PM's record. It is not a delivery-size problem, and it never supports a
multiple-change finding.

**A complete increment ends green.** Never cut a change that leaves a known red: a case its request
or spec says stays red, for a later change, station or seed item to turn green. Fold the work that
turns that case green into the same change, and keep the case inside its acceptance boundary. This
governs the cut only. A task the developer defers while implementing, with its `Deferred:` line,
is not a cut.

The sizing decision names the acceptance boundary, its source, and how the requested work maps to
it. It names every case the change turns green that is red when it opens, or says there is none. A multiple-change finding must establish separate capabilities or a concrete delivery-size
problem under this test; the fact that a subset could be tested or merged alone does not establish
one. Do not split an acceptance checklist into one change per unchecked item.

## The PM's size check

**This section binds the PM alone, at two moments:** `stations-from-seed` naming the changes a station
would take, and `tobiishi-open` deriving the next change. Judge the change by
`<CORE>/doctrine/flow/delivery_size.md`, read whole, at the row of its table that names your moment.
That file owns the measure and its three answers. This section owns what the PM does with the answer:

- **Fits** — the change stays whole.
- **Does not fit** — the change is cut.
- **Not shown** — the change is compared with changes that already sealed, and the comparison says
  whether it is cut. Before a plan exists this is the usual answer.

**To compare, estimate the files the change must touch**, tests included, and how many of them it
creates. A count of files is a rough guide to size and nothing more. Then list the biggest changes the
product has sealed, from the instance root:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/sealed_sizes.py" --project <project>
```

Each line gives a sealed change's files, the new ones among them, its lines and its kind. `--limit
<n>` lists more of them. Where the product has no sealed change like this one, set it beside the changes
sealed in the instance that walks it, which `--whole-instance` lists. A product with nothing sealed is
given that list without asking.

**Compare like with like.** Creating new files is not the same work as moving or reworking files that
are there, so set the change beside sealed changes that mostly did what it mostly does. The list shows
which by the lines. A change that removed about as many lines as it added, or a large part of as many,
mostly moved or reworked code, however many of its files are new. A change that mostly added lines is
new work. A sweeping rename, the same small edit across many files, is a yardstick for neither.

- **Not clearly bigger than a like change that sealed** — the change stays whole.
- **Clearly bigger than every like change that sealed** — the change is cut. This is the concrete
  delivery-size problem the test above asks for.
- **No like change has sealed in the instance either, or the command gave no list** — the change stays
  whole. The measure's moment *Once a plan exists* is where it is judged next.

**A cut makes the fewest complete increments that are each not clearly bigger than a like change that
sealed, and stops there.** That an increment could be divided again is no reason to divide it. A
change that *does not fit* is cut and stopped the same way, with the piece that is larger than the
room divided among the increments. With nothing to compare with, its cut stops once no piece is larger
than the room. Where no complete increment can be made that small, the cut stops at the smallest that can be
made, and its answer says why its largest piece cannot land apart from the rest.

**A complete increment** has its own acceptance boundary, carries its own implementation and proof,
and ends green without the increments after it. A new module that only its own test uses is not one:
it lands with the first work that uses it. An error path, a diagnostic, a constraint or a test of
another piece stays with that piece. One capability may take several increments. A station's
reached-when, and whatever its slice says is delivered together, are met at the station's last change,
and being unmet before that is no known red.

**The answer is written where the next reader finds it, in the measure's own words**, with the
change's largest piece that must land whole. *Not shown* is never written as *fits*. It is written
with what the measure is missing, the estimate, and the sealed change the estimate was set beside, or
that there was none. Each increment of a cut has an answer of its own, which also names what it was
cut from. Each skill says where it writes the answer.

**This check stops no run.** A piece that is larger than the room and cannot be divided with each part
ending green is a change by itself, holding nothing that could stand apart from it. Write *does not
fit*, and name the piece in the run's closing message.
