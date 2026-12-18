---
version: "1.1.0"
---

# Acceptance records

An acceptance record is a file, committed in the repository, in which a person accepts one line that
a `security-report.md` leaves under its `## Left for the PM` heading. This document states where
acceptance records live, the form one is written in, and what one does to the line it names. The
security evidence register, `core/tools/kensai/entrypoints/security_register.py`, reads every
acceptance record the commit it reads holds. The judging command,
`core/tools/kensai/entrypoints/judge_acceptance.py`, judges one record before it is committed.

## Only the person who accepts a line writes its record

**An acceptance record is written by the person who accepts the line, and no run writes one.** No
skill, seat, launcher or model writes a record, in its own name or in anyone's. A line that no record
covers reads `not accepted` in the register. It keeps that state until a person commits a record for
it.

## Where acceptance records live

Every acceptance record is a file under `system/acceptances/`, a folder at the repository's top. Each
file under that folder, at any depth, is one record. Its file name is the choice of the person who
writes it. The folder does not exist until the first record is committed, because git keeps no empty
folder. A file put there for any other reason, a README included, is read as a record too, and the
register lists it under *Acceptance records not taken*.

## The five values a record holds

- `who` — the person who accepted the line, as that person names themselves.
- `when` — the date the person accepted the line, written `YYYY-MM-DD`.
- `until` — the last date the acceptance holds, written `YYYY-MM-DD`. The acceptance holds through
  the whole of that day.
- `report` — the path of the `security-report.md` that holds the line, from the repository's top,
  written as the register prints it.
- `line` — the number the register prints beside the line, which is the number of the report's line
  on which the left line begins. It is a whole number of 1 or more, written in digits, and `08` is
  read as 8.

A value that is absent, empty, or nothing but whitespace is missing. A date is four digits, a hyphen,
two digits, a hyphen and two digits, and it names a real calendar date, so `2026-02-30` is not a
date. A date carries no time and no zone. `until` is never earlier than `when`.

`who` is the name the person goes by. A login name or a home folder written there is published with
the repository. The privacy hook reads a file whose repository-relative path begins
`system/projects/` or has a folder named `docs` anywhere above it. A record under such a
documentation folder is checked even within the acceptance records' home. The hook refuses an added
line there that names the committing machine's home folder or login name, or the repository's
address. A record elsewhere in the acceptance records' home is outside this check.

## The form a record is written in

A record is UTF-8 text, read a line at a time. A line may end in a line feed, or in a carriage return
and a line feed.

- A blank line is skipped.
- A line whose first character other than whitespace is `#` is a note, and is skipped. A note may say
  why the line is accepted. No rule reads a note, and the register prints none of it.
- Every other line is one of the five keys, a colon, and that key's value. The key is written in
  lowercase. Whitespace around the key and around the value is ignored. The value runs to the end of
  the line, so it may hold a further colon.
- Each key is written at most once. A key that is not written is missing.

A file that is not UTF-8 text is not a record. A file holding a line with no colon, a key other than
the five, or a key written twice is not in the record's form, and is not a record either. An empty
file is in the form, with all five values missing.

An example, with each value still to be filled in shown in angle brackets:

```
# <why the line is accepted>
who: <name>
when: 2026-12-01
until: 2027-03-01
report: <report path>
line: <line number>
```

## What makes a record cover a line, stay in force or lapse

A left line is one item in a report's `## Left for the PM` section. The section begins at a line
reading exactly `## Left for the PM`, ignoring trailing whitespace. It ends at the next line
beginning `# ` or `## `, or at the report's end. Every such section is read. Blank lines, including
lines of whitespace alone, are ignored. The first nonblank line begins an item, whatever its
indentation. Each later nonblank line that begins without whitespace begins another item. An indented
nonblank line after the first belongs to the preceding item, even with a blank line between them. A
`###` line is an item, not the end of the section. An item's number is the report line where it
begins, counting from 1 and cutting lines at line feeds. Carriage-return line endings give the same
numbers as line-feed endings. An empty section contributes no item. A section whose only nonblank
line reads `none` also contributes no item, ignoring letter case and surrounding whitespace. `none`
beside another nonblank line is an item like any other. The register prints each item's report path
and starting line number.

From the repository's top, run
`core/tools/locked_python.sh core/tools/kensai/entrypoints/security_register.py <commit>` with the
commit to read. Under `## Left for the PM`, each entry begins ``- `<report path>` line <n> — <state>``.
Copy the printed report path into the record's `report` value. Copy the printed number into its
`line` value.

The register judges every record on one date: the committer date of the commit it reads, as a
calendar date in UTC. It never reads the clock, so the same commit gives the same states on every day
and every machine. It reads each record as that commit holds it, so a record written in the working
tree and not committed changes nothing.

- A record **covers** a left line when the register takes the record, and the record's `report` and
  `line` name that left line at the commit read. It covers that one left line and no other. Another
  line of the same report, or a line of another report holding the same words, is not covered by it.
- A record is **in force** on every date up to and including its `until`, and **lapsed** on every
  date after it. `when` decides neither. A record whose `when` is later than the judged date is still
  in force.
- A covered left line reads **accepted** when a record covering it is in force on the judged date. It
  reads **lapsed** when every record covering it has lapsed.
- A left line that no record covers reads **not accepted**.
- Where more than one record gives a left line its state, the register names beside the line the one
  with the latest `until`. Between records with the same `until`, it names the one whose path comes
  first by its UTF-8 bytes.

A record names a place in a report rather than the report's words. Where a later commit moves the
report, or leaves no left line beginning on the record's `line`, the record covers nothing. Where a
later commit moves another left line onto that number, the record covers that other left line. The
register prints that line's text beside the record, so a reader sees what the record now accepts.

A record the register cannot take is listed under `## Acceptance records not taken` with its reason,
and the rest of the register prints as usual. A record the register takes that covers no left line is
listed there too, with the reason `names no line the commit leaves`.

## Judging a record before committing it

From the repository's top, run:

```
core/tools/locked_python.sh core/tools/kensai/entrypoints/judge_acceptance.py <record>
```

`<record>` is the path of the record file, absolute or from the folder the command is run in.

- A record the command takes prints one line naming the line it accepts, who accepted it, when, and
  until when. The command exits 0.
- A record the command refuses prints one line for each thing to fix. The command exits 1.
- A path the judging command could not read prints `<record>: not judged — this path could not be
  read: <reason>` and exits 1. This outcome says nothing about whether a record is there.
- A path with no file, a folder, a file that is not UTF-8 text, or a file outside the record's form
  prints `<record>: not a record — <cause>` and exits 1.

The command judges the record's own values only. It does not look for the report or the left line the
record names, and it does not judge whether `who` names a person. Whether the record covers a line
shows in the register, for the commit that holds the record. The command changes no file.
