# Project Context — tracker17

> **SETTLED — finish line reached, signed off by the owner 2026-11-16.**
> Nothing is open on its journey and nothing is left to build. The folder is kept in place as the
> record (`finish_line.md` § *Reached*); it is not active work. The product at `products/tracker17`
> stays where it is and keeps shipping as kensaiapp's public example.

**Product path:** products/tracker17   <!-- relative → internal product (recommend under products/) · absolute → external (recommended overall). development-specs/design/planning resolve fdr/adr/nfdr by appending docs/ to this path. -->
**Source material:** the owner's answers to the project-setup interview, 2026-10-05 — docs/PRD_open_issues.md until the first PRD run folds it, docs/trail/prd/cycle-1.md after; tracker16-X — the CLI task tracker whose code tracker17 prefers to reuse: task-tracker-X (code in tasktracker16x/ and tests/, definition in docs/fdr.md, docs/adr.md, docs/nfdr.md)   <!-- optional; read by product-prd at PRD time. Point at the product-intent source — proposal/brief docs, a legacy repo, links — or leave blank if the intent is supplied in conversation. Free-form; the scaffolder fills it from --source-material, else leaves <blank>. -->
**Type:** software                    <!-- software | no-code — what the product is: an app or tool with code, or something without (a profile, a body of writing, a public presence). -->
**Definition:** full      <!-- full | prd-and-finish-line | none — how far the product's definition goes: full = product-docs (PRD → … → NFDR), prd-and-finish-line = PRD and finish line only, none = no definition chain; the walk launcher walks the change directly -->
**Manages:** none                     <!-- what the product looks after outside itself — a repository, an account, a domain — or none. The product's own location is Product path:, not this. -->
**Execution type:** headless          <!-- headless (claude -p) | docker -->
**Package slug:** tracker17              <!-- auto-derived from project name -->
**Test command:** uv run --locked --project products/tracker17 pytest products/tracker17/tests/ && uv run --locked --project products/tracker17 pytest products/tracker17/tests/e2e/       <!-- runs from the change worktree's root; was the stamped pytest tests/, which collected nothing there (seal halt, 2026-10-07). Doctrine default (languages/python/testing.md); `none` for a product with no code, which then declares `Suite: none` -->
**Behave:** behave
**Setup command:** uv sync --locked --project "$(git rev-parse --show-toplevel)/products/tracker17"               <!-- `none`, or a shell command that makes a new change worktree ready to run its suite, e.g. `uv sync --locked`; development-specs runs it once through /bin/sh when it creates the change's worktree, in the directory Test command: runs in. A non-zero exit halts the change there and leaves the worktree in place. The change halts there too when the interpreter Test command: names is a relative path, such as `.venv/bin/python3`, with nothing at it. -->
**Languages:** Python                <!-- optional; comma-separated, order carries no meaning; omit for a project with no code; resolves to packets per languages/README.md. Spell each language in prose — `Rust, TypeScript, Shell`. The skeleton tree and the packet folder are both lowercase on disk and the skeleton launcher lowercases this value before it looks one up, so the prose spelling is the one to write. The SDD § 3 units table places each language's buildable units; the card does not repeat that design fact. -->
**Parallelism:** N/A — headless       <!-- docker-only; N/A for headless -->
