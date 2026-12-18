---
version: "2.1.0"
---

# TypeScript — conventions

Naming, the constructs this house prefers and avoids, and how each rule of
`<CORE>/doctrine/engineering/languages/developer_standards.md` lands in TypeScript. Nothing here is a command — the
commands are `quality_gates.md`. What the code does at a failure or an event is `errors_logging.md`.
Where files go and what they are called is `layout.md`.

Some rules below are enforceable by the lint gate and some are not, and that changes nothing about
their force: a rule here is a requirement whether or not a tool can see it.

## Naming

| Kind | Case | Example |
|---|---|---|
| Type, interface, class, enum-like constant object | `PascalCase` | `FileTree`, `EditorView` |
| Function, method, variable, parameter, property | `camelCase` | `selectedPath`, `readWorkspace` |
| Module-level constant with a fixed value | `SCREAMING_SNAKE_CASE` | `DEFAULT_SIDEBAR_WIDTH` |
| Type parameter | `PascalCase`, and a word | `Entry` or `Item`, never `TNode` or `T` |

- **No prefix that encodes the kind.** Not `IFileTree` for an interface, not `TNode` for a type
  parameter, not `_private` for a private field. The type system already says what each one is, and
  a prefix is a second statement of it that goes stale on its own.
- **A boolean reads as a claim about the subject** — `isReadOnly`, `hasUnstagedChanges`,
  `canOpenFile`. A boolean named for the branch it drives (`flag`, `check`, `doIt`) names the caller
  rather than the value.
- **The floor's ban on generic labels applies to names inside a module, not only to filenames**
  (`<CORE>/doctrine/engineering/languages/developer_standards.md`, "no generic labels"). A `Manager` class and a
  `handleData` function are the same defect as a `utils.ts`.

## The constructs this packet prefers

- **`type` for a data shape; `interface` only where declaration merging or `implements` is
  wanted.** The packet author's call, 2026-08-21. The reason: an `interface` can be reopened by any
  later declaration of the same name in the same scope, and a `type` cannot, so `type` is the form
  that says the shape is closed. Where the shape is deliberately an extension point, `interface` says
  so.
- **A closed set of values is a union of string literals, never an `enum`.** This is where the
  floor's rule that a "string with a closed value set" becomes an enum
  (`<CORE>/doctrine/engineering/languages/developer_standards.md`) lands in TypeScript, and it lands differently
  because `erasableSyntaxOnly` errors on `enum` declarations
  (https://www.typescriptlang.org/tsconfig/erasableSyntaxOnly.html; `quality_gates.md` requires the
  option). The TypeScript form of the floor's rule is the union, plus a frozen object when the
  values also need to be iterated:

  ```ts
  export type SidebarMode = "files" | "git";

  export const SIDEBAR_MODES = ["files", "git"] as const satisfies readonly SidebarMode[];
  ```

- **`satisfies` where a literal must be checked against a type without losing its own narrower
  type.** A plain annotation widens the literal and takes the precision with it; `satisfies` checks
  and keeps.
- **`readonly` on every property and array a caller is not meant to change**, and a function returns
  a new value rather than mutating its argument. This is the floor's "Immutable data structures
  unless mutability is required" made checkable by the type gate.
- **`#field` rather than `private field` where the field must actually be unreachable.**
  `private` is erasable syntax — it survives `erasableSyntaxOnly`, which errors on the class syntax
  that does have runtime behaviour, parameter properties
  (https://www.typescriptlang.org/tsconfig/erasableSyntaxOnly.html) — so it is a claim the type gate
  checks and the built output no longer carries. `#` is enforced by the runtime. `private` stays
  correct where the intent is only to keep the field out of the public contract.
- **Modules are ESM, and a relative specifier carries no file extension** — `import { readTree } from
  "./file-tree"`. `moduleResolution: "bundler"` in `quality_gates.md` is what makes that resolve,
  and it is the resolution Vite performs.
- **A type-only import says so** — `import type { FileTree } from "./file-tree"`. Under
  `verbatimModuleSyntax` an import is emitted as written, so an unmarked type import becomes a real
  runtime import of a module that may hold no runtime value at all.
- **A unit is given its collaborators through a type, as a constructor or function parameter.** `arch_defaults.md` § Dependency Graph Rules states the rule language-agnostically: "Only the composition root imports concrete implementations. Every other module depends on abstractions". In TypeScript the abstraction is a type naming the methods the unit calls: an `interface` where a class `implements` it, and a `type` otherwise, by the first bullet of this section. The concrete collaborator is imported and passed in at one place only, the composition root. A unit that constructs or imports its own collaborator does not meet the rule, because `testing_doctrine.md` then has no door to hand a fake through: "Where the subject offers no door to hand a fake through, the defect is the subject's shape and not the test's" (`testing_doctrine.md` § Layers 1–5 — Code-Time (TDD)). This idiom is the packet author's call, 2026-11-04.
- **The four layers, where a product's SDD draws them, take the module as their unit.** `arch_defaults.md` § The four layers states them and the dependency rule. In TypeScript a port is the `interface` or `type` the bullet above names, declared in a `ports` module, and an adapter is the class that `implements` it, or the object that `satisfies` it, in an `adapters` module. Only the composition root imports an adapter. A `domain` or `ports` module imports no `node:` module that reaches the machine, such as `node:fs/promises`, `node:child_process` or `node:http`, subpaths included, and reads or calls no global that does, such as `process.env`, `fetch`, `Date.now`, `new Date()` with no argument, `performance.now` or `setTimeout`.

## The constructs this packet avoids

- **`any`.** A value whose type is genuinely unknown at a boundary is `unknown`, and it is narrowed
  before it is used. `any` does not describe an unknown value — it switches the type gate off for
  every expression the value touches.
- **The non-null assertion `!`.** It asserts what the code has not checked. Where the value really
  cannot be absent, the check that proves it is cheap; where it can, `!` is where the runtime error
  comes from.
- **`as` outside a validated boundary.** A cast at the edge of a parse, immediately after the code
  that validated the shape, is a statement about work just done. A cast in the middle of a module is
  an assertion nothing backs.
- **A default export.** A named export has one spelling at every import site; a default export is
  renamed freely, and a search for the symbol then misses most of its uses.
- **A namespace.** `erasableSyntaxOnly` errors on namespaces with runtime code
  (https://www.typescriptlang.org/tsconfig/erasableSyntaxOnly.html), and a module is already the
  unit of scope.

## Comments

The floor states that a comment saying *what* the code does is the smell, allows one exception for a
comment recording *why* the code is shaped this way and not the obvious other way, and leaves each
language to say which comment form carries that exception
(`<CORE>/doctrine/engineering/languages/developer_standards.md`). For TypeScript:

- **The why-comment is a `//` line directly above the code it explains**, and it names the
  alternative that was rejected and the reason. A why-comment with no rejected alternative in it is
  a what-comment in the exception's clothing.
- **A TSDoc block `/** … */` sits above an exported declaration and carries its contract** — the
  invariants, the conditions under which it throws, and the units or ranges the types cannot
  express. This is the floor's "Every public interface has an explicit contract" in TypeScript, and
  it is the only comment form that belongs on an export.
- **A `@param` or `@returns` tag that restates the signature is deleted.** The signature is checked
  by the type gate and the tag is not, so the two drift in one direction only.

## File and function budget

A production file is at most 400 counted lines, and a function is at most 50 lines, counted as the definitions below say. Each is a ceiling: a file or a function at the number is within budget, and one line more is over.

- A counted line is one physical line of the file, the count scc reports as `Lines`, which counts code, comment and blank lines alike. It is the same count for all six registered languages, so a reader checks it by counting the lines of the file.
- A function is what rust-code-analysis emits as a function space, and its size is the inclusive span of physical lines from its first line to its last. A lambda or closure counts as part of its enclosing function, as that collector defines it.
- A test file is a file whose path has a folder named `tests/` at any depth, or whose file name ends in `*.test.ts`, `*.spec.ts`, `*.test.tsx` or `*.spec.tsx`; its content never decides. That covers `tests/unit/<module>.test.ts` and layer 5's `tests/e2e/<flow>.spec.ts`.
- A test file is at most 800 counted lines, counted as a production file's are, and a test file at 800 is within its budget. No line of test code counts toward a production file's size.
- The budget binds every production file of this language in a product KensaiApp manages and in KensaiApp's own tree, its tools, launchers, hooks and scripts. A file of no registered language has no budget: Markdown, YAML, JSON, TOML and a template are not counted.

What a unit and a split are is `developer_standards.md` § *One job, within a budget* and § *Topology and layout*. The `code-quality` step reports these sizes (`quality_gates.md` § *Measured, not gated*). Where the product's `code-quality.json` sets `"size_budget": "fail"`, a production file over its file budget, or a test file over its test file budget, fails the step when the change touched it and left it with no fewer counted lines than at the change's base. A file over its budget that the change did not touch is listed without failing, and so is every file over its budget where the setting is `"report"`. Whatever the setting reads, the size guard, which both of core's commit hooks run, refuses a commit that changes a production file or a test file and leaves it over its budget with no fewer counted lines than at its base. The rule it holds a commit to, and what the base is, are `developer_standards.md` § *One job, within a budget*. A function over its budget fails nothing.
