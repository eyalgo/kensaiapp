---
version: "2.3.0"
---

# Architectural Defaults

Candidate structural patterns the **Principal Architect** draws on when authoring a product's records.
Language-agnostic; the Python spellings are `arch_defaults_python.md` beside this file, and a product
in another language records its own.

**These are drawn on, not applied.** A default here becomes binding for a product only when that
product's **SDD chose a shape these serve** — and then it enters `docs/nfdr.md` as an ordinary entry,
traced to this file, with a `verified by:` tail like any other. Nothing stamps them in.

**Why the verb is *drawn on* — the owner's call, 2026-08-30.** A default that lands automatically
pre-decides a layered-clean shape before any SDD has weighed one, which is the recommender
`<CORE>/../skills/cto/.claude/skills/product-sdd/prompts/rich.md` § *Weighing the shape* forbids: *"a recommender… moves the choice
upstream of the SRS being read"*. It would also make SDD § 2 paperwork — the CTO does the
weighing and finds the answer already stamped. So the SDD decides the shape, and this file offers what
a run may propose once it has.

**A default a product departs from needs no justification here.** It was never binding. What needs a
reason is the opposite case — an entry in a product's NFDR that traces to nothing, which is an
invented requirement whatever it says.

---

## Package Structure

**Multi-module products:** when the system has 2+ layers with their own internal files, each module is
a package directory (`pkg/domain/`, `pkg/cli/`), not a flat file. Flat files suit single-file additions
or a small touch inside one module. A product whose FDR describes a full system takes the directories.

---

## Application Layer

Proposed for every non-trivial system. Two concerns justify it independently:

1. **Flow orchestration** — owns use-case logic (fetch entity, validate state, mutate, save). Does not
   live in entry-point handlers.
2. **Entry-point thinning** — CLI handlers and other entry points carry no logic: receive input, delegate,
   format output. This holds regardless of call count. A handler making "only one domain call" is
   still wrong if that call contains branching, transformation, or anything beyond delegation.

Do not reason from call count to omit the application layer. The question is whether the entry point
stays logic-free.

---

## Composition Root

The composition root (`main()` or an equivalent bootstrap module) is the only place that wires concrete
implementations to abstractions. It owns wiring, not flow — the only node in the dependency graph that
knows a given concrete implementation exists.

---

## Exception shape

Language-agnostic, and the spelling of each is the language overlay's:

- **A single named base.** One product-level base error type; every typed error derives from it, and
  none derives directly from the language's root error type. That is what lets an interface layer
  catch the product's failures in one clause without swallowing everything else.
- **One type per distinct condition.** A named type per error condition rather than one carrying a
  message, because callers map types to distinct outputs — exit codes, HTTP statuses, messages — and
  cannot map a string.

---

## Dependency Graph Rules

- Only the composition root imports concrete implementations. Every other module depends on
  abstractions.
- No dependency edge crosses from an inner layer to a concrete implementation.
- **Forbidden imports are stated explicitly** — never inferred from the allowed-imports list alone.
  A product's own graph lives in `docs/nfdr.md` § 1.2, both directions stated, and the Tech Lead runs
  structural verification off it.

---

## The modules inside one unit form no import cycle

**The modules inside one unit form no import cycle, in every registered language.** A registered language is a row of `languages/README.md` § *The language registry*. A unit is what the language packages as one: a Rust crate, a Python top-level package, a JavaScript or TypeScript package, or a Swift target. A Shell unit is what `languages/shell/testing.md` § *The cycle rule (layer 6)* states. An import cycle is a chain of imports, each from one module of the unit to another module of the same unit, that leads back to the module it started from. Each language guide's `testing.md` § *The cycle rule (layer 6)* states what a unit, a module and one import are in that language, and the command that checks the rule.

**This rule binds without being chosen.** It binds every product with code, and KensaiApp's own code, whatever shape the product's SDD chose. The opening of this file says its defaults bind a product only once its SDD has chosen a shape they serve. That sentence does not cover this rule.

The required architecture test proves the rule for a product (`testing_doctrine.md` § *The required architecture test*). A cycle whose modules all lie inside one part is the developer's to break, because the files inside a part are layout (`languages/developer_standards.md` § *Topology and layout*). A cycle whose modules lie in two or more parts is topology, and it goes back to the architect (`<CORE>/doctrine/flow/development_flow.md` § *Iteration (every change, whatever its Category)*, the paragraph "An ask of the architect").

---

## The four layers

A shape a product's SDD may draw on when the product's code reaches the machine — a process, the
network, the filesystem, the environment or the clock. Like every default here, it binds a product
only once that SDD has chosen it.

| Layer | Holds | May import |
|---|---|---|
| `domain` | the decisions — parsing, rules, state machines, building a command — and the flow § *Application Layer* orchestrates | `domain`, `ports`, the language's pure standard library |
| `ports` | one abstraction per external capability: a process runner, a filesystem, a clock, a network client | `ports`, the language's pure standard library |
| `adapters` | the concrete implementation of each port; the only code that touches the machine | `ports`, `domain` types, `wire`, and the libraries that reach the machine |
| `entrypoints` | the composition root per program: reads its arguments, builds the adapters and wires them into the domain | everything |

**The dependency rule:** `domain` and `ports` reach no process, no network, no filesystem, no
environment variable and no clock, by import or by call, through the standard library or any other;
they neither read the clock nor wait on it. That is what makes every unit testable with doubles: no
other path to the machine exists, so a test that hands a double in through each port has handed in
everything the unit can touch (`testing_doctrine.md` § *A unit test hands its unit fakes and touches
nothing real*, where "fake" means any double).

**`ports` imports nothing of `domain`.** `domain` imports `ports`, and the edge runs that one way. A value a port's own signature carries is declared in `ports`, beside the port. An abstraction whose signature has to carry a `domain` type is declared in `domain`, beside the code it is handed to. Read for layers that share one unit, the *May import* column above forms no import cycle. So each layer may be its own unit in every language, Rust's crates and Swift's targets included.

**An adapter is the concrete implementation § *Dependency Graph Rules* speaks of**, so only the
composition root imports one. The handler § *Application Layer* keeps logic-free sits in
`entrypoints` beside it and is handed what it calls; it imports no adapter.

A product records its own layers and their forbidden imports in `docs/nfdr.md` § 1.2, as
§ *Dependency Graph Rules* says. Each language guide's `conventions.md` states its form of the layers
and of the dependency rule, and points here.

---

## Wire and DTO types

**Every wire type of a unit lives in one home, named `wire`.** A wire type, also called a DTO, is a type that mirrors another so that a boundary can carry it: across an FFI, in an HTTP request or response, or on a command line. The `wire` home is a module, or a folder of modules, in the language's own word, and it holds wire types alone. So the unit's wire schema has one home.

`wire` imports none of the four layers. It imports only the language's pure standard library and the library that encodes its types. `adapters` and `entrypoints` may import `wire`. `domain` and `ports` may not. Because `wire` imports no layer, no import cycle can run through it.

The translation between a `domain` type and its `wire` mirror lives in the adapter or the entry point that crosses the boundary. `domain` stays free of the wire schema.

---

## A part is not a file

**A part is not a file.** A part, a row of a product's parts table (`docs/SDD.md` § 3), may hold many files. How a part's code is spread across its files is layout, as `languages/developer_standards.md` § *Topology and layout* defines layout.

---

## The seam with the quality floors

This file holds **structure** — what may import what, where wiring lives, how a system is packaged.
`quality_defaults.md` beside it holds **quality** — what a product must never do with a secret, what it
validates at its boundary, what blocks a release. Neither repeats the other, and an NFDR entry traces
to whichever of the two states the rule it realizes.

---

## The Python overlay

`arch_defaults_python.md` carries the Python spellings of the rules above — entity immutability,
repository typing, and the exception base — the way `languages/python/testing.md` carries `testing_doctrine.md`'s.
It adds no rule this file does not state; if the two disagree about a rule, this file is right and the
overlay is the copy.
