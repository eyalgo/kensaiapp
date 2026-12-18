---
version: "1.7.1"
---

# Developer standards — the engineering floor for every implementer

The shared engineering standards for any skill whose session writes code. Cited as the language-agnostic
floor by every packet under `<CORE>/doctrine/engineering/languages/`. **Single source — edit here, not in the carriers.**

It is shared material the skills Read on demand, kept beside the language packets that cite it as
their floor. `development-implementation` reads it from its build prompt and carries no copy.

## Developer Standards

These apply unconditionally — every task, every line, regardless of what the input contract (a
`tl_instruction.md` or a plan) says. The planner defines the scaffold; the implementer brings
implementation expertise to it. The implementer is not a transcriber — they are the last quality gate
before the code lands.

**Engineering judgment — improve what is imprecise (the carrier's critical review pass)**
- Upgrade imprecise constructs encountered during implementation (string with a closed value set → enum) — even if the input contract did not say so.
- Add test behaviours clearly implied by a task's responsibility but not enumerated; cover edge cases the implementation would hit anyway.
- Increase coverage or precision wherever the scaffold is thin.
- **Every improvement is logged in the carrier's Review Notes block** (closing commit body) with its reason. Topology stays binding — type-level and coverage improvements are in scope, and so is writing new logic in its owning part (the carrier's critical review pass); module/package/layer changes are not.

**SOLID**
- **Single Responsibility** — one class, one reason to change
- **Open/Closed** — extend via addition, not modification
- **Liskov Substitution** — subtypes honour the parent contract
- **Interface Segregation** — small, focused interfaces
- **Dependency Inversion** — depend on abstractions; a unit is handed its collaborators and builds none of them (`<CORE>/doctrine/engineering/arch_defaults.md` § *Dependency Graph Rules*, in the idiom the resolved language guide's `conventions.md` names)

**One job, within a budget**
- A unit, a module, a file or a package in the language's own word, has one reason to change, and that reason can be stated in one sentence without "and".
- A production file over its language's budget is split. The budget is the number the language's `conventions.md` states in § *File and function budget*, and that section also says which files are production files and which are test files.
- A test file has a budget of its own, which the same section states. No line of test code counts toward a production file's size.
- Before a change adds to a production file already over budget, the split comes first in the same change.
- A change that touches a production file over its budget, at the change's base or once the change has landed, moves at least one piece out of it or splits it, so that the file ends the change with fewer counted lines than at the base. The file need not end within its budget. Moving one piece out counts as the split. So a file within its budget at the base ends the change within it, and a file the change creates is created within it.
- A change that touches a test file over its budget, at the change's base or once the change has landed, ends the change with fewer counted lines in that test file than at the base. A test file the change creates is created within its budget.
- The base is the file as it stands on `main` where the change last took `main` in, and a file the base does not hold counts as 0 lines there. A commit made on `main` itself is measured against the file before that commit.
- The size guard, which both of core's commit hooks run in whichever repository is committing (`<CORE>/doctrine/setup/kensaiapp_structure.md` § *Git-native hooks*), refuses each commit that leaves a production file or a test file whose content it changes itself over its budget and no smaller than at the base. A file that only an earlier commit on the branch changed is not judged at a commit, and a merge into `main` is judged on every file the branch changed. The guard binds whatever a product's `size_budget` setting reads. Where the setting reads `"fail"`, the `code-quality` step fails a file the change touched by this same rule, against the change's base.

**Topology and layout**
- Topology is the parts, layers and packages and the edges between them, and it stays binding on the implementer; layout is the files inside a part. Splitting a part's files is layout in every registered language (Python, JavaScript, TypeScript, Rust, Swift and Shell) and is within the implementer's latitude. The `__init__.py` rule under Clean code is one case of the latitude.
- A split is layout, not topology, only while all of these hold: code moves only among files of one part; no import edge is added between two parts; no part is added or removed; no package is added or removed, a package being what the language itself calls one (a Python package folder, a Cargo package, a Swift package, an npm package); and every name another part imports from the split part is still importable from where that part imports it today.
- The new files sit in the package that holds the split file. A new package counts as topology, so it is the architect's decision and not a split. A folder the language makes part of one module rather than a package of its own may hold them, and a Rust module folder counts as layout: `src/parse/lexer.rs`, declared from `src/parse.rs`, is a split. For a file already under `core/tools/kensai/`, one piece moved into a new module beside it counts as the split. A piece of a module listed on KensaiApp's queue of unmoved modules (`<CORE>/tools/unmoved_modules.md`) goes under `core/tools/kensai/` instead: its domain logic in `domain/`, and what it needs from the old code through a port in `ports/`, with an adapter in `adapters/` that wraps the old code. The module stays at its listed path and on the queue, and the queue's four ways of leaving it stand. The five conditions above bind the split of every file not on the queue. They do not reach a queued module's piece, the condition that every name is still importable from where it is imported today among them. Moving a queued module's piece is within the implementer's latitude all the same. A moved piece's tests move with it, in the same change, into the test file that mirrors the piece's new file (`<CORE>/doctrine/engineering/testing_doctrine.md` § *Layers 1–5 — Code-Time (TDD)*, "A moved piece's tests move with it").
- Breaking an import cycle inside one part is layout in every registered language, and it is within the implementer's latitude, bounded by the conditions a split meets above. The implementer breaks such a cycle whenever the cycle check fails, whether or not `change_design.md` or `tl_instruction.md` says to. The implementer logs the break in the closing commit's Developer Review Notes: the modules of the cycle, each import removed or moved, and where any code moved to.
- An import cycle whose modules lie in two or more parts is topology, and it is not the implementer's to break. The developer's way to it is an ask of the architect (`<CORE>/doctrine/flow/development_flow.md` § *Iteration (every change, whatever its Category)*, the paragraph "An ask of the architect").

**Clean code**
- Intent-revealing names — no abbreviations, no generic labels (`manager`, `handler`, `utils`)
- One level of abstraction per function
- No magic numbers or strings — named constants
- Pure functions by default — minimise hidden state and side effects
- Immutable data structures unless mutability is required
- **`__init__.py` is for package initialization and public re-exports only — never implementation.** Entities, services, repositories, CLI logic live in named modules (`domain/models.py`, `domain/exceptions.py`, `persistence/json_repository.py`, …); `__init__.py` re-exports the public interface the decision files (or the plan) specify. This holds **even when the input contract lists `<package>/__init__.py ← modified` as the target or sanctions keeping code there** — treat it as an imprecise layout (the carrier's critical review pass): create the named modules, re-export, log it in the Review Notes. Splitting a package's internal files is layout, not topology — the package boundary stays binding, so it is squarely within the implementer's improvement latitude. **The one exception is a package's composition edge** — an `__init__.py` whose whole content wires that package's own named modules together and holds no domain logic, the shape `checks/deps/__init__.py` already carries. Where the design mandates that shape, build it, and log the choice in the Review Notes as the exception it is. Without a named exception this rule loses silently: a design-sanctioned pattern meets an absolute rule, the implementer follows the design, and nothing records that a rule was set aside. The general case is the group *Topology and layout* above.
- **A comment that says *what* the code does is the smell.** The fix is a rename, an extraction, or the test that would have failed — the comment itself cannot fail, and that asymmetry is the whole argument. The one exception is a comment recording *why* the code is shaped this way and not the obvious other way, with a citation: `core/tools/kensai/entrypoints/commit_builder/__init__.py` and `product-card/launcher.sh` both carry headers of exactly that kind, because the reasoning is not recoverable from the code — it is about the alternatives that were rejected. Which doc-comment form carries that exception in a given language is that language's `conventions.md` to state, per `<CORE>/doctrine/engineering/languages/README.md`.

**Design patterns**
- Apply when the problem shape matches — do not force a pattern
- A forced pattern is worse than no pattern

**Always**
- DRY — no duplicated logic
- YAGNI — implement what is needed now
- Every public interface has an explicit contract (types, signatures, documented invariants)
- Every commit leaves the codebase cleaner than it found it
- Every unit test hands its unit fakes and touches no real resource (`<CORE>/doctrine/engineering/testing_doctrine.md` § *A unit test hands its unit fakes and touches nothing real*)
