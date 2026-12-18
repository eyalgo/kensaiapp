---
version: "1.9.1"
---

# Shell — quality gates

The checks a tool can fail the build on, and the exact command for each. A rule only a reader can
apply is not here — it is in `conventions.md`, per `languages/README.md` § The seven concerns.

## The two gates

| Gate | Command | Passes when |
|---|---|---|
| Parse | `bash -n <path>` | exit status 0 |
| Suite | the run command in `testing.md` | exit status 0 |

Both ship with the machine and need no installed package — which is why these two are the gates.
ShellCheck, which is installed, and ShellMetrics, which ships with the `code-quality` step, measure and
report but gate nothing (§ Measured, not gated).

**Parse.** `bash -n` reads the script and executes nothing. Measured 2026-08-23 against all twenty
tracked bash files, it reported nothing and exited 0 for every one. Two things about it are worth
knowing before a gate is built on it, both measured the same day in a scratch directory:

- **A failure exits `2`, not `1`.** A file whose `if` is never closed produced
  `syntax error: unexpected end of file` and exit status **2**. A gate keyed on `1` passes a file that
  does not parse; key it on `!= 0`.
- **It is a parser, so a great deal that looks like syntax is not.** A test command missing its closing
  bracket — `if [ -n "$x" ; then` — parsed clean and exited 0, because `[` is an ordinary command and
  its missing `]` is a runtime complaint from that command. Running the same file printed
  ``[: missing `]' `` and still exited 0. An unbound variable under `set -u` behaved the same way:
  `bash -n` exited 0, and running the file printed `unbound variable` and exited 1.

So Parse passing is not evidence a script runs, and it catches nothing about a wrong path, a missing
program or a variable that is never set. The suite carries that weight.

**This gate has two in-repo consumers already.** The `development-code-integrity` reviewer of
`9fad21f4` ran it — `core/launchers/ad-hoc-flow/code-integrity-report.md` (at `a01eb180`; the
launcher retired 2026-09-18) records
"`bash -n core/launchers/ad-hoc-flow/launcher.sh` → exit 0" and says plainly it reached for the command
"because the two packets made the shape of the question obvious, not because anything named it". And
`core/tools/tests/architecture/test_language_packets.py` runs each of the family's own audit commands through
`subprocess.run(["bash", "-n"], …)` to prove each is recoverable as one command. This file is what
names it.

**Suite.** The layer model, the tool and the run command are `testing.md`'s; the bar is here, and it is
total: **a red test is a failed gate, and a suite that does not run is a failed gate.** The second half
is not rhetorical — this host's own shell suites run on pytest, which exits `5` for "No tests were
collected", so a gate that treats only `1` as a failure passes a run that tested nothing.
`python/quality_gates.md` carries that same exit-code note against the vendor's own table, and it
applies to those suites unchanged because it is the same runner. A product's shell runs on its own
`tests/run.sh`, which exits `1` when the folder it is given holds no test (`testing.md` § *A product's
shell has a unit tier of its own*).

## Measured, not gated — ShellCheck and ShellMetrics

The `code-quality` program step (`flow/development_flow.md` § Stage 7q) runs two tools over every Shell
file the product's `code-quality.json` selects. Neither is a gate. No threshold turns a ShellCheck finding or a ShellMetrics number into a failed build. The command, the report schema and each counting definition belong to
`core/tools/kensai/entrypoints/code_quality.py` and `core/tools/kensai/domain/code_quality/`, and this
page does not restate them.

| Tool | Version | What it reports |
|---|---|---|
| ShellCheck | 0.12.0 | diagnostics, each with its rule, severity and location |
| ShellMetrics | 0.5.0 with a local quoted-data correction | per-function logical length and structural cyclomatic complexity, with locations |

Shell source (`.sh`) is also measured for per-file size by scc 4.1.0 and for duplication by jscpd 5.4.3 at
its own default detection settings (exact clones of at least 5 lines and 50 tokens), which needs Node 18 or
later. A file whose jscpd output its checks reject is reported for duplication as not measured because the
tool output is invalid, at information level, and never fails the step. Where the product's `code-quality.json` sets `"size_budget": "fail"`, a production Shell file over its file budget, or a Shell test file over its test file budget (`conventions.md` § *File and function budget*), fails the step when the change touched it and left it with no fewer counted lines than at the change's base. A Shell file over its budget that the change did not touch is listed without failing, and so is every Shell file over its budget where the setting is `"report"`. Whatever the setting reads, the size guard, which both of core's commit hooks run, refuses a commit that touches a production Shell file or a Shell test file over its budget and does not leave it with fewer counted lines than at its base (`<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a budget*).

**A ShellCheck diagnostic is a finding.** It is reported and fails nothing. A ShellCheck run that cannot
analyze its input is a failure of the step: a usage, read or parse error, a nonzero exit other than the
one that means findings, or output that is not the pinned JSON. The two cases are told apart by the
tool's own exit contract, never by whether the output is empty.

**ShellMetrics counts structure, and its definition is not another collector's.** Its cyclomatic
complexity omits the short-circuit `&&` and `||`, so a boolean chain counts 1. The step first parses
each file with the exact pinned parser shell, since ShellMetrics exits 0 with a message on stderr for
invalid syntax, and a syntax failure stops the run before ShellMetrics is called. The proven profiles
are Bash 3.2.57 on macOS, Bash 5.2.21 in the generated CI image, and Bash 5.2.21 for arm64 in an
Ubuntu 24.04 container on an arm64 Mac; the manifest picks the one for the system and processor. A shell that is found but is not
the configured profile fails the step, and the step never falls back to whichever bash is on `PATH`.
Stderr from ShellMetrics or a partial row fails the step.

**An analyzer that is not installed fails the step.** The measurements it would have made are reported as not measured because the tool is not installed, and every tool `toolchain.md` § Measuring shell lists is required. ShellMetrics is the one that is not installed on a machine: it ships with the step, and a ShellMetrics on `PATH` is never run. The one exception is a walk run with `--gate-owners-mac`, where the step reports what is not measured and does not fail. Where the product's `code-quality.json` sets `"size_budget": "fail"`, a production Shell file whose size was not measured fails the step too, with the same exception.

A file whose ShellMetrics rows name a function the file does not hold is reported, not failed. The step marks that file's function measurement as not measured because the tool output is invalid, at information level, and uses none of its rows.

**What is not installed is the formatter.** No `shfmt` configuration is tracked and none runs. The
`# shellcheck source=` directives above every `source` line, which a reader once had to take on
trust, are now read by ShellCheck: `/dev/null` for the launchers, whose `<CORE>` is resolved at
runtime, and a relative path for the flat `core/tools/launch-*.sh`, which sit beside the file they
source. Every rule in `conventions.md` except the two file budgets, a production file's and a test file's, remains reader-applied. Either budget fails a build through the `code-quality` step where the product's `code-quality.json` sets `"size_budget": "fail"` and the change left the file over it with no fewer counted lines than at the change's base, and refuses a commit through the size guard whatever the setting reads (§ *Measured, not gated — ShellCheck and ShellMetrics*).
