---
version: "1.6.0"
---

# Rust — testing

Rust's implementation of the layer model in `testing_doctrine.md`: the tool, the file location and
the run command for each layer. The three gates a change must pass are `quality_gates.md`, and none
of the layers below is one of them.

Read `testing_doctrine.md` first. It owns what each layer is, who writes it, and which layers are
optional; this file only says what each one is made of in Rust.

## One runner, and it is Cargo's

Every layer below runs through `cargo test`. Rust ships its test runner with the toolchain, so unlike
the other packets in this family this one picks no framework and adds no dependency for the first
five layers.

## Layers 1–5 — code-time

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 1 — Unit | `cargo test` | `<module>/tests.rs`, a child file beside the module file, declared from it as `#[cfg(test)] mod tests;` | `cargo test --locked --workspace --lib` |
| 2 — Integration | `cargo test` | `tests/<area>.rs` in the library crate | `cargo test --locked -p <library-crate> --test <area>` |
| 3 — Application | `cargo test` | `tests/<use_case>.rs` in the library crate | `cargo test --locked -p <library-crate> --test <use_case>` |
| 4 — UI | none — see below | — | — |
| 5 — End-to-end | `cargo test` driving the built executable | `tests/<flow>.rs` in the binary crate | `cargo test --locked -p <binary-crate> --test <flow>` |

**The crate is what separates layer 5 from the rest, and `layout.md` already drew that line.** Layers
1 to 3 live in the library crate and layer 5 lives in the binary crate, so
`cargo test --locked -p <library-crate>` is the layers-1-to-3 command, and layer 5 has a command of its
own, the binary crate's `--test <flow>`. Layer 1 has the unit command below as well, which runs
that layer alone. Layer 5's own command is how a Rust product satisfies `testing_doctrine.md`'s
"Layer 5 runs separately" — end-to-end tests are "not part of the layers 1–4 suite" — without a
second runner or a naming convention to remember. `cargo test --workspace --locked` runs every layer
at once and is the release-time run rather than the change-time one.

**A product's unit tier is the `<module>/tests.rs` child files of each library crate's
`src/`, and one command runs it alone: `cargo test --locked --workspace --lib`.** It is run from the
product root and names no crate, so it is written as given. `--lib` is "Test the package's library",
and "Passing target selection flags will test only the specified targets"
(https://doc.rust-lang.org/cargo/commands/cargo-test.html), so with `--workspace` the command tests
each member's library and no other target. The logic is in the library because `layout.md` § *Logic
lives in a library crate, and the binary is thin* puts it there and leaves `src/main.rs` the
composition root, so a test written in a binary target is no part of this tier. The command's
contract:

- It exits `0` when every unit test passes.
- It names each unit test it ran, with libtest's own `ok` or `FAILED` mark beside it.
- It exits non-zero when a unit test fails, and names that test with the `FAILED` mark.
- No test in `tests/` and no doc test is run or named.

`--locked` is on every command for the reason `quality_gates.md` § Types — the compiler gives: a run
allowed to re-resolve dependencies is a run against a tree nobody reviewed.

`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event, and its only deadline is the suite's one hang limit* gives a test at layer 2 or 5 no deadline but the suite's one hang limit, set once for the whole suite. `cargo test`, which runs layers 2 and 5, cannot set a hang limit on the stable toolchain, where its `--ensure-time` flag is refused as "only accepted on the nightly compiler with -Z unstable-options" (measured 2026-11-24 with cargo 1.98.0). What stands in for it is the notice of libtest, the test harness `cargo test` runs, which a test still running after 60 seconds prints as "has been running for over 60 seconds" while the test goes on (the same measurement, where a test that slept past that point printed the notice and passed). The notice names the hanging test and stops nothing, so a hang lasts until whatever started `cargo test` stops it.

Tier folders: none of the three tiers follows the folders. Layer 1 sits in the child file `<module>/tests.rs` of a module of a library crate, declared from the module file as `#[cfg(test)] mod tests;`, where the unit command `cargo test --locked --workspace --lib` runs it, because a child module reaches the private items of its parent and a unit test needs no more than that (https://doc.rust-lang.org/book/ch11-03-test-organization.html), and because a file apart from the module's own keeps test lines out of the production file's budget (`conventions.md` § *File and function budget*). Layer 2 sits in `tests/<area>.rs` in the library crate, and layer 5 in `tests/<flow>.rs` in the binary crate, because files in subdirectories of `tests/` "don't get compiled as separate crates" (same page), so a `tests/integration/` or `tests/e2e/` folder would hold no test crate. The crate, not a folder, is what separates layer 5 from layer 2, as "The crate is what separates layer 5 from the rest" says above.

## The rules that make that table work

- **Layer 1 lives in a child file beside the module and may reach private items.** The module file
  `src/error.rs` declares `#[cfg(test)] mod tests;`, and Rust reads the body from `src/error/tests.rs`,
  the non-`mod.rs` spelling `layout.md` § *Where a new module file goes* fixes. The tests reach the
  module's private items as a child module: unit tests "can test private interfaces", and the
  `#[cfg(test)]` annotation "tells Rust to compile and run the test code only when you run
  `cargo test`, not when you run `cargo build`"
  (https://doc.rust-lang.org/book/ch11-03-test-organization.html). So a layer-1 test costs nothing in
  the shipped artifact: "the tests are not included" (same page).
- **Layers 2, 3 and 5 live in `tests/` and see only the public interface.** Integration tests are
  "entirely external to your library and use your code in the same way any other external code
  would, using only the public interface"; they sit in "a _tests_ directory at the top level of the
  project directory, next to _src_"; and "Each file in the _tests_ directory is compiled as an
  individual crate" with no `#[cfg(test)]` needed (same page). One file per area or flow is therefore
  not a filing convention — it is what `--test <name>` addresses.
- **Helpers shared between those files go in `tests/common/mod.rs`.** Files in subdirectories of
  `tests/` "don't get compiled as separate crates or have sections in the test output — they can be
  used as modules by other integration test files" (same page). A helper written as
  `tests/common.rs` instead becomes a test crate of its own that reports zero tests every run.
- **Layer 3 and layer 5 differ by the door, and in Rust the door is visible in the code.**
  `testing_doctrine.md` fixes the distinction — layer 3 "calls the use case in-process, bypassing the
  entry point", layer 5 "enters *outside* it, through the real entry point". A layer-3 file `use`s
  the library crate; a layer-5 file starts the built binary as a subprocess. Cargo hands it the path:
  `CARGO_BIN_EXE_<name>` is "The absolute path to a binary target's executable… only set when
  building an integration test or benchmark", it "may be used with the `env` macro to find the
  executable to run for testing purposes", and "Binaries are automatically built when the test is
  built" (https://doc.rust-lang.org/cargo/reference/environment-variables.html). Hard-coding
  `target/debug/<name>` instead breaks under `--release` and under a workspace's shared output
  directory.
- **Layers 2, 3 and 5 all rest on `layout.md`'s library-first rule.** A binary-only crate cannot be
  reached from `tests/` at all — "we can't create integration tests in the _tests_ directory and
  bring functions defined in the _src/main.rs_ file into scope with a `use` statement"
  (https://doc.rust-lang.org/book/ch11-03-test-organization.html) — so a product that keeps its logic
  in `main.rs` has no layers above unit tests, whatever it writes in its records.
- **Layer 4 has no Rust tool here, and that is `testing_doctrine.md`'s own answer rather than a
  gap.** That file states "Layer 4 is optional, and inapplicable without a UI. A CLI or a library has
  no components", and a Rust crate in this house is one of those two — the one Rust product in this
  galaxy renders nothing in Rust, its renderer being a separate TypeScript unit
  (its `docs/adr/0009-physical-module-set.md` § Decision, where that renderer "is the only unit
  that… renders anything"). A Rust product that does render components records its layer-4 tooling in
  its own `docs/nfdr.md` § 9, and the doctrine's exemption rule is what governs the omission
  otherwise.
- **What is mocked is `testing_doctrine.md`'s table, and the seam is a trait.** The subject stays
  real; the collaborator arrives through the trait `conventions.md` requires, and the test hands it a
  struct implementing that trait. That struct is `mockall`'s checked mock (`testing_doctrine.md` §
  Below end-to-end, a test's double is the language's checked library mock). `#[automock]` on the
  port trait generates `Mock<Trait>`, a struct implementing the trait, and the compile refuses a
  call to a method the trait lacks and a call with an argument the method does not take (measured
  2026-11-18 with `mockall` 0.15.0, under `cargo test`). `std` has no mock, so the packet names a
  crate rather than leaving each product to write every double by hand. The attribute sits on the
  port trait itself, under the condition the `fakes` module below uses,
  `#[cfg_attr(any(test, feature = "testing"), mockall::automock)]`, so the module's own unit tests
  and the `tests/` files reach `Mock<Trait>` while a release build carries neither the mock nor the
  crate. `mockall` is therefore an optional dependency of the library crate, enabled by its
  `testing` feature, and not a dev-dependency, because the attribute sits in the library's own
  code. A test imports the mock from the crate as it imports the trait: for a port trait named
  `Files`, `use <crate>::MockFiles;`. A test states what each call must receive and what it returns
  through the mock's `expect_<method>()`, and the mock fails the test on a call no expectation
  matches. The doctrine's own words for what this is protecting: "A test hands
  the unit a fake through the same door production wires the real one through", and "Where the
  subject offers no door to hand a fake through, the defect is the subject's shape and not the
  test's" (`testing_doctrine.md` § Layers 1–5 — Code-Time (TDD)). **The reason to expect this rule to
  cost less in Rust than elsewhere** is that a unit constructing its own collaborator leaves a test no
  door at all, so the shape the doctrine calls a defect shows up as a test that cannot be written
  rather than as a test that quietly patches its subject.
- **A fake is verified by a contract suite, by `testing_doctrine.md` § A fake is verified against its port's contract.** In Rust the hand-written fakes the doctrine allows
  live in the library crate as `#[cfg(any(test, feature = "testing"))] pub mod fakes`, and the crate
  names itself under `[dev-dependencies]` with `features = ["testing"]`, so the module's own unit
  tests and the `tests/` files both reach them while a release build carries none, since `testing`
  is in no default feature (measured 2026-11-04 on edition 2021: a unit test and a `tests/` file
  both reached the fake, and `cargo build --release` compiled without it). The suite is a generic
  function over the port's trait — for a port trait named, say, `Files`, `fn files_contract<F:
  Files>(make: impl Fn() -> F)` — whose body asserts the port's behaviour. It lives in a layer-2
  file, `tests/<area>.rs`, and is called there from two `#[test]` functions: one with the real
  adapter, in a directory the test makes under `std::env::temp_dir()`, and one with the fake. **Rust
  has no unit-tier sandbox:** nothing refuses a real resource in a unit test while it runs, so the
  seam and review hold the rule.
  Can Rust's own tooling make a unit-tier guard, one that refuses a real resource in a unit test while it runs? The answer is no. Neither `cargo test` nor the standard library has a hook that refuses a real process, a network connection, a file or the clock while a test runs, and `cargo test -- --help` lists no such option (read 2026-11-24 on cargo 1.98.0). Unit tests run as threads of one test process, since tests "run in parallel using threads" (https://doc.rust-lang.org/book/ch11-02-running-tests.html), so only an operating-system sandbox around the whole run could refuse a real resource, and such a sandbox is the operating system's tooling, not Rust's.

## Doc tests sit outside the seven layers

`cargo test` also compiles and runs the examples in `///` comments — "Running `cargo test` will run
the code examples in your documentation as tests!", reported under a `Doc-tests` heading
(https://doc.rust-lang.org/book/ch14-02-publishing-to-crates-io.html).

These are not a layer and they do not substitute for one. They exist to keep a public item's stated
contract honest, which is why `conventions.md` requires the example on the item rather than requiring
the test here. A doc test that grows assertions about behaviour has become a layer-1 test written in
the wrong place, and it moves into the module's `<module>/tests.rs`. The unit command above runs no doc
test.

## Layers 6–7 — acceptance-time

Owned by the QA role and written before code, per `testing_doctrine.md`: layer 7 after the spec, before the design, and layer 6 from the design. That file also says where a project with no active QA role records that.

**Layer 6 runs on `cargo test`, in `tests/architecture.rs`:**

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 6 — Architecture | `cargo test` | `tests/architecture.rs` in the crate whose structure is under test | `cargo test --locked -p <crate> --test architecture` |

The reasoning is the one the TypeScript packet reached on 2026-08-30 and states in
`languages/typescript/testing.md` § Layers 6–7 — acceptance-time: **what** a layer-6 rule says is the
product's and varies, **what runs** the rule is the language's and does not. A layer-6 rule is an
assertion over module structure, `cargo test` runs an assertion, and no second dependency is needed
to get one.

Two Rust facts change what a layer-6 rule has to cover, and both reduce it:

- **A forbidden edge between two crates is already a build failure.** The one Rust product in this
  galaxy reasons from exactly that property — "a forbidden import across a crate boundary is a build
  failure, not a convention" (its `docs/adr/0009-physical-module-set.md` § Consequences) — so a
  layer-6 rule that restates a crate boundary is testing the compiler. The rules worth writing are
  the ones *inside* a crate, between modules, where nothing enforces them.
- **The dependency graph is reportable without a test.** `cargo tree` prints it, and the same product
  uses it as a check that a build-time crate never became a shipped dependency (its `docs/nfdr.md`
  § 1.2, QC-14). A rule a command already answers is stated with that command rather than
  reimplemented as an assertion.

**Layer 7 runs through layer 5's mechanism** — a specification-level scenario enters the product
through its real entry point, which is the built executable a layer-5 test already drives, so the
layer needs no second runner.

**Where the rule itself lives.** The content of a layer-6 or layer-7 rule is the product's, in its
own `docs/nfdr.md`, and the entry there names the layer in its `verified by:` tail. This file says
only what runs it.

## The cycle rule (layer 6)

The modules inside one unit form no import cycle (`arch_defaults.md` § *The modules inside one unit form no import cycle*). The required architecture test checks the rule for every unit of two or more modules (`testing_doctrine.md` § *The required architecture test*). In Rust the rule's words mean what follows.

- **A unit** is a crate: one library or binary target of a Cargo package.
- **A module** is every module the crate's module tree declares, the crate root included. A `#[cfg(test)]` module, and the file it declares, is not a module for this rule.
- **One import edge** is a `use`, or a path through `crate::`, `super::` or `self::`, that names an item of another module of the crate.
- **A unit's public items** are every item a path from the crate root reaches through `pub` alone.
- **The cycle command is `cargo modules dependencies --lib --acyclic -p <crate>`**, with `--bin <name>` in place of `--lib` for a binary crate. It returns an error naming each cycle it finds. `cargo-modules` is installed at the version the product pins for it.
- **It runs within the `Test command:`** through `tests/architecture.rs`, which runs the command as a child process and fails on its error.

**cargo-modules is the required tool for the cycle rule, not one standing option among others.**
