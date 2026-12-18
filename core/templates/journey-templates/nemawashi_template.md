---
version: "1.7.0"
---
<!-- The version above is template-file metadata; it is not copied into the seed. Nor is this block.

     What this is: the shape of ONE 根回し Nemawashi — an idea. Not the folder that holds ideas.

     THE TWO FILES WITH THIS NAME, AND WHY. `journey-templates/` holds the shape of a journey
     ARTIFACT, read by a model that then authors a fresh one. The top level holds the shape of the
     FOLDER'S README, copied byte-for-byte by `spawn_satellite.py`. Two consumers, opposite formats —
     `core/templates/README.md` § the two-consumer table. So:

       journey-templates/nemawashi_template.md   <- this file: one idea
       nemawashi_template.md                     <- the instance seedbed's README
       journey_nemawashi_template.md             <- a project seedbed's README

     A model reads this and writes a fresh file. Nothing here is copied.

     Lands at `journey/nemawashi/<YYYY-MM-DD>_<slug>.md` (project, authored by the PM or the Principal
     PM materializing a plan) or `system/nemawashi/<YYYY-MM-DD>_<slug>.md` (instance, the Principal
     PM's — no PM can reach it). Date is the day it was seeded; slug is a few words in kebab-case.
     The same idea becomes `journey/nemawashi/<idea>/seed.md` once a `shukuba-refine` run first
     writes a per-unit report beside it — this file's own shape either way, never the report's.

     THE TWO RULES THAT ARE NOT NEGOTIABLE, both from the seedbed README this stamps beside:

     1. ONE IDEA PER FILE, moved whole. A finished seed is relocated to `trail/`, never struck
        through and never marked done in place.
     2. TERSE. A seed is a working note, not a report — `<CORE>/docs/journey_move.md` § Don't bloat the
        journey. It is read while walking, by someone who needs one thing from it. A seed that grew
        into a report buries the thing they opened it for. Source case: a 62-line entry cut to 25
        with nothing lost.

     SECTIONS. `## What it is` and `## Source` are always written. `## Stations` is there whenever the
     route is KNOWN — which follows how the seed arrived, not whether it is picked. An idea seeded as
     it arises usually has no route yet and gets no checklist; inventing one before the work is picked
     is the fixed-plan the checklist exists to avoid. It gains one when it is picked and keeps it if it
     is later un-picked (`<CORE>/docs/michi_agari.md` § *How we work — walking a project's journey*, step 1 — the pick — and the
     Quick reference's un-pick bullet). A seed materialized from a plan, or stamped
     by a script, arrives with its route and carries the checklist from the start
     (`<CORE>/docs/michi_agari.md` § *Who owns each step — and where the seeds come from*, the row *Cut an idea, or a product's
     settled documents, into seeds*; `project-stamp`'s setup seed is the stamped case). The last
     two are written only when they say something; an empty heading is worse than no heading.

     THE CHECKLIST IS THE PLAN. There is no separate plan folder. Each unchecked item opens one 宿場
     Shukuba when it is worked; `shukuba-retire` ticks it when that station is reached. Grow and refine
     it as the work reveals stations — it is not fixed up front. Never append a marker to a line:
     a new item is written with `[ ]` or `[x]` only, `[~]` is read on an item already on disk, and a
     parked station leaves its item `[ ]` because that leg is still unwalked.
-->

# 根回し Nemawashi seed — <the idea, in a phrase>

## What it is

<The idea itself, in a few sentences. What is wrong or missing today, and what the world looks like
once this is done. Write it so someone who has never seen it can act on it — a seed may sit in the
candidate pool for weeks before it is picked.>

## Source

<Where this came from, cited: the run that surfaced it, a `path:Lstart-Lend`, a commit SHA, an owner
decision with its date — or, where it came from a seed or a station, that artifact by its triple, per
§ *Relation to existing work* below, never by path. A seed with no source is an assertion, and the session that picks it up cannot
check it.>

## Stations — dynamic checklist

<!-- One item per station. An item may run on over the indented lines after its first line.
     Present from the start or written later — SECTIONS above says which.
     `<station slug>` is fenced rather than the triple `single_source.md` requires elsewhere: the
     item is written before the station file exists, so there is no dated stem yet to name — the
     triple's `<name>` is `<YYYY-MM-DD>_<slug>`, and the date is only fixed the day the PM opens the
     station. Once a station is open, a *reference to it* from elsewhere is the triple; this
     checklist's own line is the one place that necessarily still names the slug alone.
     The clause names every part a ruling of the seed lists; terse cuts words, never a named part. -->

<!-- THE ITEM GRAMMAR. core/tools/kensai/domain/seed_items.py owns it and states it in full.
An item stands only in this section: the one under the seed's first heading that begins
`## Stations`, up to the next `## ` heading. A line that opens with `- [`, one character and `]`,
after any indent, starts an item, an indented one included. A line that does the same with `*` or
`+` in place of the dash, or with more than one space or a tab between the dash and the `[`, starts
an item too, and that item is malformed.
The character between the brackets is the tick: a space is open, `x` is ticked and `~` is withdrawn.
An item runs on over each following line indented by a space or a tab, a blank line between two of
them included. It ends at the next item, at a line that begins in the first column, or at the end of
the section.
The text after the `]`, joined across the item's lines up to its first blank line, is its first
paragraph. The paragraph's first em dash with whitespace on both sides splits it: the name stands
before the dash and the clause after it. A dash that ends the first line splits it the same way.
A paragraph with no such dash is all name. What follows the item's first blank line is its note.
The slug is the name with its bold markers, its backticks and a leading item number such as `1. `,
`1a. ` or `4↳. ` set aside, when what is left is a slug. A name that leaves no slug is still an
item.
An item is malformed when its tick is any other character, when nothing follows the `]`, when no
space or tab follows the `]`, when nothing stands before the dash, when nothing stands after it, or
when it is listed with another marker than one dash and one space.
THE COMMIT CHECKS IT. The commit hooks refuse an item a commit adds to a seed, or changes other than
by ticking it, when the item is malformed or when shukuba-open cannot read it. shukuba-open reads a
narrower form than this grammar, so a new item's first line is written `- [ ] <slug> — <clause>`:
a plain slug, the dash and the clause's first words, all on that one line. A bold or numbered name,
a dash at the line's end and a `[~]` box are read on an item already committed, and refused on a new
or changed one. A commit that only ticks items or only moves its seed has no item refused. The
commit's other checks still apply to it. An item stamped from
core/templates/project-templates/setup_seed_template.md,
core/templates/project-templates/setup_seed_prd_and_finish_line_template.md or
core/templates/instance_setup_seed_template.md is not refused while it keeps that template's item
line for line, its placeholders filled in and its tick open or ticked. Edited out of that form, it
is judged like any other new or changed item.
-->

- [ ] <station slug> — <what it reaches, in a clause>
- [ ] <station slug> — <what it reaches, in a clause>

## Relation to existing work

<Optional. What this depends on, what depends on it, and which sibling seeds it must not duplicate.
Name each one by its triple — `<project> · <kind> · <name>`, one backtick span, per
`<CORE>/doctrine/governance/single_source.md` § *A pointer at a journey artifact names project, kind
and name*. Never by path: a path spells the position, and a pick or a retire moves it. Omit the
section if there is nothing true to say.>

## Out (later / elsewhere)

<Optional but usually earned. What this idea is deliberately NOT — the adjacent work someone will
reasonably assume is included. A fence here is what stops the first station from growing to fill the
idea. Omit if nothing is at risk of being assumed in.>
