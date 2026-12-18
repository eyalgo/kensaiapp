---
version: "2.6.0"
---

# TypeScript — testing

TypeScript's implementation of the layer model in `testing_doctrine.md`: the tool, the file location
and the run command for each layer. The three gates a change must pass are `quality_gates.md`, and
none of the layers below is one of them.

Read `testing_doctrine.md` first. It owns what each layer is, who writes it, and which layers are
optional; this file only says what each one is made of in TypeScript.

## Layers 1–5 — code-time

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 1 — Unit | Vitest | `tests/unit/<module>.test.ts` | `pnpm exec vitest run --reporter=verbose tests/unit/` |
| 2 — Integration | Vitest | `tests/integration/<module>.test.ts` | `pnpm exec vitest run` |
| 3 — Application | Vitest | `tests/application/<use-case>.test.ts` | `pnpm exec vitest run` |
| 4 — UI | Vitest Browser Mode | `tests/ui/<component>.test.ts` | `pnpm exec vitest run` |
| 5 — End-to-end | Playwright | `tests/e2e/<flow>.spec.ts` | `pnpm exec playwright test` |

Layers 1–4 share one run, `pnpm exec vitest run`, the layers-1–4 command, and layer 1 also has the
unit command of its own, below. Layer 5 runs separately, which is `testing_doctrine.md`'s own rule
rather than a TypeScript one.

**A product's unit tier is the files in `tests/unit/`, and one command runs it alone:
`pnpm exec vitest run --reporter=verbose tests/unit/`.** The positional `tests/unit/` filters the run
to the test files under that folder, so no browser is started and none needs to be installed.
`--reporter=verbose` is there because, with no terminal attached, Vitest's default reporter prints
counts only and names no passing test (measured 2026-12-02 with Vitest 4.1.12 on a placed frame).
The command runs only from the product root, because `pnpm exec` resolves Vitest through the
`package.json` of the folder it runs in, and from a folder above the product that holds none, the
command with its path prefixed exits with `ERR_PNPM_RECURSIVE_EXEC_NO_PACKAGE` (measured 2026-12-02
with pnpm 11.25.0). The command's contract:

- It exits `0` when every unit test passes.
- It names each unit test it ran, with Vitest's own pass or fail mark beside it.
- It exits non-zero when a unit test fails, and names that test with the fail mark.
- No test outside `tests/unit/` is run or named: none of layers 2, 3 and 6, none of layer 4 in
  `tests/ui/`, and none of layer 5's `*.spec.ts`.

**Vitest for layers 1–4, Playwright for layer 5 — the packet author's call, 2026-08-21.** No
TypeScript test file exists in the galaxy to read the choice off, so it rests on two vendor facts
rather than an observation: Vitest is "a next generation testing framework powered by Vite"
(https://vitest.dev/guide/) and reads the product's own `vite.config.ts` with no second build
configuration (below), and Playwright is the provider Vitest Browser Mode itself names for layer 4
(https://vitest.dev/guide/browser/), so layer 5 reuses that same browser stack rather than installing
a second one.

`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event, and its only deadline is the suite's one hang limit* gives a test at layer 2 or 5 no deadline but the suite's one hang limit, set once for the whole suite. Layers 2 and 5 run on two runners here, and each runner's suite sets its own hang limit. For Vitest, which runs layer 2, the hang limit is the `testTimeout` setting in the `test` block of the Vitest config, which is the product's `vite.config.ts` or a `vitest.config.ts`, or `--testTimeout` passed on the command, and the setting ships with Vitest (https://vitest.dev/config/testtimeout). For Playwright, which runs layer 5, the hang limit is the `timeout` setting in `playwright.config.ts`, or `--timeout` passed on the command, and the setting ships with Playwright (https://playwright.dev/docs/test-timeouts). Each runner applies a default limit of its own when the product sets none (the same two pages).

Tier folders: all three tiers follow the folders, with layer 1 in `tests/unit/`, layer 2 in `tests/integration/` and layer 5 in `tests/e2e/`, whose files are named `<flow>.spec.ts`, the places the table above gives them. The unit command `pnpm exec vitest run --reporter=verbose tests/unit/` runs `tests/unit/` alone.

## The rules that make that table work

- **A Vitest file is named `<subject>.test.ts`.** Vitest's default is that "tests must contain
  `.test.` or `.spec.` in their file name" (https://vitest.dev/guide/), and this packet uses
  `.test.` for layers 1–4 so that `.spec.ts` is unambiguously a Playwright file. The two runners
  then never collect each other's tests, without either one needing a custom glob.
- **A test file mirrors the production module it covers**, which is `testing_doctrine.md`'s rule;
  `src/file-tree.ts` is covered by `tests/unit/file-tree.test.ts`, keeping `layout.md`'s
  `kebab-case` filenames.
- **Vitest reads the product's own `vite.config.ts`.** Vitest is "a next generation testing
  framework powered by Vite" and reads that config by default (https://vitest.dev/guide/), so the
  aliases, plugins and transforms under test are the ones the build uses. A separate `vitest.config.ts`
  is added only for settings that are genuinely about the test run — including `test.projects`, which
  is what lets layers 1–3 run in Node while layer 4 runs in the browser, since "if you need to run
  some tests using Node-based runner, you can define a `projects` option with separate configurations
  for different testing strategies" (https://vitest.dev/guide/browser/).
- **Layer 4 runs in a real browser, not a simulated DOM.** Vitest Browser Mode runs "tests in the
  browser natively, providing access to browser globals like window and document", and its Playwright
  provider is the one to use because "it supports parallel execution"
  (https://vitest.dev/guide/browser/). "Vitest always requires a provider to be defined"
  (https://vitest.dev/guide/browser/), and that provider is `@vitest/browser-playwright`, a dev
  dependency of every TypeScript product here. The reason this packet requires it rather than jsdom: the
  products render with Lit or direct DOM (a product's `docs/product_request.md` § 6), so a component test
  is a test of custom elements, shadow roots and layout — the parts a simulated DOM reimplements
  approximately, which makes a pass on jsdom evidence about jsdom.
- **Layer 4 follows `testing_doctrine.md`'s own exemption rule** — "A product with a UI does not get
  the exemption." Whether a given TypeScript product has a UI is that product's own fact, not this
  packet's to settle; a product without one records the exemption in its own `docs/nfdr.md` § 9, per
  `languages/README.md` § Precedence.
- **Layer 5 is Playwright, and it drives the built output rather than the dev server.** Playwright
  is already in the product as the Browser Mode provider layer 4 uses
  (https://vitest.dev/guide/browser/), so layers 4 and 5 share one browser stack and one set of
  browser downloads instead of two. Pointing it at the dev server would undo that: the dev server
  transforms on demand and serves modules the build would have bundled differently, so a pass
  against it is not a statement about what ships.
- **What is mocked is decided by `testing_doctrine.md`'s table**, not by what is convenient to stub in TypeScript. The subject stays real. A unit test hands it a double through the parameter `conventions.md` requires. The double is Vitest's checked mock (`testing_doctrine.md` § Below end-to-end, a test's double is the language's checked library mock), and a test imports it with `import { vi } from 'vitest'`. Its checked form is an object whose every member is a `vi.fn` typed from the port, `vi.fn<Port['member']>()`, checked against the port with `satisfies Port`. The refusal is made by the packet's type gate, `pnpm exec tsc --noEmit`, whose `include` holds `tests` (`quality_gates.md` § *`tsconfig.json` — the compiler options the type gate reads*). It refuses an object missing a member of the port, a member the port lacks, a call to a method the port lacks, and a call with an argument the member does not take. Measured 2026-11-18 with Vitest 5.1.1 and TypeScript 7.0.2: the type gate refused a call to a method the port lacks and a call with an argument it lacks. Vitest runs a test without type-checking it, so a test that passes under Vitest alone has not been checked against the port. The test asserts on what each member received through its `mock.calls`. A class in `tests/fakes/` is the double only where the doctrine allows a hand-written fake. A test never replaces a module the subject imports with `vi.mock`, because that edits the subject rather than mocking it: "Reach a collaborator through a seam; never patch the subject" (`testing_doctrine.md` § Layers 1–5 — Code-Time (TDD)). What a unit test may touch is `testing_doctrine.md` § A unit test hands its unit fakes and touches nothing real, and this file restates none of it. This idiom is the packet author's call, 2026-11-04.
- **A fake is verified by a contract suite, by `testing_doctrine.md` § A fake is verified against its port's contract.** In TypeScript the hand-written fakes the doctrine allows live in a test-support folder, `tests/fakes/`, each as a class that `implements` the port's interface, so each test constructs and seeds its own instance; a port that is a function type is faked by a factory that returns a recording function. A method's parameters are checked bivariantly, so a port declares its members as function-typed properties, which `strictFunctionTypes` checks strictly, to have the compiler refuse a fake that widens one. The suite is a function typed on the port's interface that takes a factory and declares the port's tests with Vitest's `describe` and `it`, called from a layer-2 test file twice: once with a factory for the real adapter, writing only inside a temporary directory the test makes, and once with the fake's. **TypeScript has no unit-tier sandbox:** nothing refuses a real resource in a unit test while it runs, so the seam and review hold the rule.
  Can TypeScript's own tooling make a unit-tier guard, one that refuses a real resource in a unit test while it runs? The answer is yes. Vitest runs the tests in Node worker processes, and its `execArgv` setting passes `--permission`, with `--allow-fs-read`, to them, so Node refuses a real process, a network connection and a file written outside the allowed paths (https://nodejs.org/api/permissions.html). Node's permission model cannot refuse a read of the clock (measured 2026-11-24 with Vitest 5.1.1 on Node v26.10.0, `test.execArgv: ['--permission', '--allow-fs-read=*']`, where each of the three was refused with `ERR_ACCESS_DENIED` and `Date.now()` went through). Layers 1–4 share one run, the layers-1–4 command `pnpm exec vitest run`, so the setting binds every test in that run. The unit command is a `vitest run` of the same config, filtered to `tests/unit/`, so it follows from the shared config that a test the setting binds in the layers-1–4 run is bound the same way in the unit command's run.

## Layers 6–7 — acceptance-time

Owned by the QA role and written before code, per `testing_doctrine.md`: layer 7 after the spec, before the design, and layer 6 from the design. That file also says where a project with no active QA role records that.

**Layer 7 runs through the layer-5 tooling in the table above.** A specification-level scenario
enters the product through its real entry point, which is what Playwright already drives, so the
layer needs no second runner.

**Layer 6 runs on Vitest**, the same runner layers 1–4 already use:

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 6 — Architecture | Vitest | `tests/architecture/<property>.test.ts` | `pnpm exec vitest run` |

**Reversed on 2026-08-30, and the reason the earlier position was wrong is worth keeping.** This
packet said until then that there was no standing TypeScript tool because *"the boundaries it enforces
are drawn by a product's own design rather than by the language — so there is no single TypeScript
answer to pick."* Both halves of that are true and the conclusion does not follow: **what the rule
says** is the product's and varies, **what runs the rule** is the language's and does not. A layer-6
rule is an assertion over module structure — it reads the tree and fails with the site it found — and
Vitest runs an assertion. The JavaScript packet reached the right answer from the same premise, so the
family disagreed with itself on a question only one of them had finished.

No second dependency: layers 1–4 already install Vitest, and naming a dedicated architecture library
here would push a toolchain decision into every TypeScript product, which `toolchain.md` § *Adding one*
makes the product's call. A product that wants one anyway — dependency-cruiser and ts-arch are the
standing options — records it in `docs/nfdr.md` § 9. That reasoning does not cover the cycle rule, whose tool is madge (§ *The cycle rule (layer 6)*).

**Where the rule itself lives.** The *content* of a layer-6 rule is the product's, in
`docs/nfdr.md` § 1.2, and the entry there names this layer in its `verified by:` tail. This table says
only what runs it.

## The cycle rule (layer 6)

The modules inside one unit form no import cycle (`arch_defaults.md` § *The modules inside one unit form no import cycle*). The required architecture test checks the rule for every unit of two or more modules (`testing_doctrine.md` § *The required architecture test*). In TypeScript the rule's words mean what `../javascript/testing.md` § *The cycle rule (layer 6)* states for JavaScript, with the differences below.

- **A module** is a production file with a `.ts`, `.tsx`, `.mts` or `.cts` extension that another file can import. A declaration file (`.d.ts`, `.d.mts`, `.d.cts`) is not a module, because it describes code that lives elsewhere and emits none.
- **One import edge** includes an `import type`.
- **A unit's entry** is `index.ts` where `package.json` names none.
- **The cycle command** is `madge --circular --extensions ts,tsx,mts,cts --ts-config tsconfig.json <unit>`.
- **It runs within the `Test command:`** as a layer-6 Vitest case, which runs madge as a child process and fails on its exit of `1`.

**madge is the required tool for the cycle rule, not one standing option among others.** A product whose `docs/nfdr.md` § 9 already names dependency-cruiser holds the rule as dependency-cruiser's `no-circular` rule instead.
