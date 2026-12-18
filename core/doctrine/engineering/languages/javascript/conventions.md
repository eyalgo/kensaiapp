---
version: "2.1.0"
---

# JavaScript — conventions

How JavaScript is named and shaped here. Nothing in this file but the file budget (§ *File and function
budget*) is enforced by a tool — `quality_gates.md` § What is not installed says why, and that is what
makes these conventions rather than gates. What the code does at a failure or an event is
`errors_logging.md`.

Every rule below was read off the eight tracked `.js` files (`git ls-files '*.js'`, 2026-08-21) unless
it says otherwise.

## Surface style

- **No statement-terminating semicolons.** Zero across all eight files: `grep -h ';$' … | grep -v
  '^\s*//' | wc -l` returned `0` on 2026-08-21.
- **Two-space indent** (`.claude/workflows/eval-fix.js:4-8`).
- **Single-quoted strings.** A double-quoted string appears only where the content itself carries an
  apostrophe or a single quote — `test("the fixer's prompt does not mention surfaced calls", …)`
  (`.claude/workflows/tests/eval-fix.test.js:112`) and `src.indexOf("phase('apply')")` (`:53`). An
  escape is the thing being avoided, so the outer quote changes rather than the inner one.
- **A value reaches a string through a template literal**, never through `+`. `+` joins string
  *literals* across lines, including a conditional fragment. No staying file shows that join today —
  `grep -n '+$' .claude/workflows/*.js .claude/workflows/tests/*.test.js` returns nothing
  (2026-09-18) — and no `+` in the repo has a variable on either side of it inside a message
  (`grep -nE "' \+ [a-z]" .claude/workflows/*.js` returned nothing, 2026-08-21).

## Bindings and declarations

- **`const` by default, `let` only where the binding is reassigned, `var` never.** `grep -cw var`
  returned `0` for every file on 2026-08-21.
- **A named `function` declaration for a top-level helper.** Eighteen of them across the eight files
  (`grep -nE "^(export )?(async )?function " $(git ls-files '*.js')`, 2026-08-21),
  for example `function authorPrompt(skill, root, workspace, previous)`
  (`.claude/workflows/eval-fix.js:93`). An arrow function is for an inline callback and for a stub
  passed into another function.
- **`SCREAMING_SNAKE_CASE` for a module-level constant that is a registry, a schema or a fixed
  table** — `DECISION` and `APPLY` at `.claude/workflows/eval-fix.js:35` and `:77`, and
  `SETUP_SCHEMA` at `.claude/workflows/run-skill-evals.js:47`.
  **The same casing also lands on four more module-level constants that are none of those three** —
  `EXECUTOR_OPTS`, `RUN_ITEMS` and `STAGED` in `.claude/workflows/run-skill-evals.js:142`, `:192` and
  `:217`, and `WORKFLOW` in each of the test files, a path derived from `import.meta.url`
  (`grep -nH '^const [A-Z_][A-Z0-9_]* *=' $(git ls-files '*.js')`, 2026-08-21). The corpus draws no
  single line between those four and the camelCase constants below, so read this as the observed
  exception rather than a rule that explains it. **`camelCase` for a module-level constant that is
  none of the above**, including one derived at load time: `scriptsDir` and `workspace` at `.claude/workflows/run-skill-evals.js:29` and `:100`.

Intent-revealing names, no abbreviations and no generic labels are already required by
`<CORE>/doctrine/engineering/languages/developer_standards.md` § Clean code; this file adds the casing, not the
naming standard.

## Imports and exports

- **Named exports only, and one per module.** Each workflow script exports exactly one binding,
  `export const meta` (`grep -c '^export ' .claude/workflows/*.js` returns `1` for each of the two,
  2026-09-18). No test in the staying suite asserts that count holds — the one assertion that did was
  deleted with the file it tested. **No default export exists anywhere
  in the repo**, and none is written: a default export has no name at the import site, so two callers
  can spell the same module's export differently.
- **Every standard-library import carries the `node:` prefix** — `import { test } from 'node:test'`,
  `import assert from 'node:assert/strict'`, and the same for `node:fs/promises`, `node:url` and
  `node:path`. The prefix makes a builtin unmistakable at a glance and cannot be shadowed by an
  installed package.
- **A relative import specifier carries its `.js` extension.** ES modules do not resolve an
  extensionless specifier: `node main.js` importing `'./dep'` failed with
  `Error [ERR_MODULE_NOT_FOUND]: Cannot find module '…/dep'`, and the same import written `'./dep.js'`
  resolved (run on 2026-08-21). No relative import exists in the repo today, so this rule is the
  runtime's requirement rather than an observed house practice.
- **`await` directly, never a `.then()` chain.** `grep -h '\.then(' …` returned `0` matches on
  2026-08-21. Top-level `await` is used where the module needs a value before it can define anything
  else — `const src = await readFile(WORKFLOW, 'utf8')`
  (`.claude/workflows/tests/eval-fix.test.js:30`).
- **A module locates a sibling file through `import.meta.url`**, resolved with `fileURLToPath`,
  `dirname` and `join` — `.claude/workflows/tests/eval-fix.test.js:29`. Never a path built against
  the process working directory, which is whatever the caller happened to be standing in.
- **A function is given its collaborators as parameters, and imports none of them itself.** `arch_defaults.md` § Dependency Graph Rules states the rule language-agnostically: "Only the composition root imports concrete implementations. Every other module depends on abstractions". In JavaScript the abstraction is the shape of the value passed in, an object whose methods the function calls or a function it calls. Everything the code reaches the world through arrives that way: the filesystem, a child process, the network, the clock. The concrete one, such as `node:fs/promises`, `node:child_process` or `Date.now`, is named at one place only, the composition root, and passed in from there. A workflow script already has this shape, because its runner hands it `agent`, `log`, `phase` and `args` and it builds none of them (`testing.md` § Testing a file that is not an importable module). This rule is the packet author's call, 2026-11-04, and is not read off the corpus. A function that imports and calls its own collaborator does not meet it, because `testing_doctrine.md` then has no door to hand a fake through: "Where the subject offers no door to hand a fake through, the defect is the subject's shape and not the test's" (`testing_doctrine.md` § Layers 1–5 — Code-Time (TDD)).
- **The four layers, where a product's SDD draws them, take the module as their unit.** `arch_defaults.md` § The four layers states them and the dependency rule. In JavaScript a port is the shape of the value passed in, by the bullet above, so a product needs no `ports` module. An adapter is the concrete collaborator: a Node module such as `node:fs/promises` passed in as it is, or a module of the product's own that wraps one. Only the composition root imports an adapter, as the bullet above says. A `domain` module therefore imports no `node:` module that reaches the machine, such as `node:fs/promises`, `node:child_process` or `node:http`, subpaths included, and reads or calls no global that does, such as `process.env`, `fetch`, `Date.now`, `new Date()` with no argument, `performance.now` or `setTimeout`.

## Comments

`<CORE>/doctrine/engineering/languages/developer_standards.md` § Clean code states the rule and hands this file one
question: "A comment that says *what* the code does is the smell… The one exception is a comment
recording *why* the code is shaped this way and not the obvious other way, with a citation… Which
doc-comment form carries that exception in a given language is that language's `conventions.md` to
state."

In JavaScript it is three forms, and they are not interchangeable:

1. **A single-line `/** … */` block above a function** states that function's contract in one
   sentence. No file under `.claude/workflows/` shows one today (`grep -n '/\*\*'
   .claude/workflows/*.js .claude/workflows/tests/*.js` prints nothing, 2026-09-18).
2. **A `//` block immediately above a construct** carries the floor's exception — why this shape and
   not the obvious other one — and names the alternative that was rejected.
   `.claude/workflows/run-skill-evals.js:16-25` is the model: it records why `skillDir` and
   `skillEvalsDir` are never derived from each other's parent, because "that derivation … is exactly
   what broke the moment they diverge", and cites the station that decided it.
3. **A `//` header block at the top of the file, above the imports**, where the reasoning for the
   file's whole approach is not recoverable from its code. Every test file opens with one;
   `.claude/workflows/tests/ad-hoc-flow.test.js:11-27` at `a01eb180` (retired 2026-09-18) listed each
   failure mode its assertions guard and the commit that produced it.

**Section banners are `// ── <what the section is> ──`** in a workflow script
(`.claude/workflows/eval-fix.js:12`, `:31`, `:75`, `:223`) and a dashed rule
carrying the same label in a test file (e.g. `.claude/workflows/tests/eval-fix.test.js:32`). They
divide a long file into named parts; they are not a substitute for any of the three forms above.

## File and function budget

A production file is at most 400 counted lines, and a function is at most 50 lines, counted as the definitions below say. Each is a ceiling: a file or a function at the number is within budget, and one line more is over.

- A counted line is one physical line of the file, the count scc reports as `Lines`, which counts code, comment and blank lines alike. It is the same count for all six registered languages, so a reader checks it by counting the lines of the file.
- A function is what rust-code-analysis emits as a function space, and its size is the inclusive span of physical lines from its first line to its last. A lambda or closure counts as part of its enclosing function, as that collector defines it.
- A test file is a file whose path has a folder named `tests/` at any depth, or whose file name ends in `*.test.js`, `*.test.mjs` or `*.test.cjs`; its content never decides. That covers a product's `tests/unit/<module>.test.js` and this instance's `.claude/workflows/tests/`.
- A test file is at most 800 counted lines, counted as a production file's are, and a test file at 800 is within its budget. No line of test code counts toward a production file's size.
- The budget binds every production file of this language in a product KensaiApp manages and in KensaiApp's own tree, its tools, launchers, hooks and scripts. A file of no registered language has no budget: Markdown, YAML, JSON, TOML and a template are not counted.

What a unit and a split are is `developer_standards.md` § *One job, within a budget* and § *Topology and layout*. The `code-quality` step reports these sizes (`quality_gates.md` § *Measured, not gated*). Where the product's `code-quality.json` sets `"size_budget": "fail"`, a production file over its file budget, or a test file over its test file budget, fails the step when the change touched it and left it with no fewer counted lines than at the change's base. A file over its budget that the change did not touch is listed without failing, and so is every file over its budget where the setting is `"report"`. Whatever the setting reads, the size guard, which both of core's commit hooks run, refuses a commit that changes a production file or a test file and leaves it over its budget with no fewer counted lines than at its base. The rule it holds a commit to, and what the base is, are `developer_standards.md` § *One job, within a budget*. A function over its budget fails nothing.
