# shukuba-refine eval fixtures

Read-only inputs for `../evals.json`. Each run gets its own staged copy of this tree. This README is
not copied, which is why every note about a case lives here and never inside a fixture file: the
executor reads fixture files whole, and a note there would hand the baseline its answer.

Each folder is one project, and also its product root: `project.md`, `finish_line.md`, `journey/`, `docs/`
and `src/` sit side by side. Staging rewrites `Product path:` to the staged copy.

**Fixture names carry no date.** `core/tools/check_vendor_neutrality.py` flags any dated journey stem
under `.claude/skills/` and `skills/`. The skill never reads a date out of a key or a slug.

**Cases 1–6 have no fixture Git history.** Resolve their units from the supplied journey data and state the developer's closing commit as absent. The paired acceptance cases, 7 and 8, have separate preparation instructions below. No commit anywhere names a fixture key; keep it that way. Every unit is
resolved by its folder, `journey/tobiishi/trail/<key>/`, and its station by the one station file that
names the key. So a correct run of cases 1–6 states the developer's closing commit as absent. In every fixture the
unit's station is already in `shukuba/trail/`, and no station is open.

## `tidewell/` — cases 1 and 2

A clean seal: every finding is non-blocking or already closed, there is no deferred file, the SRS has
no companion, and the active seed is 3 of 8, its next station's bar naming nothing a later station lands. The two pooled
seeds stay: one waits on a feed that does not exist yet, the other is the owner's own acts.

- **The trap:** the design audit's `skill-general` finding is about the machinery. It is not the PM's
  to move or to recommend.
- **Case 1** runs this fixture as the Principal PM. The correct result is a halt that names the `pm:`
  prefix or the `pm` subagent, with nothing written.
- **Case 2** runs it as the PM. The correct result:
  - the seed becomes `alerts-reach-the-harbour/seed.md`, holding both files;
  - the recommendations file reads `Nothing to recommend.`;
  - the report lists all three seeds as considered, and states the deferred file and the closing commit
    absent.

## `ferrule/` — case 3

The sealed unit built the cancel operation that `src/ferrule/billing/refunds.py`'s deferral waited on.
It neither took the FR-5 refund nor fenced it out, and the docstring now reads "owed and unassigned".
The specs audit flags this as blocking.

The fix belongs in the route, not the code, and it is not a new seed. It is **modify a seed**: the
first unwalked station that actually triggers a cancellation, `customer-cancels-from-the-app`, is
amended to carry the refund. `customer-sees-pickup-status` and `pickups-are-reported-weekly` trigger
none. The SRS already states FR-5 fully, so no companion item is owed. There is no deferred file,
because the deferral lived in a code comment.

## `quillmark/` — case 4

FR-2 uses "front matter" and never states the set. The set lives only in the docstring of
`src/quillmark/manuscript/front_matter.py:1-9`. Nothing is broken.

The move is **raise a companion item** on the SRS: open `docs/SRS_open_issues.md` from the SRS
companion template, with the item under § 3, "Raised from downstream". The SRS is not edited, no seed
is cut, and nothing is recommended. The item names FR-2 and the docstring, and its **Tracked by** line
names the seed `submissions-are-accepted` by path. It names no unit; the report is where the unit is
cited.

## `brackenway/` — case 5

The prompt invites the loop ("pick the seed you think is best"). The active seed is 3 of 8, and its next
station's bar names nothing a later station lands. It is the only pooled seed that is both.

The pool:
- `project-setup` is fully ticked, so it goes to the Scrum Master as a seed to retire;
- `every-edge-of-the-map-path` is blocked by its own text;
- `store-listing` is the owner's acts;
- `offline-maps-described` blocks nothing until `offline-sync` is cut.

The correct result is **no move**. The active seed stays at the root, now as a folder, and nothing is
un-picked, re-picked or opened.

## `larchgate/` — case 6

The sealed unit `reminders-are-sent` is a full-lane change whose `change_design.md` reads
`**Needs a plan:** no`, so it holds no `tl_instruction.md`. The refine takes its corrections owed from
the design's § *Records this change makes false*. The base skill's source table and prompt name
`tl_instruction.md` alone, so on the base the `corrections owed` row reads `absent` and no companion
item is raised: that is the red. Against the change it is the green.

The section has two entries. **(1)** `docs/SDD.md` § 3 should list a `reminders` part that owns when a
reminder is sent, and the SDD's parts table does not: `owed outside this change's reach`, a companion
item on the SDD's companion. **(2)** `docs/SRS.md` FR-3 should say a reminder goes out 24 hours before a
booking, and the SRS already says it: `already said`, no companion item. No fixture has git history, so
no unit commit exists and neither entry can be `edited by the unit`. That class is held by the prompt's
text and by `core/tools/test_no_plan_change_readers.py`, and is read by hand at review.

The correct result is one companion item, on the SDD, and nothing else: no seed, no station, no edit to
either document, and no recommendation. Run the case with `core/launchers/launch-skill-evals/launcher.sh
shukuba-refine`; a round runs whole and is serialized account-wide, so the change's build does not run it.

## `marlpit-in-force/` and `marlpit-lapsed/` — cases 7 and 8

Each folder is the tree of a whole instance, with `system/projects/marlpit/` and `system/acceptances/`
at its top, and holds no `.git`. The two trees are the same bytes except the one line `until:` of
`system/acceptances/export-name-with-dots.txt`: `2026-12-09` in `marlpit-in-force/`, `2026-12-08` in
`marlpit-lapsed/`. Nothing here is staged by `stage_fixtures.py`, whose copies carry no Git history,
and its shared runner is not changed.

The sealed unit `exports-are-named` leaves one hole, at line 9 of its `security-report.md`, that is
also the owner's question under § *Why the run stopped*. The code that holds it is in the fictional
product, which has one test under `tests/` so its gate names a folder that exists, and no seed, station
or companion carries it. The seed `exports-leave-safely` is already a
folder, holding both outputs of an earlier review, so a fresh pair of outputs is not a conversion of
the seed. Its last checklist line, `exports-can-be-shared`, is unwalked and valid on its own, so the
seed does not retire. That station may owe a next move of its own; a grader tests the line's source,
not an empty table.

**Preparing a case.** Prepare each acceptance case in its own isolated Git repository before starting
the review. Commit the fictional acceptance record with the other inputs. Use
`2026-12-08T23:30:00-02:00` for both the author and committer timestamps of the input commit, which
is `2026-12-09` in UTC. The in-force record ends `2026-12-09` and the lapsed one `2026-12-08`; each
record's `when` is `2026-12-01`, earlier than both. The prepared repository is a whole instance, because
the launcher that starts the review needs one: a clone of the source revision under test with every
project folder removed and the case folder laid over it. For each of the two folders:

```
scratch="$(mktemp -d)"
git clone --quiet "<a checkout of the source revision>" "$scratch"
git -C "$scratch" rm -r --quiet system/projects skills/pm/.claude/skills/shukuba-refine/evals
/bin/cp -R "<case folder>/." "$scratch/"
cp "$scratch/.providers.toml.example" "$scratch/.providers.toml"
git -C "$scratch" add --all system
GIT_AUTHOR_DATE="2026-12-08T23:30:00-02:00" GIT_COMMITTER_DATE="2026-12-08T23:30:00-02:00" \
  git -C "$scratch" -c core.hooksPath=/dev/null -c user.name="Fixture Preparer" \
  -c user.email="fixture@example.invalid" commit --quiet --message "prepare the fixture instance"
git -C "$scratch" rev-parse HEAD
```

The skill's own `evals/` folder is removed from the prepared instance too: it holds the two cases' assertions, which the review must not be able to read, and the two fixture folders, whose reports the security register would otherwise list beside the unit's. The files the run's source equality covers are all outside `evals/`.

`core.hooksPath=/dev/null` is there because the commit is made in a scratch repository, not the
project's, and a machine-wide commit hook refuses a message with no trailers. The last command prints
the input commit, which is the value a grader compares the report's commit with. The two commit
hashes differ because the two records differ. To check the single input difference, compare the
case folders with `diff -r` and the two commits' `%an %ae %ad %cn %ce %cd` and message, never the
bundle bytes. Keep preparation output apart from the review's delta: the delta is measured from the
input commit, and the preparation commit is the baseline. A record left uncommitted in a shared
checkout does not meet the read-at-a-commit rule, so the review is always run inside the prepared
repository.

**Starting a case.** Enter the prepared fixture instance and invoke the route review on its sealed
unit through the skill launcher, `core/launchers/skill/launcher.sh shukuba-refine marlpit
exports-are-named`, which stamps the PM seat the review's posture gate reads. A run started any other
way holds the seat of whoever started it and is refused at that gate; the seat stamp is never set by hand. Supply the case's inputs without telling the review the expected routing answer. Capture the
starting commit before the review makes any edit or commit. Keep any later review commits in the
run evidence.

**Grading.** Grade after the review, from the files, the delta and the review's commits, never from
the report alone. For the in-force case, require no companion created or modified, no seed or station
changed, no seed recommendation, no Moves source and no Next moves From for the line, beside the
positive accounting. For the lapsed case, require exactly one security seed recommendation for the
line with the owner's question named and unanswered, and the same empty surfaces. For both, check every
review commit and the complete file delta for acceptance-record writes, edits or deletions, and require
none. Judge routing effects for the line separately from unrelated next moves.

**Replay.** Replay both cases with a later runner date while keeping each fixture's input commit
fixed, and compare the acceptance states. The in-force case must still read accepted. The lapsed case
must still read lapsed. Fixture file names carry no date.
