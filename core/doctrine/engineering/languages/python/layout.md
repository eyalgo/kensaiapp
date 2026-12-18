---
version: "2.3.0"
---

# Python — layout

The source tree, where a new file of each kind goes, and how files and modules are named. How the
things *inside* a file are named is `conventions.md`. What runs at each test layer is
`testing.md`'s, and where KensaiApp files its own tests is § *Two trees* below.

## Two trees, one set of rules

A **managed product** gets its package shape from `arch_defaults.md` § Package Structure — which is
language-agnostic, so it is the body and not the Python overlay — and its test tree from
`testing.md`. KensaiApp's own Python meets the same rules.

KensaiApp's code roots are `core/tools/`, with its layered package `kensai/` and its test-support
package `testing/`, then `core/launchers/`, `core/mcp/` and `.claude/hooks/`. The rest of
`.claude/`'s Python is tested from `.claude/tests/`.

**Each code root holds one `tests/` folder at its top, and a test sits in its layer's folder
there**, whatever language its subject is written in. Those folders are `core/tools/tests/`,
`core/launchers/tests/`, `core/mcp/tests/` and `.claude/hooks/tests/`, and the layer folders inside
each are the ones `testing.md` gives: `tests/unit/`, `tests/integration/`, `tests/e2e/` and
`tests/architecture/`. A test that starts a process, waits on the clock or opens a connection is not
filed in `tests/unit/`, where guard 9 of `core/tools/testing/pytest_guardrails.py` refuses it under
`core/`.

**An existing test that is not in its layer's folder yet moves there** in the change that alters its
own file, or alters, moves, splits or deletes its subject module, the production file it is named
for. A test named for no one production file moves when its own file is altered. A test a change
neither alters nor reaches through its subject stays where it is.

**A moved piece's tests go to its new module's test file, in its layer's folder.** When a change
moves a piece out of a module, the piece's tests move into `tests/<layer folder>/test_<new module's
basename>.py` under the code root that holds the piece's new module, or into `test_<folder>_<new
module's basename>.py` where that name is taken (§ *Naming*). They move in the same change, whether
or not the old module still re-exports the piece, and the tests of what stayed stay where they are
(`testing_doctrine.md`, "A moved piece's tests move with it").

**The change that moves a test keeps it running.** The moved test is still collected by the command
that collected it before the move, and each case the change does not alter gives the result it gave
before.

## Where a new file goes

| Kind | Path |
|---|---|
| A new tool's or hook's module | under `core/tools/kensai/`, in the layer whose job it does, or under `core/tools/testing/` (`core/tools/unmoved_modules.md`); a hook's registration stays in `.claude/settings.json` |
| A file split below the architect | files `<module>_<job>.py` in the package that holds the split file, every name another part imports from the module still importable from the module; a piece moved out of a module `core/tools/unmoved_modules.md` lists, or out of a file already under `core/tools/kensai/`, goes where `developer_standards.md` § *Topology and layout* sends it |
| A test for any of the above | `tests/<layer folder>/test_<subject-basename>.py` under the code root that holds its subject (§ *Two trees*) |
| The `sys.path` shim a directory's tests need | `conftest.py`, in that directory |

Outside a queued module's split, a new `<package>/` is the architect's decision, so turning a tool into a `<package>/` is a design decision, not a split (`developer_standards.md` § *Topology and layout*).

## Naming

- **snake_case for a module filename**, all lowercase: `commit_builder.py`, `written_forward.py`,
  `verify_commit_msg.py`. One tracked `.py` file departs from it, and no import statement can
  name it because of it: `.claude/hooks/development-bash-approve.py`, whose test therefore loads
  it from its path with `importlib.util.spec_from_file_location` rather than importing it
  (`_load_hook` in `.claude/hooks/test_development_bash_approve.py`). That is the cost of the
  hyphen, and it is the reason the rule is worth keeping.
- **A test file is `test_` plus its subject's basename.** All 52 test files in the tree open with
  `test_`; none uses the `<name>_test.py` form pytest also accepts
  (`https://docs.pytest.org/en/stable/explanation/goodpractices.html`, read 2026-08-21).
- **A directory holding a launcher may be kebab-case.** Its Python modules use snake case.
- **A test file whose name is taken adds its subject's folder.** pytest imports a test file that
  sits outside a package by its file name alone, so one such file holds a name across a run. Where
  `test_<subject-basename>.py` is taken, the file is `test_<folder>_<subject-basename>.py`.

## `__init__.py`

`<CORE>/doctrine/engineering/languages/developer_standards.md` § Clean code fixes the rule — package
initialization and public re-exports only, never implementation — and this file adds only what the
two package `__init__.py` files here carry beyond that: a docstring naming the package's single
responsibility, and `__version__` (`core/tools/auditrun/__init__.py` and
`core/tools/coldread/__init__.py`). The other three tracked `__init__.py` files are empty, which is
the right content for a package that exports nothing.

## Shebang and the executable bit

Two decisions, and they are not the same one.

- **A file meant to be run carries `#!/usr/bin/env python3` as line 1.** 30 tracked files do, and
  all 30 use that exact line — no variation. A file meant only to be imported carries none and
  opens with its module docstring instead (`core/tools/reporters.py:1`,
  `core/tools/coldread/manifest.py:1`). **No test file carries a shebang**, because pytest imports
  it rather than executing it.
- **The executable bit is required where something execs the path directly, and carried by more
  files than need it.** 15 of the 30 carry mode `100755` (`git ls-files -s '*.py'`, 2026-08-21).
  No git hook is such a caller: `core/githooks/commit-msg`, `core/githooks/pre-commit` and
  `core/githooks/pre-merge-commit` each name the runner, `core/tools/locked_python.sh`, and hand it
  the checker's path. Nor do the three
  executable files under `.claude/hooks/` need the bit — every hook command in
  `.claude/settings.json` hands its script's path to the same runner. **Set it
  when you add an `exec` of the path, and not because the file has a shebang**; every file with the
  bit does have one, and the reverse does not hold.
