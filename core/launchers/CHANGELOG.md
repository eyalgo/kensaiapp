# Changelog — `core/launchers`

Each entry records a change to what a user of a fresh clone installs, runs, types or reads in `core/launchers/`. It names the project the change was made under and cites the commits that made it. The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Upgrading

- **launchers** — Type `core/launchers/change/launcher.sh` in place of `core/launchers/chain-development/launcher.sh`, and `core/launchers/walk/launcher.sh` in place of `core/launchers/chain-change/launcher.sh`. The two old folders are gone. (`8ec5d752c`, `eaea638ae`, `7ebc2d82c`)
- **launchers** — Type `core/launchers/product-docs/launcher.sh` in place of `core/launchers/chain-product/launcher.sh`, and `core/launchers/prd-and-dod/launcher.sh` in place of `core/launchers/chain-agari/launcher.sh`. The two old folders are gone. (`36fb2dd25`)
- **launchers** — Before you take the `change` and `walk` renames, let every walk end and remove the `chain-development-<project>-*` and `chain-change-<project>-*` files under `system/logs/`. The `change` launcher now keeps its records as `chain-change-<project>-*`, the name the `walk` launcher used before, and the `walk` launcher keeps its own as `chain-walk-<project>-*`. (`423e6aef6`, `7ebc2d82c`)
- **tools** — Install uv for any launcher under `core/launchers/` to run. A launch checks for uv at its entry, before it makes a pin or starts any Python. Without uv, it prints a message naming the launcher and exits 1. (`4e80b5534`, `70f7d75da`, `416487af6`)
- **launchers** — Type `core/tools/kensai/entrypoints/product-skeleton/launcher.sh <project>` in place of `core/launchers/product-skeleton/launcher.sh <project>` to give a product its skeleton. The old folder is gone, and the `product-card` launcher now starts the skeleton at the new path. (`eeda55858`)

### Added

- **dev-skills** — A skill's `launcher.md` may carry a `**Settings:**` line of `NAME={argument}` tokens, and `core/launchers/skill/launcher.sh` gives each to the run as an environment variable when its argument was given. Every run the launcher starts also carries `KENSAIAPP_PHASE_LEDGER`, naming a file beside its run log that ends in `.phases.jsonl`. (`7e2380a9b`)

### Changed

- **product-development** — `walk` now cuts the picked seed's route, has it reviewed blind and folds the review before it opens a station, so it starts from a picked seed rather than from a cut route. (`6384cbbce`, `135cb7e4f`)
- **launchers** — The `walk` launcher's messages call its own walk `walk`, and name the `product-docs` or `prd-and-dod` walk that runs before it on a project with a definition. (`423e6aef6`, `36fb2dd25`, `333051e69`)
- **launchers** — The `walk` launcher reads `full`, `prd-and-dod` or `none` from a card's `**Definition:**` line, and prints `definition=prd-and-dod` for the PRD-and-Agari walk. A card reading `prd-agari` is refused. (`dc70038d1`)
- **product-development** — The `walk` launcher's header now says the walk enters at the spec step on the full lane, or at the small lane's first step for a change request labelled small. (`486e4ca58`)
- **mcp** — The skill launcher reads `KENSAIAPP_SERVED_SKILLS`, which the change chain sets to `1` on its plan step's launch. With it, the plan step's run on `claude`, `hf`, `ollama` and `codex` reads the Tech Lead's two skills from the copy the agent runner fetched from the journey server, and on `codex` the launcher grants no group `--add-dir`. Any value other than `1` or empty is refused before anything starts. (`908db716d`)
- **product-development** — The `change` and `walk` launchers' help now says `--gate-owners-mac` runs the card's test command on the owner's Mac in the walk's close, where it named the developer, code-integrity, security and seal runs before. (`d226bfe9c`, `9c0f7e52b`)

### Fixed

- **product-development** — The `walk` launcher's header now says the walk's table is the change's table with five steps ahead of it and one after it. It no longer says the two walks differ only by five steps at the front. (`a0d7769d5`)
- **tools** — The `walk` launcher writes its end hooks so that a core path holding a tab or a newline stays one word, and the next walk starts. (`7f3a3f7e0`)
- **launchers** — The `cold-read`, `companion-self-answer`, `launch-eval-fix`, `launch-skill-evals`, `product-card` and `skill` launchers take `--instance-root <dir>` only as the first argument, and refuse it anywhere else with a message naming it. They refuse an empty `<dir>`, which used to start the run from the working directory without a word. They refuse any argument they do not recognise, wherever it stands: an unknown flag, a spare argument or an empty one. `launch-eval-fix` and `launch-skill-evals` used to ignore such an argument. The `cold-read` usage line now shows `--instance-root <dir>` first. (`f69f97edd`, `7c1b96bc1`, `903408fd5`, `b61285cc8`, `4980bf87e`, `ee1b90c21`, `838944b55`)
