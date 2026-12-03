# Shell skeleton tree

What `core/tools/kensai/entrypoints/product-skeleton/launcher.sh` copies wholesale into a new product
that declares `Shell`, before any product-specific code exists. It is the unit tier a product's shell
needs and never varies: a runner, one test that proves the runner works, and a place for layer 5. It
holds no product script and no product name. This file checks every choice below against the pack
that fixed it, so a reader can verify the tree rather than trust it.

**Consumer, and why the tree carries no `# Version:` line.** A launcher script copies these bytes
verbatim into a product; per `core/templates/README.md` § The rule, that makes this a
**script-facing** template. `core/doctrine/governance/versioning.md` § Where the test lands says a
template a script stamps must not carry a version marker, so neither `.sh` file here has a
`# Version:` line, although `core/doctrine/engineering/languages/shell/conventions.md` § The header
comment block asks for one of the instance's own scripts. This tree is not one of them.

**This tree carries no placeholder token.** The launcher substitutes `__PROJECT__` in file contents
and in path names, and nothing here needs the product's name. `core/tools/test_skeleton_trees.py`
holds that no file here invents a second token.

## What is in the tree, and its citation

| File | What it is | Fixed by |
|---|---|---|
| `tests/run.sh` | the runner. The unit command `bash tests/run.sh tests/unit` runs every `test_*.sh` file under the folder it is handed, names each as passed or failed, and exits 1 on a failure or on a folder with no test | `languages/shell/testing.md` § A product's shell has a unit tier of its own |
| `tests/unit/test_the_harness_runs.sh` | the one test. It exits 0, and its own comment says it is scaffolding to delete once the product has a real test | `languages/shell/testing.md` § A product's shell has a unit tier of its own: a test is a `test_*.sh` file that passes by exiting 0 |
| `tests/e2e/.gitkeep` | layer 5's folder, empty. A test added there is not run by the unit command | `languages/shell/testing.md` § A product's shell has a unit tier of its own: layer 5 lives in `tests/e2e/`, beside `tests/unit/` and not inside it |

Both `.sh` files are committed mode `100755`, which `languages/shell/toolchain.md` § The file is
committed executable fixes for a shell file. The unit command names `bash`, so it never depends on the
mode: the launcher writes a placed file with the default mode, and the command runs without it.

The runner opens `#!/usr/bin/env bash`, a header comment block, then `set -euo pipefail`
(`languages/shell/conventions.md` § The opening three lines) and defines `die()` in the packet's one
shape, with `run.sh` as the identity (`languages/shell/errors_logging.md` § `die` is the failure
surface, and it has one shape). It runs on bash 3.2, so it uses no array, `mapfile` or `declare -A`
(`languages/shell/toolchain.md` § The runtime is bash 3.2, and that is a ceiling rather than a floor),
and it feeds its loop from a process substitution, because a `find | sort | while` loop runs in a
subshell on bash 3.2 and loses its failure count.

## What is deliberately not here

- **No manifest, no lockfile, no tool install and no `.gitignore`.** A shell file is run as it sits:
  `languages/shell/toolchain.md` § There is no build system and no package manager. The unit command
  needs only bash, which a product's machine already has, so there is nothing to declare or lock.
- **No test framework.** Neither `bats` nor `shunit` is placed or needed; the pack says none is used.
- **No `# Version:` line**, for the reason in the opening paragraphs.
- **No layer-5 command and no layer-5 test.** `tests/e2e/` is the place and nothing more. The line that
  runs layer 5 is the product card's.
- **No product script.** The frame places the unit tier only; a product's own scripts are its own.

## This tree revises an earlier call

On 2026-09-02 the run that built the other skeleton trees left Shell without a tree, reasoning from the
packet's own destinations as they then stood, and this file said so. That call was not the owner's.
It is revised here: the pack now states a product's unit tier, so there is something every product's
shell shares, and this tree places it.
