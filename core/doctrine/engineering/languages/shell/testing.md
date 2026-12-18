---
version: "2.0.4"
---

# Shell — testing

This is the implementation of the layer model in `testing_doctrine.md` for **this host's own shell**
(`core/launchers/` and `core/tools/`) — the tool, where a test file goes, and the run command per
layer — and, in its last section, for **a product's shell**. The pass/fail bar for the suite as a gate
is `quality_gates.md`'s, per `languages/README.md` § The seven concerns.

Every measurement below was taken on 2026-08-23, except two restated on 2026-10-03 after the SDD
runner's launcher and its suite were removed, and the count of tracked bash files, restated on
2026-10-26 when the git hook shims and the hook runner gained suites — each says so where it stands.

## On this host the tool is pytest, and the tests are written in Python

**On this host no shell test framework is used, and none is installed.** `git ls-files '*.bats'` returns nothing,
and neither `bats` nor `shunit` appears anywhere in the tree. A shell file here is tested by a Python
suite that runs the real script as a subprocess.

**All twenty-three tracked bash files carry a suite (2026-10-26, over
`git ls-files '*.sh' 'core/githooks/*'`).** The twelve launchers each carry one flat beside them
(`core/launchers/<identity>/test_<identity>.py`, the hyphens of the identity written as underscores,
and `_launcher` appended in three cases). The nine bash files under `core/tools/` each carry one there
(`test_detach_watcher.py`, `test_detach_process_watcher.py`, `test_detached_run.py`,
`test_run_telemetry.py`, `test_pin_run.py`, `test_launch_audit.py`, `test_launch_apply_packet.py`,
`test_launch_fix_author.py`, `test_locked_python.py`). The git hook shims share one,
`core/tools/tests/e2e/test_githooks.py`.

**The git hook shims are tested as git runs them.** `core/tools/tests/e2e/test_githooks.py` commits in a
scratch repository with no `pyproject.toml` whose `core.hooksPath` is the host's `core/githooks`,
with a `python3` that only exits 1 first on `PATH`. A well-formed commit lands, and a commit the
checkers refuse is refused with the checker's own message, not the stub's exit. Its merge cases run
`core/tools/kensai/entrypoints/commit_builder/commit_builder.py merge` through the real shims, with and without `--bump`, or git's own
`git merge --no-ff` where a case reads what a refused merge leaves behind, and a merge the queue's
checker refuses leaves `main` where it was. That covers each shim's self-location,
`core="$(cd "$(dirname "$0")/.." && pwd)"`, its run through `core/tools/locked_python.sh` (an
`exec` in `commit-msg`; in `pre-commit` and `pre-merge-commit`, one line for each checker and no
`exec`), and that no shim reaches the machine's `python3`. The Python checkers the shims run
keep their own suites (`core/tools/tests/integration/test_verify_commit_msg.py`,
`core/tools/test_written_forward.py`), and `.claude/tests/test_resolve_core_githooks.py` still tests
the wiring of `core.hooksPath` against stub hook files.

**Where the file goes is `python/layout.md` § *Two trees*'s**, because every suite here is a Python
file. **What it is called is `kensaiapp_structure.md`'s**: § Owner-run launcher folder fixes the
name, and states the reason the generic name is banned — "pytest
imports test modules by basename, so a second `test_launcher.py` anywhere under `core/launchers/`
aborts the whole run with `import file mismatch` before a single test executes".

## The run command

| Scope | Command |
|---|---|
| One file's suite | `uv run --locked pytest core/launchers/<identity>/test_<identity>.py -q` |
| Every shell suite | `uv run --locked pytest core/launchers/ core/tools/ -q` |

Measured on 2026-10-03, the suites covering shell — the thirteen launcher suites plus
`test_detach_watcher.py`, `test_launch_audit.py`, `test_launch_apply_packet.py`,
`test_launch_fix_author.py`, `test_keep_awake_binding.py` and `test_agent_id_handover.py` — ran
**1445 passed in 131s**. The whole-suite command ran **6873 passed, 1 skipped in 231s**, which is
nearly four minutes: the reason a single file's suite has its own row is that the whole-suite command
is not what a per-file change should reach for first.

## The layers, and where shell actually lands

On this host, `testing_doctrine.md` orders layers 1–5 by scope and 6–7 by phase. A launcher is a CLI entry point with
no domain behind it, so the ladder collapses toward its ends.

| Layer | For a shell file here |
|---|---|
| 1 — Unit | None on this host. A function of a sourced library is exercised by starting bash, a real process. |
| 2 — Integration | A function in a **sourced library**, exercised through a wrapper (§ Technique 2). `core/tools/test_detach_watcher.py` is the whole of it — no other shell file has a function worth isolating. Real processes belong to layer 2 (`testing_doctrine.md` § *A unit test hands its unit fakes and touches nothing real*). |
| 3 — Application | Not applicable. There is no use case to enter inside the entry point, because the entry point is the whole program. |
| 4 — UI | Not applicable. `testing_doctrine.md` states the exemption: "A CLI or a library has no components." |
| 5 — End-to-End | **Where nearly every shell test sits** — the real script, run through its real entry point, with the outside world stubbed (§ Technique 1). |
| 6 — Architecture | A property asserted over **every** shell file on disk rather than over one. `core/tools/test_keep_awake_binding.py` and `core/tools/test_agent_id_handover.py` are both this. |
| 7 — Specification | Not written for shell today. |

**Layer 6 is the one worth reaching for deliberately**, because a launcher set is written by copying
a sibling and a rule stated in one file's comment does not travel. `core/tools/test_keep_awake_binding.py`
says why it enumerates from disk instead of listing: "a list of nine is a list that goes stale the first
time a tenth launcher is written by copying a ninth. Every check here walks the tree, so a new site is
held to the rule the day it lands and nobody has to remember to add it here." Its own header also names
the one file it deliberately exempts and why — a layer-6 rule that fires on correct code is the failure
`languages/README.md` § Audit describes.

`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event, and its only deadline is the suite's one hang limit* gives a test at layer 2 or 5 no deadline but the suite's one hang limit, set once for the whole suite. The one runner of this host's own shell suites is pytest, and it runs the tests of both layers, so the hang limit below covers both. The hang limit is the `timeout` setting of the `pytest-timeout` plugin, which is installed apart from pytest (https://github.com/pytest-dev/pytest-timeout). This instance's shell suites take that setting from the `timeout` line of `core/pytest.ini`.

Tier folders: all three tiers follow the folders, under the `tests/` folder of the code root that holds the script (`python/layout.md` § *Two trees*): a sourced library's suite in `tests/integration/`, a launcher's or a tool's suite in `tests/e2e/`, and a property over every shell file in `tests/architecture/`. A suite still beside its script moves there as that section says.

## Technique 1 — run the real script in a fixture instance

The dominant form. A pytest fixture builds a throwaway instance under `tmp_path`, puts stubs on `PATH`,
and runs the script itself:

- **The script under test is the real file**, resolved as
  `Path(__file__).resolve().parent / "launcher.sh"`, invoked with
  `subprocess.run([str(script), *cli_args], cwd=str(tmp_path), capture_output=True, text=True, env=env)`.
  The `cwd` is what the launcher resolves as its instance root, so the fixture directory *is* the
  instance.
- **The outside world is stubbed on `PATH`, not mocked.** A `claude` stub that records the argv it was
  handed (`printf '%s\n' "$@" > "$CLAUDE_ARGV_LOG"`), a `caffeinate` stub, a Python watcher stub
  reached through the launcher's own `LAUNCH_<X>_WATCHER` override, and a notifier stub through
  `LAUNCH_<X>_NOTIFIER`. `HOME` is redirected into `tmp_path` too.
- **A path with no env override is exercised for real.** `core/launchers/launch-eval-fix/launcher.sh`
  has no override for the shared library, so every passing launch in its suite exercises the real
  `detach_watcher.sh` at its real relative depth. Its suite states this in so many words, in
  `test_detach_watcher_is_found_at_its_resolved_home_when_nothing_overrides_it`: "every passing launch
  in this suite already runs against the real `core/tools/detach_watcher.sh` at its real relative
  depth".
- **A backgrounded step is polled, not slept on.** The watcher is detached with `&`, so the fixture
  retries reading its log — "A watcher that was started records once it runs, so its record is waited for with no deadline of this file's own — the suite's per-test timeout bounds it." (`core/launchers/tests/e2e/test_launch_skill_evals.py`)

## Technique 2 — source the library and call one function

For `core/tools/detach_watcher.sh`, which is never run. The suite writes a small bash wrapper into
`tmp_path` that sources the real library and forwards its own argv to one function:

```sh
#!/usr/bin/env bash
set -euo pipefail
source "{lib}"
capture_agent_id "$@"
```

Its suite states the shape and why it is that shape: the wrapper is "the same 'source, then call' shape
`companion-self-answer/launcher.sh` uses, minus everything a launcher does around it."

**Shell has no mock library in the sense of `testing_doctrine.md` § Below end-to-end, a test's double is the language's checked library mock, so its double is a hand-written fake.** A shell function declares no parameters, so there is no interface for a library to build a checked mock from. The hand-written fake is the case the doctrine allows where a language has no mock library.

**In a layer-1 test, a collaborator is faked with a shell function, never with a stub on `PATH`.** The wrapper defines a function that records the argv it was handed, and sets the override variable the library reads to that function's name before the call, so the fake runs inside the same bash as the subject. A stub on `PATH`, as Technique 1 uses, is a real process: a layer-5 test may start one and a layer-1 test may not (`testing_doctrine.md` § A unit test hands its unit fakes and touches nothing real). This idiom is the packet author's call, 2026-11-04.

**A shell port's fake is not verified, because no contract suite checks it.** A product's shell has no layer 2 (§ *A product's shell has a unit tier of its own* states layers 1 and 5), so the no-layer-2 clause of `testing_doctrine.md` § A fake is verified against its port's contract covers it. This host's sourced-library suite is layer 2, and no contract suite is written for the fake it defines (2026-12-09). The fake is the recording function the library's wrapper defines, the one place that port's fake is written; nothing compares it with the real program, since the layer-5 tests stub the outside world too, so review alone holds it. **Shell has no unit-tier sandbox:** nothing refuses a real process inside a bash a test starts.
Can bash's own tooling make a unit-tier guard, one that refuses a real resource in a unit test while it runs? The answer is yes. Bash's restricted mode, turned on with `set -r` once the wrapper has sourced the library and set `PATH` to an empty folder, refuses a command named with a slash and refuses output redirection, and it keeps `PATH` from being changed, so it refuses a real process and every file write, a write inside the test's temporary folder included (https://www.gnu.org/software/bash/manual/html_node/The-Restricted-Shell.html). Restricted mode cannot refuse a network connection, because an input redirection from `/dev/tcp/<host>/<port>` still connects, and it cannot refuse a read of the clock through `$SECONDS` (measured 2026-11-24 on GNU bash 3.2.57, where a command named with a slash and an output redirection were each refused with "restricted:", and the input redirection made the connection attempt).

## Rules that hold across both

- **The test drives the real bytes.** Neither technique reimplements the script's logic, and neither
  tests a copy of it.
- **A source-text assertion is a fallback, not a technique.** It pins a line against deletion and
  reordering and cannot prove the wiring runs. `core/launchers/ad-hoc-flow/code-integrity-report.md`
  (at `a01eb180`; retired 2026-09-18) records what that cost on this very launcher set: a test "carried the claim in its **name** … while every
  assertion under it read `fn('mergePrompt')`", and the behaviour it named was never checked. Where a
  source-text pin is the right tool — asserting that a `# shellcheck source=` directive matches the
  `source` line below it, or that a relative path appears exactly three times — it is asserting the
  text *is* the contract, which is different.
- **`--dry-run` is the assertion surface for the launch itself.** 17 of the 18 `.sh` files have one, so
  a test can assert the exact command without launching anything. Sixteen print the argv with
  `printf '  %q' "$@"`; `core/launchers/cold-read/launcher.sh` prints raw instead and says why — its
  prompts are long structured documents, and raw output "lets a reader (human or test) grep the actual
  text instead of an escaped blob". `conventions.md` § Constructs owns the `set -- … ; "$@"` form that
  makes either truthful.
- **A negative is asserted as deliberately as a positive.** `product-content`'s suite asserts the `npx`
  guard is **absent**, "so it cannot arrive by find-replace from the sibling" — the launcher set is written by
  copying, so an absence is a contract too.
- **A count in a test is derived, never divided.** `product-content`'s fixture counts `caffeinate`
  invocations "by the `-i` each invocation opens with, never by dividing the argument count", because
  "The number of arguments is the thing under test here; it cannot also be the unit of counting."

## A product's shell has a unit tier of its own

This section is about **a product's shell** — the shell a product declares with `Languages: Shell` —
and not about this host's `core/launchers/` and `core/tools/`, which every section above describes.
It states a contract and not a measurement: nothing in it was counted over a tree, and the dating in
this file's opening lines does not reach it. Every path below is relative to the product's root.

**Layer 1 lives in `tests/unit/` and layer 5 in `tests/e2e/`.** The two folders are siblings, so
neither lies inside the other, and the command for one never reaches the other's tests. This section
states no command for layer 5; the line that runs it is the product card's.

**A test is a `test_*.sh` file under the unit folder, run by bash, and it passes by exiting 0.** A
helper script kept in the folder, which is not named `test_*.sh`, is not run as a test.

**There is one command, run from the product root: `bash tests/run.sh tests/unit`.** It names the unit
folder and no other layer's folder. It names `bash`, so it never relies on a file's executable bit.
The file it runs is `tests/run.sh`, the runner the Shell skeleton tree places
(`core/templates/skeleton-templates/shell/`).

**The command's contract** is what the runner meets and what the launcher's suite proves on a frame
the real launcher placed:

- It exits `0` when at least one test ran and every test passed.
- After each test ends it prints one line, `<path>: passed` or `<path>: failed`. `<path>` is the folder
  the command was given, with one trailing `/` removed, then `/`, then the test file's path below it.
- It exits `1` when any test failed, and every test still runs, so each is named.
- It exits `1` with one line on stderr starting `run.sh:` when no folder is given, when the argument
  is not a folder, or when the folder holds no `test_*.sh` file. A folder with no test would otherwise
  pass having tested nothing, which is the vacuous pass `quality_gates.md` § *The two gates* refuses
  for a suite that does not run.
- A test outside the folder is neither run nor named.

**Nothing is installed for it.** The command needs no Python, `uv`, `pytest`, `bats` or `shunit`, and
the frame carries no manifest, lockfile or install step (`toolchain.md` § There is no build system and
no package manager). The runner and the tests run on bash 3.2, the ceiling `toolchain.md` § The
runtime is bash 3.2, and that is a ceiling rather than a floor states.

## The cycle rule (layer 6)

The modules inside one unit form no import cycle (`arch_defaults.md` § *The modules inside one unit form no import cycle*). The required architecture test checks the rule for every unit of two or more modules (`testing_doctrine.md` § *The required architecture test*). In Shell the rule's words mean what follows.

- **A unit** is every `.sh` file under one product root that is not a test file. Shell draws no package boundary between files, so a product's shell is one unit.
- **A module** is each such file.
- **One import edge** is a `source` or `.` line whose operand resolves without running the script. The operand is a literal path, read against the script's own folder, or a literal after `$(dirname "$0")`, `$(dirname "${BASH_SOURCE[0]}")` or `${BASH_SOURCE[0]%/*}`, or after a variable the script sets once to such a path. A variable is read from the line that sets it, through `$(cd "<path>" && pwd)`, `${NAME:-<path>}` and `${NAME%/<folder>/*}`, so `<CORE>`, set as `${SCRIPT_DIR%/launchers/*}` or `$(cd "$SCRIPT_DIR/.." && pwd)`, resolves. A `source` line the check cannot resolve fails the check, naming the file and the line, because an edge the check cannot see is a cycle it cannot rule out.
- **A unit's public items** are the functions a module defines whose names do not start with `_`.
- **The cycle command is a small script** in the product's `tests/architecture/`, because no existing tool checks shell files for a `source` cycle. ShellCheck's `-x` follows a `source` into the file it names, and its manual names no cycle check. shellmetrics reads no `source` line. The script lists the edges and hands them to `tsort`. It fails when `tsort` reports a cycle on its standard error. It reads standard error and not the exit status, because BSD `tsort` exits `0` after reporting a cycle and GNU `tsort` exits `1`. It catches a file that sources itself before `tsort` runs, because `tsort` reads a pair that names one file twice as a single node.
- **It runs within the `Test command:`**, through the run command that § *The run command* states.
