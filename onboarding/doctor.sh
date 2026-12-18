#!/usr/bin/env bash
#
# doctor.sh — reports whether this machine has the tools kensaiapp runs on, each at its minimum
# version, sorted into four groups: Required (uv, git, and a coding-agent command, claude or
# codex), Needed by the product (podman, tart, and the Chromium a project's behaviour scenarios
# open through Playwright), Needed by the code-quality step (the five analyzers a walk's
# `code-quality` step runs, each at exactly the version core pins) and Optional (the security
# step's three scanners, and Node, which runs tests). It exits 1 only when a required tool is
# missing or too old.
#
# Version: 1.2.0 — a fourth group checks the five code-quality analyzers at their exact pins; the browser and clone-root part moves to doctor_browser.sh
# Version: 1.1.1 — a card that names a unit-tier command has each task run it in place of the whole suite, and every whole-suite run is recorded with its step
# Version: 1.1.0 — the doctor checks for the Chromium core's suite opens, and the starter's browser way in names missing system libraries
# Version: 1.0.1 — tests read nothing of the machine; the launcher suites run again; a violation is fixed where it is seen
# Version: 1.0.0 — the report, --help, and the source-safe version comparison
#
# USAGE
#   /bin/bash onboarding/doctor.sh              each group's name, then one line per tool, then a
#                                               verdict line, on stdout; exit 0 when the required
#                                               tools are present, 1 when one is missing or too old
#   /bin/bash onboarding/doctor.sh --help       the minimum versions; runs no version query
#   Any other argument prints a usage message to stderr and exits 2.
#   Reports only: installs, upgrades and edits nothing, and never runs brew.
#
# WHY THIS EXISTS
#   Nothing said which tools kensaiapp needs on the machine, and nothing checked them. This file
#   holds the one ordered inventory — group, label, minimum version, and the evidence for that
#   minimum — and the report, --help and the tests all read it.
#
#   Bash builtins only, started as `/bin/bash <path>`: the doctor has to run on a machine that
#   lacks uv, and therefore lacks the Python uv provides. Naming the interpreter on the command
#   line means the PATH under test is never asked to find bash for us. The shebang stays
#   `#!/usr/bin/env bash` for the house convention; the restricted-PATH proof does not depend on it.
#
#   `set -euo pipefail` sits under the run-directly guard at the bottom, not at the top: this file
#   is also sourced, so a test can call _version_at_least, and a sourced `set -e` would change the
#   options of whatever sourced it (detach_watcher.sh is the other sourced file and sets none).
#
#   The first executable on the PATH the doctor was started with is the only copy queried, found
#   by walking PATH ourselves rather than with `command -v`, because a shell function, alias or
#   hash-cache entry is not an executable file. Versions are compared group by group as digit
#   strings (length, then text) because a numeric `[ -gt ]` overflows on a long group and reads a
#   leading zero as octal.

# --- the inventory: group, label, minimum version, and why that is the minimum -----------------
# One flat array, one entry per tool in report order, each "<group> <label> <floor>" separated by
# single spaces. <group> is `required`, `product`, `quality` or `optional`, contiguous in that order,
# so each tool is in exactly one group. <floor> is a dotted version, or `none` for the browser. A
# minimum is the oldest release that has what kensaiapp relies on. It is not the version this Mac
# happens to have, and not raised to turn a present tool into a failure. A `quality` entry's
# number is not a minimum but the one version the code-quality step accepts, and nothing else
# reads as present.
DOCTOR_INVENTORY=(
  # uv: core/tools/locked_python.sh calls `uv run --quiet --no-sync` with `--project`.
  # `uv run --no-sync` first shipped in uv 0.4.9 and `--project` in 0.4.16
  # (https://github.com/astral-sh/uv/blob/main/changelogs/0.4.x.md), so 0.4.16 is the oldest uv
  # that accepts that command line. uv.lock's revision is no reason for a higher number: uv's own
  # source says an older uv still reads a newer revision
  # (crates/uv-resolver/src/lock/mod.rs, 0.8.3).
  "required uv 0.4.16"
  # git: core/launchers/skill/launcher.sh and `_RealFiles.linked_git_dirs` in
  # core/tools/gate_suite.py call `git rev-parse --path-format=absolute`, and `Git.unit_has_shukuba`
  # in core/tools/chain_development.py reads `%(trailers:key=Shukuba,keyonly,only)`. Neither
  # `--path-format` (Documentation/git-rev-parse.txt) nor the `keyonly` trailer option
  # (Documentation/pretty-formats.txt) is documented at git v2.30.0; both are at v2.31.0
  # (https://github.com/git/git).
  "required git 2.31.0"
  # claude: core/tools/agent_session.py:308 runs `claude agents --json --all`, and
  # core/tools/watch_agent.py:328,427 read each row's `id` and `state`. Claude Code 2.1.169 added
  # `--all` "plus new `id` and `state` fields" to `claude agents --json`
  # (https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md, 2.1.169).
  "required claude 2.1.169"
  # codex: core/tools/agent_run.py and core/tools/agent_turn.py run `codex exec --approve-for-me`,
  # with `resume`, `--json`, `--model`, `--config` and `--add-dir`, and
  # core/tools/codex_skill_run.py runs `codex app-server`. `--approve-for-me` is the most recently
  # added of those calls: it is not in the command line's source at rust-v0.146.1 and is at
  # rust-v0.147.0, whose release record lists, under New Features, "Enable automatically reviewed
  # approvals with the new --approve-for-me CLI flag."
  # (https://github.com/openai/codex/releases/tag/rust-v0.147.0). Its --version line,
  # `codex-cli 0.147.0`, was read from source and not run.
  "required codex 0.147.0"
  # podman: `_check_podman` in core/tools/gate_suite.py asks
  # `podman machine inspect --format {{.State}}`.
  # `podman machine inspect` was added in 4.1.0
  # (https://github.com/containers/podman/blob/main/RELEASE_NOTES.md,
  # "A new machine command has been added, `podman machine inspect`"), and v4.1.0's own
  # docs/source/markdown/podman-machine-inspect.1.md documents `--format`.
  "product podman 4.1.0"
  # tart: `guest_argv` and the guest checks in core/tools/gate_suite.py run commands in the guest
  # with `tart exec`, and `_stream` uses its `-i` flag. `tart exec` was introduced in 2.27.0,
  # 2025-05-22
  # (https://github.com/cirruslabs/tart/releases/tag/2.27.0), and `-i` is in that tag's
  # Sources/tart/Commands/Exec.swift.
  "product tart 2.27.0"
  # chromium: no minimum version, so it reads present or missing only. It is listed only for a
  # clone with a project whose behaviour scenarios open a browser (see the block below).
  "product chromium none"
  # The code-quality step's analyzers. A walk's `code-quality` step halts on one that is not
  # installed, and fails on one whose `--version` names any version but its pin
  # (core/doctrine/flow/development_flow.md, Stage 7q). The command and the version are the pins of
  # core/templates/code-quality/tools.json, and test_brewfile.py fails when the two differ.
  "quality scc 4.1.0"
  "quality jscpd 5.4.3"
  "quality rust-code-analysis-cli 0.0.25"
  "quality shellcheck 0.12.0"
  "quality lizard 1.26.1"
  # osv-scanner: skills/senior-engineer/.claude/skills/development-security/SKILL.md runs
  # `osv-scanner scan source --format json --lockfile <file>`, and
  # core/tools/security_bookkeeping.py reads its output. `scan source` is the most recently added
  # call: v1.9.2 has no such command, and v2.0.0 is the first stable release that has it. That
  # release's record points to its Migration Guide, which says "`osv-scanner <dir>` is now a
  # shortcut for `osv-scanner scan source <dir>`."
  # (https://github.com/google/osv-scanner/releases/tag/v2.0.0, docs/migration-guide.md). Its
  # --version line is `osv-scanner version: 2.0.0`.
  "optional osv-scanner 2.0.0"
  # semgrep: the same skill runs `semgrep scan --config p/default --metrics=off --json --output
  # <file> <path>`. `scan` is the most recently added call: the source at 0.77.0 holds it, as the
  # default command, and 0.76.0 does not. `--metrics` is older: 0.66.0's release record says
  # "Metrics collection is now controlled with the `--metrics` option"
  # (https://github.com/returntocorp/semgrep/releases/tag/v0.66.0). No release record names the
  # release in which `scan` first appears, and the 0.77.0 changelog says nothing of it, so this
  # floor rests on that tag's source. A floor is a minimum, and 1.38.0 passes it yet cannot run the
  # call: release 1.38.1 restored access to the --output flag.
  "optional semgrep 0.77.0"
  # gitleaks: the same skill runs `gitleaks dir <path> --redact --no-banner --report-format json
  # --report-path <file>`, once for each path. `dir` is the most recently added call: v8.18.4 has no
  # such command and v8.19.0 declares it. That release's record lists "Deprecate detect and
  # protect . Add git , dir , stdin ( #1504 )"
  # (https://github.com/gitleaks/gitleaks/releases/tag/v8.19.0).
  # Its --version line is `gitleaks version 8.19.0`.
  "optional gitleaks 8.19.0"
  # node: kensaiapp's own suite and a JavaScript or TypeScript product's tests run it.
  # core/doctrine/engineering/languages/javascript/toolchain.md states "The supported floor is Node
  # 22.7.0.", and core/templates/skeleton-templates/javascript/package.json declares
  # `"node": ">=22.7.0"` — the skeleton whose tests in
  # core/tools/kensai/entrypoints/product-skeleton/test_product_skeleton.py run `node` and `npm`.
  # Homebrew's `node` installs `npm` with it, so `npm` is no entry of its own.
  "optional node 22.7.0"
)

# The required tools of which one present is enough: a coding-agent command.
DOCTOR_AGENT_COMMANDS=(claude codex)

# How each code-quality analyzer is installed on a Mac, "<label> <command>". Homebrew installs the
# two whose formula is at the pinned version (scc 4.1.0 and shellcheck 0.12.0, read 2026-12-18), and
# the Brewfile carries exactly those two. Homebrew is not pinned: once its formula moves past the
# pin, the doctor reads the tool as the wrong version, and the pinned release is installed instead,
# from the commands a product's generated docs/code-quality.md gives for macOS. jscpd installs from
# npm, which needs Node; lizard from PyPI through uv; rust-code-analysis publishes no macOS build,
# so cargo, which Homebrew's `rust` brings, builds the pinned release.
DOCTOR_QUALITY_INSTALL=(
  "scc brew install scc"
  "jscpd npm install --global jscpd@5.4.3"
  "rust-code-analysis-cli cargo install rust-code-analysis-cli --version 0.0.25 --locked"
  "shellcheck brew install shellcheck"
  "lizard uv tool install lizard==1.26.1"
)

# --- the browser and the clone ------------------------------------------------------------------
# Whether a clone needs Chromium, and where Playwright keeps it, are doctor_browser.sh's, beside
# this file. Sourcing it defines one variable and functions and runs nothing, so this file stays
# safe to source.
# shellcheck source=/dev/null
case "${BASH_SOURCE[0]}" in
  */*) source "${BASH_SOURCE[0]%/*}/doctor_browser.sh" ;;
  *) source "./doctor_browser.sh" ;;
esac

DOCTOR_USAGE='doctor: usage: onboarding/doctor.sh [--help]'
DOCTOR_DOTTED_NUMBER='[0-9]+(\.[0-9]+)+'

# --- version comparison -------------------------------------------------------------------------

# _version_at_least <version> <floor>: 0 when version >= floor, 1 when lower. Groups are compared
# left to right as numbers; a missing group counts as 0, and leading zeros do not matter.
_version_at_least() {
  local rest_version="$1" rest_floor="$2" version_group floor_group
  while [ -n "$rest_version" ] || [ -n "$rest_floor" ]; do
    version_group="${rest_version%%.*}"
    floor_group="${rest_floor%%.*}"
    case "$rest_version" in *.*) rest_version="${rest_version#*.}" ;; *) rest_version="" ;; esac
    case "$rest_floor" in *.*) rest_floor="${rest_floor#*.}" ;; *) rest_floor="" ;; esac
    version_group="${version_group#"${version_group%%[!0]*}"}"
    floor_group="${floor_group#"${floor_group%%[!0]*}"}"
    version_group="${version_group:-0}"
    floor_group="${floor_group:-0}"
    if [ "${#version_group}" -ne "${#floor_group}" ]; then
      [ "${#version_group}" -gt "${#floor_group}" ] && return 0
      return 1
    fi
    if [ "$version_group" != "$floor_group" ]; then
      [ "$version_group" \> "$floor_group" ] && return 0
      return 1
    fi
  done
  return 0
}

# --- discovery and the version query -------------------------------------------------------------

# _find_executable <label> <search-path>: sets found_path to the first executable regular file
# named <label>, searching <search-path> in order. An empty component means the current directory,
# as in a shell.
_find_executable() {
  local label="$1" remaining="${2-}:" directory
  while [ -n "$remaining" ]; do
    directory="${remaining%%:*}"
    remaining="${remaining#*:}"
    [ -n "$directory" ] || directory="."
    if [ -f "$directory/$label" ] && [ -x "$directory/$label" ]; then
      found_path="$directory/$label"
      return 0
    fi
  done
  return 1
}

# _read_version <executable>: sets version to the first dotted number on the first stdout line of
# `<executable> --version`. Fails when the query fails or that line holds no dotted number.
# stderr is discarded: it is never part of the answer and never part of the report.
_read_version() {
  local executable="$1" output status=0 first_line
  output="$("$executable" --version 2>/dev/null </dev/null)" || status=$?
  [ "$status" -eq 0 ] || return 1
  first_line="${output%%$'\n'*}"
  [[ "$first_line" =~ $DOCTOR_DOTTED_NUMBER ]] || return 1
  version="${BASH_REMATCH[0]}"
}

# _read_pinned_version <executable>: sets version to every x.y.z number in the stdout of
# `<executable> --version`, space-separated, as the code-quality step reads it
# (core/tools/kensai/adapters/code_quality/process.py, require_version). Fails when the query fails.
_read_pinned_version() {
  local executable="$1" output status=0 rest found=""
  output="$("$executable" --version 2>/dev/null </dev/null)" || status=$?
  [ "$status" -eq 0 ] || return 1
  rest="$output"
  while [[ "$rest" =~ (^|[^0-9A-Za-z_])([0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z_.-]+)?) ]]; do
    found="${found:+$found }${BASH_REMATCH[2]}"
    rest="${rest#*"${BASH_REMATCH[2]}"}"
  done
  version="$found"
}

# _quality_install <label>: sets install to the command that installs the analyzer <label>.
_quality_install() {
  local entry
  install=""
  for entry in "${DOCTOR_QUALITY_INSTALL[@]}"; do
    if [ "${entry%% *}" = "$1" ]; then
      install="${entry#* }"
      return 0
    fi
  done
  return 1
}

# --- the report and --help ---------------------------------------------------------------------

# _is_agent_command <label>: 0 when <label> is one of the coding-agent commands.
_is_agent_command() {
  local command
  for command in "${DOCTOR_AGENT_COMMANDS[@]}"; do
    [ "$command" = "$1" ] && return 0
  done
  return 1
}

# _report <search-path> <clone-root> <browsers-folder>: each group's heading when the group changes,
# one line per tool in inventory order whatever an earlier tool returned, and the verdict. Returns
# 1 only when a required tool is missing or too old, or no coding-agent command is present: the
# browser's and every other group's results never reach the return.
# found_path and version are set by the helpers above, in this function's scope.
_report() {
  local search_path="$1" clone_folder="$2" browsers_folder="$3"
  local entry rest group label floor found_path version current_group=""
  local needs_browser=1 required_gap=0 agent_present=1
  if _needs_browser "$clone_folder"; then
    needs_browser=0
  fi
  for entry in "${DOCTOR_INVENTORY[@]}"; do
    group="${entry%% *}"
    rest="${entry#* }"
    label="${rest%% *}"
    floor="${rest#* }"
    if [ "$group" != "$current_group" ]; then
      case "$group" in
        required) echo "Required:" ;;
        product) echo "Needed by the product:" ;;
        quality) echo "Needed by the code-quality step:" ;;
        optional) echo "Optional:" ;;
      esac
      current_group="$group"
    fi
    if [ "$floor" = "none" ]; then
      if [ "$needs_browser" -eq 0 ]; then
        _report_browser "$browsers_folder" || true
      fi
      continue
    fi
    if [ "$group" = "quality" ]; then
      if ! _find_executable "$label" "$search_path"; then
        echo "$label: missing"
      elif _read_pinned_version "$found_path" && [ "$version" = "$floor" ]; then
        echo "$label: present ($version)"
      else
        echo "$label: wrong version (${version:-unreadable}, needs exactly $floor)"
      fi
      continue
    fi
    if ! _find_executable "$label" "$search_path"; then
      echo "$label: missing"
    elif ! _read_version "$found_path"; then
      echo "$label: too old (version unreadable, needs $floor or later)"
    elif _version_at_least "$version" "$floor"; then
      echo "$label: present ($version)"
      if [ "$group" = "required" ] && _is_agent_command "$label"; then
        agent_present=0
      fi
      continue
    else
      echo "$label: too old ($version, needs $floor or later)"
    fi
    if [ "$group" = "required" ] && ! _is_agent_command "$label"; then
      required_gap=1
    fi
  done
  if [ "$required_gap" -eq 0 ] && [ "$agent_present" -eq 0 ]; then
    echo "Verdict: ready — the required tools are present."
    return 0
  fi
  echo "Verdict: not ready — a required tool is missing or too old."
  return 1
}

_help() {
  local entry rest floor install
  echo 'usage: onboarding/doctor.sh [--help]'
  echo
  echo "Checks whether this machine has the tools kensaiapp runs on, in four groups, each tool at its minimum version, and each code-quality analyzer at its pinned version."
  echo "Required: uv, git, and a coding-agent command, claude (Claude Code) or codex (Codex); one of the two is enough."
  echo "Needed by the product: podman and tart; and chromium, the browser a product's behaviour scenarios open, listed only when a project in this clone has behaviour scenarios."
  echo "Needed by the code-quality step: scc, jscpd, rust-code-analysis-cli, shellcheck and lizard, the analyzers a walk's code-quality step runs; it halts on one that is missing or at another version."
  echo "Optional: osv-scanner, semgrep and gitleaks, the security step's scanners. Node is needed to run kensaiapp's tests and any JavaScript or TypeScript product's tests."
  echo "Prints each group's name, then one line per tool: present, missing or too old; chromium reads present or missing; an analyzer reads present, missing or wrong version."
  echo "Ends with a verdict line: ready, or not ready when a required tool is missing or too old."
  echo "A tool is checked where your PATH finds it first, so a tool outside your PATH is reported missing."
  echo "Nothing is installed, upgraded or changed."
  echo "Exits 0 when the required tools are present, 1 when a required tool is missing or too old, and 2 for any argument other than --help."
  echo
  echo 'Minimum versions:'
  for entry in "${DOCTOR_INVENTORY[@]}"; do
    rest="${entry#* }"
    floor="${rest#* }"
    [ "${entry%% *}" = "quality" ] && continue
    [ "$floor" = "none" ] || echo "${rest%% *}: $floor"
  done
  echo
  echo 'Pinned analyzers, and how to install each on a Mac:'
  for entry in "${DOCTOR_INVENTORY[@]}"; do
    [ "${entry%% *}" = "quality" ] || continue
    rest="${entry#* }"
    _quality_install "${rest%% *}"
    echo "${rest%% *}: ${rest#* } — $install"
  done
}

# Argument dispatch comes before any query: only no arguments, or exactly --help, is accepted.
# doctor_main is the one function that reads the environment: PATH, PLAYWRIGHT_BROWSERS_PATH,
# OSTYPE, HOME and XDG_CACHE_HOME, and its own path for the clone it belongs to.
doctor_main() {
  local clone_root browsers
  if [ "$#" -eq 0 ]; then
    _clone_root_of "${BASH_SOURCE[0]}"
    _browsers_folder "${PLAYWRIGHT_BROWSERS_PATH-}" "${OSTYPE-}" "${HOME-}" "${XDG_CACHE_HOME-}"
    _report "${PATH-}" "$clone_root" "$browsers"
    return
  fi
  if [ "$#" -eq 1 ] && [ "$1" = "--help" ]; then
    _help
    return 0
  fi
  echo "$DOCTOR_USAGE" >&2
  return 2
}

# Run only when executed, never when sourced (see WHY THIS EXISTS).
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -euo pipefail
  doctor_main "$@"
  exit $?
fi
