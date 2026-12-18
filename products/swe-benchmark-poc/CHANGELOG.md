# Changelog — `products/swe-benchmark-poc`

Each entry records a change to what a user of a fresh clone installs, runs, types or reads in `products/swe-benchmark-poc/`. It names the project the change was made under and cites the commits that made it. The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- **swe-benchmark-poc** — `products/swe-benchmark-poc/code-quality.json` names what a walk's `code-quality` step measures here and which analyzer versions it runs, the ones `core/templates/code-quality/tools.json` pins. Install those analyzers before a walk reaches the step: `/bin/bash onboarding/doctor.sh --help` lists them. (`37977c389`)

### Changed

- **tools** — The `README.md` says each change in this folder is recorded in its `CHANGELOG.md`. (`368ccf49a`)
