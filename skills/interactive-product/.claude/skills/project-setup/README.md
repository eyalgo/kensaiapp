# project-setup

Starting a product in kensaiapp used to take knowing the machinery: run `project-stamp`, launch the
PRD, answer its companion, launch the finish line, answer that one. A newcomer knows none of it. This
skill is the front door for a project in a kensaiapp: one conversation in plain words, after which the project exists and its
definition is being written from the owner's answers — the whole of it, or just its first two documents, as the owner chose.

## What It Does

- Interviews the owner with `AskUserQuestion` screens and chat questions, in plain language, one
  question at a time, offering a suggested answer where the idea or the material already holds one
- Records what kind of product it is (software or not), how much of it is written down before the
  work starts, where it lives, what it looks after outside itself, and what material it starts
  from — on the project card
- Asks how much is written down first: software takes everything, just what it is and when it's
  done, or nothing; a product without code takes the second or nothing, never everything
- Stamps the project through `project-stamp`'s script
- Writes the owner's answers as round 0 of the PRD's and the finish line's companions, in the templates'
  exact shape (`scripts/write_companion.py`), marking each answer that came from a suggestion,
  and commits them
- Starts the chain the owner's choice names, which answers its own follow-up questions as every
  chain does: `product-docs` for everything, walking PRD → finish line → SRS → UXD → DESIGN →
  CONTENT → SDD → FDR → ADR → NFDR with no stop between; `prd-and-finish-line` for just what it is
  and when it's done, writing the PRD and then the finish line — unless nothing is written down
  first, when it stops at the stamped project

## File Structure

```
project-setup/
├── SKILL.md                      # the flow — interview, stamp, companions, commit, chain
├── README.md                     # this file
├── scripts/
│   └── write_companion.py        # renders a round-0 companion from its template and the answers
└── tests/
    └── test_write_companion.py   # the rendered shape matches each template
```

## Depends On

- `project-stamp` — its `scripts/stamp_project.py` creates the project and writes the card
- `core/launchers/product-docs/` and `core/launchers/prd-and-finish-line/` — the chain it starts at
  the end, one per definition
- `product-prd` and `project-finish-line` — the runs that read the companions it writes

## When to Use

When someone wants to start a new project or product — especially someone new to kensaiapp who
has an idea and does not know where to begin. For a project that already exists, use the document
skills directly; for only the management folder with no interview, use `project-stamp`.
