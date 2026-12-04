#!/usr/bin/env bash
#
# doctor.sh — reports whether this machine has the tools kensaiapp runs on, each at its minimum
# version, sorted into three groups: Required (uv, git, and a coding-agent command, claude or
# codex), Needed by the product (podman, tart, and the Chromium a project's behaviour scenarios
# open through Playwright) and Optional (the security step's three scanners, and Node, which runs
# tests). It exits 1 only when a required tool is missing or too old.
#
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
# single spaces. <group> is `required`, `product` or `optional`, contiguous in that order, so each
# tool is in exactly one group. <floor> is a dotted version, or `none` for the browser. A minimum is
# the oldest release that has what kensaiapp relies on. It is not the version this Mac happens to
# have, and not raised to turn a present tool into a failure.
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

# --- the browser: Chromium for Playwright -------------------------------------------------------
# The Behave starter's browser way in (core/templates/behave-starter/features/browser_way_in.py)
# opens headless Chromium through Playwright, so a clone with a project whose card reads
# `**Behave:** behave` needs the browser, and the doctor lists it for that clone only. uv.lock does
# not carry it: the command below, run inside a .behave folder, puts it in Playwright's browser
# folder. That folder is PLAYWRIGHT_BROWSERS_PATH when set, else Playwright's default, the user's
# cache folder (core/tools/empty_home.py's _playwright_browsers names the same three places). A
# headless launch uses the chromium_headless_shell build, so that build is what counts as present.
# Whether the system libraries Chromium loads are there is not checked: the browser way in names
# them when they are missing.
DOCTOR_BROWSER_INSTALL='uv run --locked playwright install chromium'

DOCTOR_USAGE='doctor: usage: onboarding/doctor.sh [--help]'
DOCTOR_DOTTED_NUMBER='[0-9]+(\.[0-9]+)+'
DOCTOR_BLANKS=$' \t'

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

# --- the clone and its cards ---------------------------------------------------------------------

# _dir_of <path>: sets dir to the folder holding <path>, from the text of the path alone, so the
# same clone reads the same whatever the working directory. A path with no `/` lies in `.`.
_dir_of() {
  local path="$1"
  case "$path" in
    */*)
      dir="${path%/*}"
      [ -n "$dir" ] || dir="/"
      ;;
    *) dir="." ;;
  esac
}

# _clone_root_of <doctor-path>: sets clone_root to the folder above the folder holding the doctor.
# The path is never resolved, so a doctor linked into another clone reports on that clone.
_clone_root_of() {
  local dir
  _dir_of "$1"
  case "$dir" in
    .) clone_root=".." ;;
    ..) clone_root="../.." ;;
    /) clone_root="/" ;;
    *)
      _dir_of "$dir"
      clone_root="$dir"
      ;;
  esac
}

# _needs_browser <clone-root>: 0 when at least one `<clone-root>/system/projects/*/project.md` needs
# a browser, 1 otherwise. The first line of a card that begins with `**Behave:**` decides it: its
# value, the rest of the line cut at the first `<!--` and trimmed of spaces and tabs, must be
# exactly `behave`. A card with no such line, an empty value, `none — <reason>` or the stamped
# unmade call `behave | none — <reason>` needs none. Anything that is not a readable regular file is
# no card, so an unmatched glob and a missing folder both read as no project. Bash builtins only.
_needs_browser() {
  local card line value
  for card in "$1"/system/projects/*/project.md; do
    [ -f "$card" ] && [ -r "$card" ] || continue
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in
        '**Behave:**'*)
          value="${line#'**Behave:**'}"
          value="${value%%'<!--'*}"
          value="${value#"${value%%[!$DOCTOR_BLANKS]*}"}"
          value="${value%"${value##*[!$DOCTOR_BLANKS]}"}"
          [ "$value" = "behave" ] && return 0
          break
          ;;
      esac
    done < "$card"
  done
  return 1
}

# _browsers_folder <browsers-override> <ostype> <home> <xdg-cache-home>: sets browsers to
# Playwright's browser folder, from its arguments alone.
_browsers_folder() {
  local override="$1" ostype="$2" home="$3" xdg_cache_home="$4"
  if [ -n "$override" ]; then
    browsers="$override"
  else
    case "$ostype" in
      darwin*) browsers="$home/Library/Caches/ms-playwright" ;;
      *) browsers="${xdg_cache_home:-$home/.cache}/ms-playwright" ;;
    esac
  fi
}

# _report_browser <browsers-folder>: one line for Chromium; 0 when a headless build is in the
# folder.
_report_browser() {
  local build
  for build in "$1"/chromium_headless_shell-*; do
    if [ -d "$build" ]; then
      echo "chromium: present"
      return 0
    fi
  done
  echo "chromium: missing (run once, inside a .behave folder: $DOCTOR_BROWSER_INSTALL)"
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
  local entry rest floor
  echo 'usage: onboarding/doctor.sh [--help]'
  echo
  echo "Checks whether this machine has the tools kensaiapp runs on, in three groups, each tool at its minimum version."
  echo "Required: uv, git, and a coding-agent command, claude (Claude Code) or codex (Codex); one of the two is enough."
  echo "Needed by the product: podman and tart; and chromium, the browser a product's behaviour scenarios open, listed only when a project in this clone has behaviour scenarios."
  echo "Optional: osv-scanner, semgrep and gitleaks, the security step's scanners. Node is needed to run kensaiapp's tests and any JavaScript or TypeScript product's tests."
  echo "Prints each group's name, then one line per tool: present, missing or too old; chromium reads present or missing."
  echo "Ends with a verdict line: ready, or not ready when a required tool is missing or too old."
  echo "A tool is checked where your PATH finds it first, so a tool outside your PATH is reported missing."
  echo "Nothing is installed, upgraded or changed."
  echo "Exits 0 when the required tools are present, 1 when a required tool is missing or too old, and 2 for any argument other than --help."
  echo
  echo 'Minimum versions:'
  for entry in "${DOCTOR_INVENTORY[@]}"; do
    rest="${entry#* }"
    floor="${rest#* }"
    [ "$floor" = "none" ] || echo "${rest%% *}: $floor"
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
