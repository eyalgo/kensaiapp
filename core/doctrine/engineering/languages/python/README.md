---
version: "1.4.0"
---

# Python — packet router

Routes each of the seven language-packet concerns to the file that answers it for Python, and
answers none of them itself. The concern set, the router rule, the resolution chain, precedence
and the packet lifecycle are one level up, in `languages/README.md`.

## The seven concerns and where each is answered

| Concern | Destination |
|---|---|
| Toolchain | `toolchain.md` |
| Layout | `layout.md` |
| Quality gates | `quality_gates.md` |
| Conventions | `conventions.md` |
| Errors and logging | `errors_logging.md` |
| Testing | `testing.md` |
| Gate environment | `environment.md` |

Every one of the seven refines `<CORE>/doctrine/engineering/languages/developer_standards.md`, the language-agnostic
floor, and none replaces it. A rule the floor states and this packet never mentions is still in
force over Python code.

## What the registry row claims

`.py`, and no second extension. No `.pyi`, `.pyw`, `.pyx` or `.ipynb` file is tracked —
`git ls-files '*.pyi' '*.pyw' '*.pyx' '*.ipynb'` returned nothing on 2026-08-21 — so there is no
second file kind for the row to name and no build step in front of the one it does.
