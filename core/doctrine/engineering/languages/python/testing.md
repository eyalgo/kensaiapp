---
version: "2.11.0"
name: testing-python
description: Python implementation of testing_doctrine.md. Tooling and file conventions for layers 1–6. Layer 7 says where the Behave scenarios live and how the chain runs them.
---

# Testing Doctrine — Python

Implements [testing_doctrine.md](../../testing_doctrine.md). Python-specific tooling and layout.

---

## Layers 1–5

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 1 — Unit | pytest | `tests/unit/` | `pytest tests/unit/` |
| 2 — Integration | pytest + `tmp_path` / real adapter | `tests/integration/` | `pytest tests/integration/` |
| 3 — Application | pytest | `tests/application/` | `pytest tests/application/` |
| 4 — UI | no standing tool — see the rule below | `tests/ui/` | `pytest tests/ui/` |
| 5 — End-to-End | pytest | `tests/e2e/` | `pytest tests/e2e/` |

Layers 1–4 also run together in one invocation, `pytest tests/ --ignore=tests/e2e/`, which leaves out layer 5's folder. That invocation collects every folder under `tests/` except `tests/e2e/`, so a folder a product keeps there beside layers 1–4 runs with them, layer 6's `tests/architecture/` included. Layer 5 runs separately.

`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event, and its only deadline is the suite's one hang limit* gives a test at layer 2 or 5 no deadline but the suite's one hang limit, set once for the whole suite. For pytest, which runs layers 2 and 5, the hang limit is the `timeout` setting of the `pytest-timeout` plugin, written in the product's pytest configuration (`[tool.pytest.ini_options]` in `pyproject.toml`, or `[pytest]` in `pytest.ini`) or passed on the command as `--timeout` (https://github.com/pytest-dev/pytest-timeout). The plugin is installed apart from pytest, with `pip install pytest-timeout` (same page). Left unset, the setting sets no limit (same page).

Tier folders: all three tiers follow the folders, with layer 1 in `tests/unit/`, layer 2 in `tests/integration/` and layer 5 in `tests/e2e/`, the places the table above gives them.

---

## Rules

- **Layer 5 lives in `tests/e2e/`.** Separate invocation so layers 1–4 can run fast without full-system overhead.
- **Layer 4 has no standing Python tool.** Most Python products in this system are CLIs and omit the layer entirely with rationale in `docs/nfdr.md`, per `testing_doctrine.md`. A Python product that *does* have a UI records its component-test tool in `docs/nfdr.md` § 9 — this overlay does not pick one, because there is no single Python answer to pick.
- **The seam is the constructor, and the double handed through it is `unittest.mock`'s checked mock — not `monkeypatch.setattr` on the module under test.** `testing_doctrine.md` § *Below end-to-end, a test's double is the language's checked library mock* states the rule. Python's mock library is `unittest.mock`, which is in the standard library, and a test imports its checked form with `from unittest.mock import create_autospec`. The checked form is `create_autospec(<Port>, spec_set=True, instance=True)`, built from the port's class: when the test runs, it raises `AttributeError` on a method the class lacks and `TypeError` on an argument the method does not take (measured 2026-11-18 on Python 3.15.2). `instance=True` makes the mock stand for an instance of the port, which is what the unit's constructor is handed (`conventions.md` § *Constructs*). `spec_set=True` also refuses a test that sets an attribute the class lacks. The test asserts on what the port received through the mock's `mock_calls`, the calls it got in order with their arguments. A `Mock()` or `MagicMock()` made without a spec answers any attribute it is asked for, which makes it the bare mock the doctrine refuses. `<CORE>/tools/test_chain.py` is the worked file for the constructor seam and for asserting on what a port received: the wiring helper `build()` at `:355`, and `:423`, `assert processes.launched == [through_skill("product-fdr")]`, on the exact ordered `argv` the injected process port received. Its own header states why the seam is possible (`:11-12`, *"Nothing here monkeypatches the module under test. Every collaborator the engine uses is handed to it through its constructor"*). Its doubles are hand-written fakes, from `:49`, written before the rule made the checked mock the double. The shape that makes the seam possible is `conventions.md` § *Constructs*, not this file's.
- **A fake is verified by a contract suite, by `testing_doctrine.md` § A fake is verified against its port's contract.** In Python the hand-written fakes that `testing_doctrine.md` § *Below end-to-end, a test's double is the language's checked library mock* allows live in a test-support module such as `tests/fakes.py`, which unit and layer-2 tests both import. The suite is a plain class — not `abc.ABC` — whose name does not start with `Test`, so pytest does not collect it, holding the port's `test_` methods and a factory method that raises `NotImplementedError`. Two subclasses named `Test…` inherit it, filed with layer 2's tests: one returns the real adapter, writing only inside `tmp_path`; the other returns the fake. The base is never abstract under `abc`: pytest leaves a subclass that does not define an abstract method uncollected, without a word, so a subclass written without its factory would pass, where the plain base's `NotImplementedError` fails it. The hand-written fakes `test_chain.py` keeps in its own module, above, predate the rule on where a fake lives and the rule on when one is allowed. **Only the suites under `<CORE>/tools/`, `<CORE>/launchers/` and `<CORE>/mcp/` have a unit-tier sandbox.** In the suites under `<CORE>/tools/`, `<CORE>/launchers/` and `<CORE>/mcp/`, whose `conftest.py` each applies `<CORE>/tools/testing/pytest_guardrails.py`, guard 8 refuses a connection to another host and a host lookup. In a unit test of those three folders, one filed under `tests/unit/`, guard 9 also refuses a process started through `subprocess.Popen`, `os.fork`, `os.posix_spawn` or `os.system`, a call to `time.sleep`, and a loopback `socket.socket.connect`. Nothing refuses a read of the real clock or a write outside `tmp_path` in a unit test while it runs. A product's own suite runs without guard 8 or guard 9.
  Can Python's own tooling make a unit-tier guard, one that refuses a real resource in a unit test while it runs? The answer is yes. An audit hook added with `sys.addaudithook`, raising on the audit events `subprocess.Popen`, `socket.getaddrinfo`, `socket.connect`, `open` and `time.sleep`, refuses a real process, a network connection, a file opened outside the test's temporary folder and a wait on the clock (https://docs.python.org/3/library/audit_events.html). The hook cannot refuse a read of the real clock, because `time.time()` and `time.monotonic()` raise no audit event (measured 2026-11-24 on Python 3.15.2, where such a hook refused `subprocess.run`, a connection, a write outside the temporary folder and `time.sleep`, and let `time.time()` and `time.monotonic()` through).
- **A test that needs a normal user skips when it runs as root.** A gate's container runs the suite as root, as the official `python` image and a CI's container jobs do (`environment.md` § Provisioning). Root reads a file whatever its mode, so a test whose subject is a file it cannot open or a folder it cannot list skips that part when `os.geteuid() == 0`, with a reason saying so, and runs it in full anywhere else. A fake uid passed to the code under test does not count: the check reads the real process's user.
- **Measured 2026-09-01, that file is the exception rather than the corpus's habit**, which is why the rule above is stated rather than assumed: `grep -rE 'monkeypatch\.(setattr|setenv|delenv|delattr|chdir|syspath_prepend)' core/tools/ core/launchers/ .claude/hooks/ | wc -l` returns **104** call sites, **93** of them `setattr`, spread over ten of the **52** test files under those roots plus `core/tools/conftest.py`. `monkeypatch.setenv` for the environment a process inherits is not what this rule is about; `monkeypatch.setattr` standing in for a seam the unit does not offer is.

---

## Layer 6 — Architecture

| Layer | Tool | Location | Run command |
|---|---|---|---|
| 6 — Architecture | pytest | `tests/architecture/test_<property>.py` | `pytest tests/architecture` |

**pytest, and no new dependency — the packet author's call, 2026-08-30.** A layer-6 rule asserts a
property over *every* module rather than the behaviour of one, and that is an assertion like any
other: it walks the tree, reads what it finds, and fails with the site it found. `assert` and the
standard library carry it, so naming an architecture-testing library here would push a dependency
decision into every Python product, which `toolchain.md` § *Adding one* makes the product's call and
not this packet's. Same reasoning the JavaScript packet gives for answering layer 6 with `node:test`.

That reasoning does not cover the cycle rule, whose tool is import-linter (§ *The cycle rule (layer 6)*).

**Read off the repo rather than reasoned.** This instance's own layer-6 tests are exactly this shape
— `core/tools/test_keep_awake_binding.py` and `core/tools/test_agent_id_handover.py` are plain pytest
asserting a property over every file on disk. The shell packet cites them as *its* layer 6 because
their **subject** is shell; their **tool** is this one.

**Enumerate from disk, never from a list.** `test_keep_awake_binding.py` states the reason in its own
header: *"a list of nine is a list that goes stale the first time a tenth launcher is written by
copying a ninth. Every check here walks the tree, so a new site is held to the rule the day it lands
and nobody has to remember to add it here."* A layer-6 test that reads a hardcoded list is a layer-1
test wearing layer 6's name.

**Where the rule itself lives.** The *content* of a layer-6 rule — which module may import which — is
the product's, in `docs/nfdr.md` § 1.2, and the entry there names this layer in its `verified by:`
tail. This table says only what runs it. A product that wants a dedicated contract library instead
(import-linter and pytest-archon are the standing options for every rule but the cycle rule, which § *The cycle rule (layer 6)* gives import-linter) records that in `docs/nfdr.md` § 9 as a
toolchain decision, and its § 1.2 entries are unaffected.

## Layer 7 — Specification

Layer 7 is Behave scenarios written from a change's spec, after the spec and before the design, by QA's `red-behaviour` step. They live in the product's `.behave` folder, which has its own `pyproject.toml` and `uv.lock`. The chain judges them by running `uv run --locked behave` there, on a throwaway copy of the code before the change. A product records the way its scenarios reach it in `docs/nfdr.md` § 9.

## The cycle rule (layer 6)

The modules inside one unit form no import cycle (`arch_defaults.md` § *The modules inside one unit form no import cycle*). The required architecture test checks the rule for every unit of two or more modules (`testing_doctrine.md` § *The required architecture test*). In Python the rule's words mean what follows.

- **A unit** is a top-level package: a folder holding `__init__.py` whose parent folder holds none.
- **A module** is a `.py` file of the package that is not a test file, `__init__.py` included. A test file is a file `conventions.md` § *File and function budget* calls one. A test file is not a module, and its imports are no edges.
- **One import edge** is an `import` or a `from … import` anywhere in a module that names another module of the same unit. An import inside a function body counts, and so does one under `if TYPE_CHECKING:`. A relative import counts once it is resolved to the module it names.
- **A unit's public items** are exactly the names in `__all__`, where the package's `__init__.py` defines `__all__`. Otherwise they are the names the package's `__init__.py` binds that do not start with `_`.
- **The cycle command is import-linter's `acyclic_siblings` contract.** The product's `pyproject.toml` holds one such contract per unit, with `ancestors = <package>` and with `exclude_type_checking_imports` left false. `lint-imports` checks the contracts.
- **It runs within the `Test command:`** through the layer-6 test `tests/architecture/test_import_cycles.py`, which runs `lint-imports`. The contract decides whether a cycle exists. The test then names each import of the cycle from grimp's import details, because import-linter's own report names the sibling dependencies and their counts, not the import lines. Grimp is the graph library import-linter is built on.

**import-linter is the required tool for the cycle rule, not one standing option among others.**
