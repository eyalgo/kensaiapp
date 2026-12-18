---
version: "2.1.0"
---

# JavaScript — testing

This language's implementation of `testing_doctrine.md` — the tool, the file location and the run
command for each layer. What counts as a passing suite is `quality_gates.md` § The two gates; this
file does not set a bar.

## The tool

`node:test` with `node:assert/strict`, both from Node's standard library, both imported with the
`node:` prefix. `node:test` is "Stability: 2 - Stable" and has been since v20.0.0
(`https://nodejs.org/api/test.html`). No test framework is installed and none is needed —
`toolchain.md` § Dependencies.

## Layers 1–5

This table is for a product's JavaScript, and every path in it is relative to the product root.

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 1 — Unit | `node:test` | `tests/unit/<module>.test.js` | `node --test 'tests/unit/*.test.js'` |
| 2 — Integration | `node:test` + the real adapter | `tests/integration/<module>.test.js` | `node --test 'tests/unit/*.test.js' 'tests/integration/*.test.js' 'tests/application/*.test.js'` |
| 3 — Application | `node:test` | `tests/application/<use-case>.test.js` | `node --test 'tests/unit/*.test.js' 'tests/integration/*.test.js' 'tests/application/*.test.js'` |
| 4 — UI | none standing — see below | — | — |
| 5 — End-to-End | `node:test` | `tests/e2e/<flow>.test.js` | `node --test 'tests/e2e/*.test.js'` |

Each glob is quoted so the shell hands it to Node unexpanded
(`https://nodejs.org/api/test.html`). A product has two commands for layers 1–3, both run from the
product root. The **unit command** is `node --test 'tests/unit/*.test.js'`, which runs layer 1 alone.
The **layers-1–3 command** is
`node --test 'tests/unit/*.test.js' 'tests/integration/*.test.js' 'tests/application/*.test.js'`,
which runs the tests of layers 1, 2 and 3, none of layer 5's, and exits non-zero when any of them
fails. Layer 5 runs separately, per `testing_doctrine.md` § Layers 1–5 ("Layer 5 runs separately").
A test sits directly in its layer's folder: a file in a subfolder of it is not run.

The unit command exits 0 when every test in `tests/unit/` passes, and exits non-zero when any of them
fails. Its output names each test it ran by the test's name, with the runner's own pass or fail mark
beside it. A test outside `tests/unit/` is neither run nor named.

This instance's JavaScript tests live in `.claude/workflows/tests/` (`layout.md` § The tree), and this
instance's suite command is `node --test '.claude/workflows/tests/*.test.js'`, which reported
`tests 140 · pass 140 · fail 0` on 2026-08-21 under Node `v26.0.0`.

**Layer 4 has no standing JavaScript tool here, because component testing needs a DOM and Node does
not provide one.** Every tool that supplies one is an installed package, which makes the choice a
product decision under `toolchain.md` § Adding one — so a JavaScript product with a UI records its
component-test tool in its own `docs/nfdr.md` § 9, and a product without a UI omits the layer with
rationale there, per `testing_doctrine.md`.

Coverage is available in the runtime through `--experimental-test-coverage` (`node --help`,
2026-08-21). No threshold is set — `quality_gates.md` § The two gates.

`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event, and its only deadline is the suite's one hang limit* gives a test at layer 2 or 5 no deadline but the suite's one hang limit, set once for the whole suite. For `node:test`, which runs layers 2 and 5, the hang limit is the `--test-timeout=<milliseconds>` flag, passed to `node --test` on the run command (https://nodejs.org/api/cli.html#--test-timeout). The flag ships with Node, so no package is needed for it, and it was "Added in: v21.2.0, v20.11.0" (same page). Without the flag, a test has no limit (same page). Measured 2026-11-24 on Node v26.10.0, a test that waited longer than the flag allowed was cancelled and reported as timed out.

Tier folders: in a product's JavaScript all three tiers follow the folders, with layer 1 in a folder of its own, `tests/unit/`, layer 2 in `tests/integration/` and layer 5 in `tests/e2e/`, the places the table above gives them.

## Layers 6–7

QA-role-owned, per `testing_doctrine.md` § Layers 6–7 — a division this file leaves as it found it.

No layer-6 or layer-7 JavaScript file exists in the repo, so the tool below is reasoning rather than
observation: **both layers are written as `node:test` cases too**, because an ArchUnit-style rule is
an assertion over module structure and a layer-7 scenario is an assertion over behaviour, and neither
needs anything `node:assert/strict` lacks. The reason to name a tool at all rather than leave the
entry open is that the alternative — an installed BDD framework — is a dependency, and
`toolchain.md` § Adding one makes that a product's decision, not this packet's.

**That reasoning is the family's answer for layer 6, settled 2026-08-30.** All four packets now name a
layer-6 tool, and each names the one its other layers already install — this one, `pytest` for Python,
Vitest for TypeScript, and for shell a pytest walking every file on disk. TypeScript held the opposite
position until that date, on the grounds that a rule's boundaries are the product's design rather than
the language's; the grounds are true and the conclusion was not, because what the rule *says* is the
product's and what *runs* it is the language's. That answer does not cover the cycle rule, whose tool is madge (§ *The cycle rule (layer 6)*).

**Where the rule itself lives.** The *content* of a layer-6 rule — which module may import which — is
the product's, in `docs/nfdr.md` § 1.2, and the entry there names this layer in its `verified by:`
tail. This packet says only what runs it.

## Writing a test

- **A test name is a sentence stating the behaviour**, not a label for the function under test:
  `test('the surfaced check runs only after entries is known, not before', …)`, from this instance's
  own `.claude/workflows/tests/eval-fix.test.js:34`.
- **A test file opens with a `//` header block** saying what it covers, which failure modes it guards,
  and the command that runs it — in this instance,
  `// Run: node --test .claude/workflows/tests/eval-fix.test.js` closes both (`conventions.md`
  § Comments, form 3).
- **Assertions come from `node:assert/strict`**, so `assert.equal` is `===` without the caller having
  to remember to reach for `strictEqual`.
- **JavaScript has no mock library in the sense of `testing_doctrine.md` § Below end-to-end, a test's double is the language's checked library mock, so a unit test hands the function a hand-written fake through the parameter production passes the real collaborator through.** A JavaScript function accepts a call with more arguments than it declares. Neither mock measured refuses such a call either: measured 2026-11-18, `node:test`'s `mock.fn`, on Node v26.10.0, and sinon 22.1.0's `createStubInstance` each accepted a call with an argument the interface lacks, so neither is a checked form. The hand-written fake is the case the doctrine allows where a language has no mock library. The fake is a plain object or function made by a factory written once in `tests/fakes/` (`testing_doctrine.md` § A fake is verified against its port's contract), and it records what it received so the test can assert on it. A test never replaces a module the subject imports, because that edits the subject rather than mocking it: "Reach a collaborator through a seam; never patch the subject" (`testing_doctrine.md` § Layers 1–5 — Code-Time (TDD)). What a unit test may touch is `testing_doctrine.md` § A unit test hands its unit fakes and touches nothing real, and this file restates none of it. This idiom is the packet author's call, 2026-11-04.
- **A fake is verified by a contract suite, by `testing_doctrine.md` § A fake is verified against its port's contract.** In JavaScript the hand-written fakes the doctrine allows live in a test-support folder, `tests/fakes/`, each as a factory that returns a fresh recording object, so each test makes and seeds its own. The suite is a function that takes a factory and declares the port's tests with `node:test`'s `test`, exported beside the fake and called from a layer-2 test file twice: once with a factory for the real adapter, writing only inside a temporary directory the test makes, and once with the fake's. **JavaScript has no unit-tier sandbox:** nothing refuses a real resource in a unit test while it runs, so the seam and review hold the rule.
  Can JavaScript's own tooling make a unit-tier guard, one that refuses a real resource in a unit test while it runs? The answer is yes. Node's permission model, `node --permission` with `--allow-fs-read` and an `--allow-fs-write` that names only the test's temporary folder, refuses a real process, a network connection and a file written outside the allowed paths, each with `ERR_ACCESS_DENIED` (https://nodejs.org/api/permissions.html). The permission model cannot refuse a read of the clock or a timer wait (measured 2026-11-24 on Node v26.10.0). Under the default isolation of `node --test`, one process per test file, the permission model refuses the runner its own child process, so the measured run used `--test-isolation=none` (the same measurement).

## Testing a file that is not an importable module

A Claude Code Workflow script cannot be imported: it has top-level `return` and it reads `agent`,
`log`, `phase` and `args` as globals its runner injects. Two techniques exist here, and one is
better.

**Preferred — compile the real bytes and run them.** Read the file, strip the one `export` keyword,
and compile the remainder as an `AsyncFunction` body with the injected globals supplied as stubs.
This instance's `.claude/workflows/tests/run-skill-evals.test.js` and
`.claude/workflows/tests/eval-fix.test.js` show it: each compiles its workflow with the
`AsyncFunction` constructor and runs it against this instance's recording runtime in
`.claude/workflows/tests/fakes/workflow-runtime.js`.
The reason to prefer it: executing the real driver loop proves its paths against the
actual code that ships, rather than against a regex's idea of it.

**Fallback — pin the real source text** with `indexOf` and regex over the file's own bytes, used by
both test files that remain in this instance (its `.claude/workflows/tests/run-skill-evals.test.js:283`,
`:299` regex-match `export const meta` and do not execute it). Its limit was stated, verbatim, in the
header of this instance's `.claude/workflows/tests/ad-hoc-flow.test.js:8-9` at `a01eb180`, retired
2026-09-18: "a source-text test pins a line against deletion and reordering; it cannot prove the
wiring runs".

Reach for the fallback only where the file cannot be compiled at all.

**Neither technique may test a copy of the logic.** Both read the real on-disk file, and
`ad-hoc-flow.test.js:7-8` at `a01eb180` states why: "a standalone copy of the predicates would be a copy the
workflow never executes."

## The cycle rule (layer 6)

The modules inside one unit form no import cycle (`arch_defaults.md` § *The modules inside one unit form no import cycle*). The required architecture test checks the rule for every unit of two or more modules (`testing_doctrine.md` § *The required architecture test*). In JavaScript the rule's words mean what follows.

- **A unit** is an npm package: the folder holding `package.json`, with every file below it that no deeper `package.json` holds. A file under no `package.json` belongs to the unit of the folder that holds it.
- **A module** is a production file with a `.js`, `.mjs` or `.cjs` extension that another file can import. A Workflow script is not a module, because its runner executes it and nothing imports it (§ *Testing a file that is not an importable module*). A test file is not a module, and its imports are no edges.
- **One import edge** is an `import`, an `export … from`, a literal `import()` or a literal `require()` that names another module of the unit.
- **A unit's public items** are the names the package's entry exports. The entry is the module that `package.json`'s `exports` names, else the one its `main` names, else `index.js`.
- **The cycle command is madge**, `madge --circular --extensions js,mjs,cjs <unit>`. It exits `1` and prints each cycle when one exists. madge is pinned in the product's dev dependencies.
- **It runs within the `Test command:`** as a layer-6 `node:test` case, which runs madge as a child process and fails on that exit.

**madge is the required tool for the cycle rule, not one standing option among others.** A product whose `docs/nfdr.md` § 9 already names dependency-cruiser holds the rule as dependency-cruiser's `no-circular` rule instead.
