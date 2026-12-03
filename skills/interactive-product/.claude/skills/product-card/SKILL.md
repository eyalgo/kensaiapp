---
name: product-card
description: >-
  Principal PM-posture skill that writes what a product turned out to be, after
  its foundation step — the project card's derived fields (Languages:, Language
  roots:, Test command:, Behave:, Unit-tier command:) and the product's
  README.md. The README and every field but the unit-tier command are derived
  from the definition and foundation documents the product has, and the
  unit-tier command from the testing packs and skeleton frames of the languages
  the card declares. Requires Principal PM posture (halts if invoked outside a principal-pm
  session or the principal-pm subagent). It reads the SDD, the ADR, the FDR and
  the NFDR where each is present and requires none, and its report names the
  fields a missing one left to fill by hand. It runs before anything is built, and
  it is the step that makes the skeleton launcher runnable — product-skeleton
  reads the card this writes, so this runs first and never the other way round.
  Writes two files and nothing else — no code, no document under the product's
  docs/, and no skeleton. Use when a product's foundation step has run and the
  card or the README has not caught up, when the card is missing its Language
  roots or Languages line, when a README still calls a defined product a proposal,
  or when someone asks to set a product up after foundation. Do not use for
  scaffolding a new project's management folder (project-stamp), placing the
  language frames (the product-skeleton launcher), the definition documents
  (product-prd, product-srs, product-uxd, product-sdd), the foundation records
  (product-fdr, product-architecture), or cutting seeds from them
  (seeds-from-product-docs).
license: MIT
metadata:
  author: Eyal Golan
  version: "2.8.0"
  created: "2026-09-05"
  category: product-definition
  tags: card, readme, principal-pm, foundation-step, language-roots, product-card
  risk: safe
---

# product-card

## Purpose

Write the two things a defined product still has not said about itself: **the project card's
derived fields**, and **the product's `README.md`**. The README and the fields `Languages:`,
`Language roots:`, `Test command:` and `Behave:` are derived from the documents the definition chain
and the foundation step have written for this product, whichever of them are present, except that
how a Python run in `Test command:` is invoked, through `uv run`, comes from the Python skeleton
frame (`prompts/rich.md` § *`Test command:`*).
`Unit-tier command:` comes from no document. Its value is derived from the testing packs and
skeleton frames of the languages the card declares.
Neither file carries a judgment its sources did not make. A field the documents do not determine is
left as it was rather than guessed. The exception is `Unit-tier command:`, and
`prompts/rich.md` § *`Unit-tier command:`* says when the run writes that line and when it is left as
it was.

This file is the **orchestrator**: posture, path resolution, the two repositories, the gates and the
commit. **How to derive** — which documents win where they disagree, how each card field is read out
of its sources, what a settled product's README may claim, and what to do with a field the
documents do not determine — is the authoring prompt
**`prompts/rich.md`**, applied at Step 3. Nothing in it is restated
here.

**It runs before the skeleton.** The order is not a preference:
`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh` reads `Languages:`
(`languages_raw = read_field(card_text, "Languages")`) and `Language roots:`
(`if roots_raw and units is None:`), both off the card this skill writes. A skeleton run that
precedes this skill meets the Behave check first, before it reads either line. A freshly stamped
card's `**Behave:**` line holds the template's `behave | none — <reason>`, which is not a made call.
On any card whose Behave call is not made, whatever its `Languages:` line holds, the run exits 1,
says the project "has not made its Behave call, so the launch stopped and wrote nothing into the
product", and places nothing. Every outcome that follows is for a card whose Behave call is made,
where the run reads `Languages:` next. Where that line is missing or holds no value, the run exits 1
with "no 'Languages:' line" and places nothing. Where the line still holds the template's `<blank>`
and the product has no SDD, the run exits 1 and places nothing: with "not a folder" where the
product's folder does not exist, and with "no skeleton tree for language '<blank>'" where it does.
Where the line still holds `<blank>` and the product has an SDD, the run exits 1 and places nothing
in three cases: with "carries no parts table" where the SDD has no parts table in § 3 or no § 3 at
all, with "no skeleton tree for language '<blank>'" where § 3 has a parts table and no units table,
and with a refusal that the project card "does not declare" a language where a unit of the units
table names one. A units table whose every unit reads `none` meets none of these refusals: the run
exits 0 and places a folder for each unit the table names, each holding a `.gitkeep`, and no
language frame. Where `Languages:` was filled in by hand and the product's folder exists and holds
no SDD, the run exits 0, and each declared language's frame goes to the folder `Language roots:`
names for it, or to the product root where that line names none. Running the skeleton is not this
skill's — see § *Critical rules*. This skill normally follows the foundation step as well. A
foundation document that is missing does not stop this skill (§ *Inputs and where they resolve*).

---

## Posture

**The seat is read first, not judged.** Before anything else, run
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" principal-pm`. Exit 0 passes this gate and exit 1
halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
that acts unattended gates to its seat*).

**Principal PM role required.** If invoked outside Principal PM posture (neither a `principal-pm:`
session nor the `principal-pm` subagent), stop and say: *"product-card requires Principal PM
posture. Switch? (Open a session with the `principal-pm:` prefix, or run the `principal-pm`
subagent.)"* Do not shed the role. Where the **Principal PM** ends and the delivery-tier **PM**
begins is the Principal PM loader stack's to say; take the boundary from there.

---

## The two files, and the two repositories

| File | What this skill writes in it |
|---|---|
| `system/projects/<name>/project.md` | `Languages:`, `Language roots:`, `Test command:`, `Behave:`, `Unit-tier command:` — and nothing else on the card, comments included. A field the card lacks arrives as a whole line, its comment copied from the template. |
| `<Product path>/README.md` | the product's front door, corrected against the settled set. Created if absent. |

**These two can sit in different repositories, and usually do.** The card is in the instance repo —
the directory this session opened in. The README is in whatever repo holds the product. Resolve both:

- **`<instance-repo>`** — the session's own repo root. Every `system/…` and `.claude/…` path in this
  file resolves from it, and no step `cd`s away from it.
- **`<product-repo>`** — for a relative `Product path:`, this is `<instance-repo>` and the product is
  inside it. For an absolute one, `git -C "<Product path>" rev-parse --show-toplevel`, because a
  product with its own repo need not sit at that repo's root.

When the two are the same path, this run makes **one** commit. When they differ, it makes **two** —
one per repo, each staging only its own file. A commit cannot span repositories, and the alternative
to two commits is leaving one of the two files uncommitted, which is the state this skill exists to
end.

---

## Inputs and where they resolve

- **`system/projects/<name>/project.md`** — the card, and the binding. Its `Product path:` field
  resolves the product; every later `Product path:` in this file means that field. A placeholder or
  an unfilled value halts the run: both outputs resolve from it, and there is nowhere to write even a
  report of the gap.
- **The foundation set** — `<Product path>/docs/SDD.md`, `<Product path>/docs/adr/`,
  `<Product path>/docs/fdr.md`, `<Product path>/docs/nfdr.md`. **Each is read in full where present, and
  none is required.** No missing one of the four halts the run, alone or together. A product whose card
  reads `Definition: prd-and-finish-line` has no SDD, and that is a normal shape. `docs/adr/` counts as
  missing when the directory is absent or holds no decision record, a `NNNN-<slug>.md` file. An index
  alone, `docs/adr/README.md`, is not one. A field no present document determines is left as the run
  found it and reported, never guessed (the prompt's § *When the documents do not determine a field*).
  For `Unit-tier command:`, the prompt's § *`Unit-tier command:`* says when the run writes the line
  and when it is left as the run found it.
- **The rest of `<Product path>/docs/`** — read it by **listing the directory**, not by recalling
  filenames. Whatever else is there is input the run is entitled to. Skip binary assets.
- **`system/projects/<name>/finish_line.md`** — the declared terminus. It bounds what the README may
  promise. Absent or still the stamped placeholder: record it in the report and derive best-effort;
  never halt.
- **`<CORE>/templates/project_template.md`** — the grammar of every card field, in that field's own
  inline comment.

---

## Workflow

### Step 1 — Identify the project, resolve the paths

**The argument is a project name, and nothing else.** Given a path, a product name, or a card, halt
and say what was wanted: the name of a directory under `system/projects/`. Identity in, file derived —
a caller who may pass either form makes the run guess which one it holds, and a product name and a
project name coincide often enough that the guess is usually right and silently wrong the once it
matters.

Read `system/projects/<name>/project.md`. Resolve `Product path:`, `<instance-repo>` and
`<product-repo>` per § *The two files, and the two repositories*. If more than one project exists and
the target is ambiguous, halt and report the candidates — nothing resolves without a project.

### Step 2 — Read current state, and check the inputs are on the record

Read every input named in § *Inputs and where they resolve* that is present, in full, plus the README on
disk if there is one.

**The foundation documents that are present must be committed.** Run `git -C "<product-repo>" status
--porcelain -- <the resolved path of each present one>`; any output halts the run, naming the file, for
the owner to commit or discard it before re-running. Where none of the SDD, the FDR, `docs/adr/` and the
NFDR is present, no `git status` command runs, and the check passes. The present documents are the ones
the derivation reads, so a document counted missing, a `docs/adr/` with no decision record among them, is
neither read nor checked. A missing document is never a reason this check halts. The card and the README
become the standing facts every later run reads, so a card derived from an uncommitted document can be
traced to text the owner later discards.

Note each input's `Status:` line as you read it, and note which of the four foundation documents is
missing. The report carries them (the prompt's § *Inputs you work from* says why they are reported
rather than written into either output).

### Step 3 — Derive and write the two files

Apply the authoring prompt **`prompts/rich.md`**. It owns the
derivation entirely; this step adds only where the writing lands, which § *The two files* above
states.

**Edit the card in place, field by field.** Replace the value between `**Label:**` and the field's
inline comment, and leave the comment untouched — it is the field's grammar and the only statement of
what the field accepts. A field the present documents do not determine keeps the value it had, whether a
present document leaves it open or the document it comes from is missing.
`Unit-tier command:` is the exception, because no document is its source. Its value comes from the
testing packs and skeleton frames of the languages the card declares, and the prompt's
§ *`Unit-tier command:`* says when the run writes it and when the line keeps the value it had.

**A field the card does not carry at all is added, not skipped.** A card stamped before the template
grew a field is missing its line entirely, so there is no value to replace — `Language roots:` is
the live case, and the frontmatter `description`'s trigger list already names it. When the present
documents determine such a field, or, for `Unit-tier command:`, when the prompt's
§ *`Unit-tier command:`* gives a command, insert the whole line at the position
`<CORE>/templates/project_template.md` gives it relative to the fields the card does carry, and copy
that template's inline comment for the field **byte for byte**; never compose one, because the
comment is the field's grammar and this skill is not its author. For a field other than
`Unit-tier command:`, when the present documents do not determine it, add nothing and say so in the
report. A card lacking `Language roots:`, whose line the template places directly after
`Languages:`, gets that line only where the present documents state a root for a declared language.
Where they state none, or the SDD's § 3 carries a units table, it gets no line and the report says
so, as the prompt's § *`Language roots:`* sets out. The only reader of `Language roots:` skips a
value it finds empty (`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh`,
`if roots_raw and units is None:`), so an absent line and an empty one are the same line to it, and
adding a line with no value says nothing an absent line does not. Every new card carries that empty
line, and the run leaves it in place where it writes no root. For `Unit-tier command:`, add no line
only when the prompt's § *`Unit-tier command:`* gives no command, and say so in the report. No
document is that line's source, so what the documents leave open is never a reason to leave it out.
Why a card that lacks `Unit-tier command:`, and for which the prompt's section gives no command,
gets no line is stated in the prompt's § *`Unit-tier command:`*, in its paragraph *Where the line is
written*.

### Step 4 — Commit through the builder

Commit through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply
its variables. This step never hand-writes a `git commit`, spells a trailer, `cd`s into a repo, or
stages by hand.

- **The stage list.** `--add system/projects/<name>/project.md` in `<instance-repo>`;
  `--add <README path relative to <product-repo>>` in `<product-repo>`. One `--add` per commit, and
  each commit stages only its own repo's file.
- **Two repos, two calls**, with `--repo` naming each in turn. Run the card's commit first: the
  README is the readable half and the card is the half a machine reads, and a run interrupted between
  the two leaves the machine-read half landed rather than the prose.
- **A run that changed neither file makes no commit.** Report the state and stop.
- **The card commit's body names every test run left out of `Test command:`**, with the NFDR gate
  that names it and the work that adds its tests. A run's report is read once, and the commit is
  where a later reader finds why the gate is shorter than the NFDR.
- **Actor:** `--actor principal-pm --skill product-card` when running as the `principal-pm` agent;
  from an interactive `principal-pm:` session with no agent named,
  `--role "Principal PM" --skill product-card`.
- **And `--prompt product-card/rich`**, naming the body this skill carries.
- **`--reasoning-effort`**, on each of the two calls. Pass `--reasoning-effort` exactly as the run's
  bootstrap names the level, and omit it when the bootstrap names none
  (`<CORE>/doctrine/governance/commit_via_builder.md` item 7).
- **The directional** is `Finish-line:` or `Shukuba:`, resolved against
  `<CORE>/doctrine/governance/commit_format.md` § *Directional trailer* — the trailer follows the
  commit's scope. Both files are project-scoped, and this step runs upstream of the delivery loop, so
  a project with no open station resolves to its finish line. The same directional rides both commits: the
  product repo carries no `system/projects/`, and the builder reports that referent as uncheckable
  rather than wrong.

### Step 5 — Report

Report, briefly:

- **the card fields written**, each with the value and where it came from: the document, or, for
  `Unit-tier command:`, the pack line and the frame file;
- **the fields left alone**, and why — unchanged by the present documents, not determined by them, or
  left for missing information. For `Unit-tier command:`, the reason is one the prompt's
  § *`Unit-tier command:`* gives;
- **the README**, by path, and which claims were corrected;
- **the inputs read and the status each carried**, every one of them, not only the unsettled. Each of
  the SDD, `docs/adr/`, the FDR and the NFDR is named, with its `Status:` or as not present;
- **anything the documents did not determine**, with what they would have to state for it to be
  derivable, and the missing document where its absence is why;
- **the fields to fill by hand**, where the FDR, `docs/adr/` or the NFDR is missing — each missing one
  by name, and each card field the run left for missing information, for the owner to fill by hand.
  Where the run left none, say that no field is left to fill by hand. A missing SDD alone adds no such
  line. Which fields are left for missing information is the prompt's § *When the documents do not
  determine a field*;
- **any test run left out of `Test command:`** because its folder holds no test yet, with the NFDR
  gate that names it and the work that adds it back, and any run added back because its tests have
  landed (the prompt's § *`Test command:`*);
- **the commit SHA per repo**, or that the run changed nothing;
- **the next move: the skeleton.** Name `<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project>` as
  the owner's, and say whether the product already has a skeleton. Do not run it.

---

## Critical rules

- **Two files, and no third.** No code, nothing under `<Product path>/docs/`, no other card field, no
  other project's card.
- **Never run the skeleton, and never place, move or delete a frame file.** The launcher is
  deterministic and the owner runs it; this run only makes it correct to run.
- **The card's stamp-time fields are not yours** — `Product path:`, `Package slug:`,
  `Execution type:`, `Parallelism:` — nor is `Source material:`, which is upstream of the PRD.
- **Every inline comment on the card survives byte for byte.** A field the card carries is edited by
  replacing its value, never by rewriting its line; a field it lacks is added as a whole line, with
  the template's comment copied rather than composed.
- **A document found wrong is a finding, not an edit.** The definition and foundation documents
  belong to the seats that authored them; say so in the report and change nothing.
- **There is no companion open-issues file, and its absence is a decision.** What a run cannot derive
  reaches the owner in the report — the prompt's § *When the documents do not determine a field* owns
  why a card field is not the kind of thing a companion loop settles.
