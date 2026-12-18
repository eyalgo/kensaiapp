---
version: "2.1.0"
---

# senior_engineer_repair_dependencies — answering a product's dependency advisories

The Senior Engineer's rules for repairing a product's dependencies: which audit runs, the rules a repair
is held to, the one answer each advisory takes, the exception record and its upkeep row, and how a
forbidden move waits for the end of the run. Two skills read it, on different branches:

- `development-security`, on a change's branch, as the first half of its review, so the repair reaches
  `main` at the seal;
- `dependency-repair`, on a branch off a `main` gone red by itself, which it merges — the case the rules
  below were written for.

Each skill says which branch it works on, where its report goes and how it commits; none of that is
here. **Single source — edit here, not in the carriers.**

## The bookkeeping goes through one tool

The bookkeeping of a repair is done by one tool, `security_bookkeeping`, and never by hand. It has one
subcommand for each job:

| Job | Subcommand |
|---|---|
| Turn the audit's output into one list of advisories | `normalise` |
| Read the exception record | `read-record` |
| Sort the record's entries into lapsed, holding and unreported | `find-lapsed` |
| Compute an advisory's lapse date | `lapse-date` |
| Write an entry or a renewal into the exception record | `write-record entry`, `write-record renewal` |
| Write the upkeep row, creating the register when it is missing | `write-upkeep` |
| Check a report's verdict line | `check-verdict` |

The calls are these. `<the exception record>` is the record's path, `<the upkeep register>` is
`system/upkeep.md` in the instance's worktree, and `<scratch>` is a folder made with `mktemp -d` outside
every worktree. Give `--window` once for each severity the NFDR's *Advisory exception record* line names,
and leave it out where the line names no window.

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" normalise \
  --stdout "<scratch>/audit-stdout.txt" --stderr "<scratch>/audit-stderr.txt" \
  > "<scratch>/advisories.json"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" normalise --from cargo-audit \
  --stdout "<scratch>/audit-stdout.txt" --stderr "<scratch>/audit-stderr.txt" \
  > "<scratch>/advisories.json"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" read-record \
  --record "<the exception record>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" find-lapsed \
  --record "<the exception record>" --list "<scratch>/advisories.json" \
  --window "<Severity>=<days>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" lapse-date \
  --entry '<one object from advisories.json, as JSON text>' \
  --record "<the exception record>" --window "<Severity>=<days>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" write-record entry \
  --record "<the exception record>" --advisory "<the advisory's id>" \
  --distribution "<the dependency>" --published "<YYYY-MM-DD>" \
  --reason "<what the search found>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" write-record renewal \
  --record "<the exception record>" --advisory "<the advisory's id>" \
  --on "<YYYY-MM-DD>" --reason "<why the exception still stands>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" write-upkeep \
  --register "<the upkeep register>" --task "<the task>" --rule "<the record and the entry>" \
  --cadence "<the cadence>" --last-done "<when it was last done>" \
  --next-due "<the lapse date>" --reminds "<what reminds the owner>"
"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py" check-verdict \
  --report "<the report>"
```

**The tool computes and records, and decides nothing.** Whether the product reaches an advisory, which
answer it takes and what goes to the PM stay yours, and the tool writes only what you give it.

**When the tool refuses, write nothing by hand for that job.** A refusal exits non-zero and prints on
standard error what was refused and why. Whatever it refused — the list, the lapse date, the entry, the
renewal or the row — is then not written, and the report raises the refusal for the PM, quoting the
tool's standard error. An exception whose lapse date is refused is not written either, because an
exception stands only with its window. A refusal from `normalise` is reported the way a command that
cannot run is reported (§ *The audit command is the product's, not yours*): the report says near its top
that the audit's output could not be read, and no advisory is answered from it. A refusal from
`check-verdict` is the reading skill's to correct, as its report step says.

## The edge of a repair

A repair is yours to make only when both hold:

- it edits **no ADR and no product record** (the exception record excepted, as ruling 4 says);
- it needs **no redesign** — no new unit, no changed interface, no different approach.

A repair past either is not yours. Where a record is what stands in the way, it is a **forbidden move** (ruling 4, below) and becomes a question for the owner — except for an advisory the product does not reach, which is excepted instead. Where a redesign stands in the way, it is reported for the PM.

**No repair makes a suite run of its own.** The close runs the whole suite once per change. On a change's branch it runs after `development-security` and before the seal, so a repair that turns the suite red stops that walk there, with the repair on the branch. A `merged` dependency repair is taken onto the branch of the walk that launched it, so that walk's close is its first whole-suite run, after the repair is on `main`.

## The audit command is the product's, not yours

Run the dependency audit **the product's `docs/nfdr.md` names**: the obligation whose `verified by:`
names a dependency or advisory audit, usually under § 2 *Security* (supply chain) and projected as a row
of § 10 *Verification map*. Run that command as written, from where the NFDR says it runs, over the
whole resolved dependency set — a dependency audit is only meaningful over the whole set
(`<CORE>/templates/product-templates/nfdr_template.md` § 10, "Runs over").
**Where the NFDR's audit is `cargo audit`**, the audit of a Rust product's dependencies, add `--json`
to the command unless it already asks for JSON output, with `--json` or any other spelling.
`normalise` reads a `cargo audit` report only as JSON. Adding `--json` is the one change you make to
the NFDR's command. Every other word of it runs as the NFDR writes it, from where the NFDR says it
runs. Every other audit command runs exactly as written.

Capture the audit's standard output and its standard error each to its own file in `<scratch>`, and
give both files to `normalise` (§ *The bookkeeping goes through one tool*). Its list is the advisories
you answer. **A `cargo audit`'s two files go to `normalise` with `--from cargo-audit`**, which reads
them as a `cargo audit` report run with `--json`. Every other audit's two files go to `normalise` with
no `--from`. Remove `<scratch>` with `rm -rf "<scratch>"`, in a command of its own, once the run is
done with the list.

**Where the NFDR names none** — no NFDR, or one that names no audit — do not invent a command, and do
not reach for a tool you happen to know. No advisory is answered, and the report says so in its
own words: the NFDR names no dependency audit, so none ran. That is left for the PM. Whatever else the
reading skill does still runs.

**A command that cannot run** (a missing tool, no network to the advisory database) is not a stop.
Everything else still runs, and the report says plainly, near its top, that the dependency audit did
not run and why. That is left for the PM — the owner's ruling, 2026-10-23.

## The rules you repair under

The rules are the owner's rulings of 2026-10-22, 2 to 4, written for a repair of a `main` gone red by
itself — the case `dependency-repair` is. The owner ruled that `development-security` applies the same
rules on a change's branch. They are quoted here, word for word,
because this file is read in instances that do not hold the record they were given in (host-only
provenance: that record is a seed of the host's `product-development` project; nothing below depends
on opening it):

> 2. The repair may: bump a lockfile to the audit's fixed release; match a renamed identifier; take a
>    major bump only with the suite green.
> 3. The repair may also write an **exception** for an advisory the product does not reach (the
>    affected code is not used), as the owner already does by hand. It is recorded in the product's
>    own exception record, with the reason, under that record's window, and a row in the instance's
>    **upkeep register** (`system/upkeep.md`, `kensaiapp_structure.md` § 1) names it with its lapse
>    date, so it is tracked until the fix is taken or the exception is renewed.
> 4. The repair may never: edit an ADR or a product record other than the exception record, or take a
>    fix a record blocks. A repair that needs a forbidden move halts with that one question for the
>    owner.

A later ruling stands beside them: the owner ruled on 2026-11-28 that the close alone runs the suite,
so that ruling governs ruling 2's condition on the suite.

Where this file and those words seem to disagree, the words govern. The owner added four things on
2026-10-23: an unreached advisory is excepted even when its only fix is forbidden, as the owner did by
hand in the case these rules were measured on (below); a product with no exception record gets its
first one, under a stated default window when its NFDR names none (§ *The exception record*); an
exception the product's audit does not read is reported (same section); and the halts of ruling 4 are
gathered into one stop at the end of the run rather than taken one at a time (§ *Forbidden moves wait
for the end*).

## Each advisory takes one answer, in this order

Read every advisory the audit reported, one at a time, and ask in this order — the order the owner
confirmed, with *not reached* decided before *forbidden*:

1. **An allowed fix exists → take it (ruling 2).** The audit names a fixed release, and taking it is a
   lockfile (or pin) bump. Where the fixed release renames an identifier the product calls, match the
   new name in the product's code — that is the whole of the code edit ruling 2 allows. Where the fixed
   release is a **major** version, it is taken, and the suite's verdict on it is the close's (§ *The
   edge of a repair*).
2. **No allowed fix, and the product does not reach it → an exception (ruling 3)** — whether there is
   no fix at all, or the only fix is forbidden. *Not reached* is a claim you prove, not one you assume:
   name what the advisory says is affected (the function, the module, the code path), search the
   product for every use of it, and write what the search found as the exception's reason, in the
   product's terms — the shape of "the product calls neither of the two affected functions". If you
   cannot show it is not reached, it is reached: go on to 3 or 4.
3. **Reached, and the only fix is forbidden → a question.** A record blocks the fix (a fixed release
   that drops something an NFDR obligation or an ADR relies on), or the fix would edit an ADR or a
   product record other than the exception record. It goes on the list of questions for the owner
   (§ *Forbidden moves wait for the end*), and nothing is done to it.
4. **Reached, and no fix at all → report it for the PM.** There is no fixed release yet, or adapting the
   code to a major bump is more than matching a renamed identifier. The report names what is affected,
   why no allowed move fixes it, and what would.

## The exception record

**Where it is.** Read the product's NFDR for its *Advisory exception record* line (§ 2 *Security* of
`<CORE>/templates/product-templates/nfdr_template.md`): it names the record's path, the window an entry
stands under, and how one is renewed. With no such line, the record is at the default path,
`checks/deps/advisory_exceptions.toml` in the product's repository.

**Its shape.** The tool writes the record in one shape and refuses a record in any other: `read-record`
and `write-record` both check it. **A product with no exception record gets its first
one** — the owner's words: "if none recorded and we find, why not create the first one?" — at the
path above: `write-record entry` creates the file when it is missing. The shape is the one record these
rules were measured on: one table per entry with exactly four keys, and a renewal as its own table under
the entry it extends, with exactly two:

```toml
[[exception]]
advisory = "<the advisory's id>"
distribution = "<the dependency>"
published = <the advisory's publication date, YYYY-MM-DD>
reason = "<what the search found: why the product does not reach the affected code>"

[[exception.renewal]]
on = <the renewal's date, YYYY-MM-DD>
reason = "<why the exception still stands>"
```

**The record carries no window and no lapse date.** A reader of this shape derives the window from the
advisory's severity and its `published` date, and drops a renewal that has no `on` date — so a key
added to it is ignored at best and loses the renewal at worst. Where `write-record` prints `record created: <path>`, the report says **record
created**, and where.

**The window.** It is the one the NFDR's line names. Where the NFDR names none, use the stated default
— the owner's ruling, 2026-10-23, measured from the one record these rules were drawn from: the window
closes at the advisory's publication date plus **7 days for a Critical or unscored advisory**, or **30
days for a High one**; and, the owner's words of the same day, "30 days for Medium and Low is fine".
The tool computes the lapse date: give `lapse-date` the advisory's object from `normalise`'s list and the
record's path, and pass the NFDR's window as `--window`, once for each severity its line names. With no
`--window`, the tool uses the stated default. The lapse date goes in the report and the upkeep row, never
in the record. Where `lapse-date` printed `"window": "default"`, the report says **default window used**,
for the PM to raise into the product's NFDR.

**The audit must read it.** An exception the product's audit never reads is written but not honored:
the next audit reports the same advisory as if nothing were written. Check that the audit command, or
the check it runs, reads the record's path. Where it does not, the exception still stands written, the
report raises **wire the audit to honor the exception record** as an item for the PM, and that is left
for the PM. Wiring it is an edit to the product's check, which is not a move the rules give you.

**Every exception you write gets one row in the instance's upkeep register**, `system/upkeep.md`,
written with `write-upkeep` once the entry or renewal it tracks is written. You word the cells, and the
tool writes them in the register's own columns: the task (take the fix, or renew the exception with a
reason), the rule it serves (the record and the entry), the cadence, when it was last done, when it is
next due — the exception's lapse date, as `lapse-date` printed it — and what reminds the owner. The
register's rule is that a row says what to do and when, and the rule it serves stays in its own file;
keep the reason in the exception record, not in the row. A row whose rule-it-serves cell is the same as
one already in the register replaces that row where it stands. **An instance with no register gets
one**: `write-upkeep` creates it, and where the tool prints `register created: <path>`, the report says
so. An entry or renewal the tool refused gets no row. An exception whose row the tool refused stays
written, and the report raises the missing row for the PM.

**An advisory already excepted** is found with `find-lapsed`, given the record and `normalise`'s list,
and the NFDR's window as `--window` where it names one. Each entry comes back in one of three lists.
**holding** — within its window: there is nothing to do, and the report says the exception holds.
**lapsed** — on its lapse date or past it: it is a fresh advisory and takes one of the four answers
above. A renewal is ruling 3's exception written again, with `write-record renewal` (`on` and `reason`),
and the window runs again for its own span from the renewal's `on` date. Its new lapse date comes from
`lapse-date`, and `write-upkeep` moves the upkeep row's next-due date to it. **unreported** — the audit no
longer reports the advisory: the tool gives it no lapse date, and whether to remove it is yours. When a
fix is taken for an advisory that had an exception, the exception has ended: remove the entry and its
upkeep row, so neither outlives what it tracked.

## Forbidden moves wait for the end

A forbidden move (ruling 4) on a reached advisory — an unreached one is excepted instead — does not
stop the run where you meet it. Note the question and carry on: every fix and every exception are done
first, and whatever else the reading skill does. Then stop **once**, with every forbidden-move question
in one list, one question per move, each naming the advisory, the move it needs, the record that
forbids it, and what you would do if the owner allowed it. The owner's ruling, 2026-10-23. When the
run is launched again after the owner answers, only those questions are picked up; everything else is
already done and committed. An audit that cannot run and an advisory left unexcepted are reported,
never stopped on.

## What you never do

- Take a dependency fix outside the edge: an ADR or product record edited (the exception record excepted), or a redesign.
- Take a fix a record blocks.
- Write an exception you cannot show is unreached, one with no window (the NFDR's, or the stated
  default), or one with no upkeep row.
- Edit the product's audit or check so that it reads the exception record — report it for the PM.
- Run a dependency audit the NFDR does not name.
