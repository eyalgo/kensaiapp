#!/usr/bin/env bash
#
# setup.sh — checks this system and this clone, and sets the clone up, in one of two forms. The
# interactive form, on a Mac, asks before each change: the tools kensaiapp runs on, the providers
# file, the commit hooks, the tools a project in the clone needs, the scanners, Node, the journey
# server and the telemetry package. It ends in one of three ways: set up, set up without the parts
# you said no to, or stopped. The unattended form, started with --unattended on a Mac or on Linux,
# is for a run with no one to answer, such as in CI: it asks nothing, reads no input and installs
# nothing. It ends in one of two ways: finished, naming what it did not install or add, or stopped.
#
# Version: 1.0.0 — checks this Mac and this clone, asks before each change and sets the clone up, in one fixed order
#
# USAGE
#   /bin/bash onboarding/setup.sh                the interactive form, on a Mac
#   /bin/bash onboarding/setup.sh --unattended   the unattended form, on a Mac or on Linux
#   Both are run from the clone's root. --unattended is the one argument the script takes, and no
#   environment variable stands in for it. Any other argument, or more than one, prints a usage line
#   to stderr and exits 2. A system the form does not run on, or a working directory that is not the
#   clone's root, ends stopped. Exit 0 means the run reached its end (interactive: set up, or set up
#   without the parts said no to; unattended: finished), 1 means stopped, 2 means a usage error.
#   In the interactive form every change waits for a yes read from standard input. An input that has
#   ended is not a no: at the next question the run stops, and names the unattended form. In the
#   unattended form a required tool missing or too old stops the run before any change; otherwise it
#   writes .providers.toml from the example when the clone has none, and switches on the commit
#   hooks where the interactive form would ask to. In neither form does a change write over a file
#   the clone already holds.
#
# WHY THIS EXISTS
#   A clone's setup took six steps by hand, each written down in a different place. The interactive
#   form walks them in one fixed order and asks before each. It builds its report by running the
#   doctor's own report function, so every tool's group and state are the doctor's by construction,
#   and it holds no list of tools of its own.
#
#   CI and the release suite have no one to answer. The unattended form gives them a run that prints
#   the same report and never waits for an answer, and a rule the two forms share runs in the same
#   function for both. An ended input in the interactive form is a stop and not a no, so a run whose
#   answers ran out is never reported as one that declined: exit 0 means the run reached its end, 1
#   that it stopped, and 2 that its arguments were wrong.
#
#   Bash 3.2 and builtins only, started as `/bin/bash <path>`: the script has to run on a Mac that
#   lacks every tool it is there to install, so it relies on none of them. `set -euo pipefail` sits
#   under the run-directly guard at the bottom, not at the top, because this file is also sourced
#   (a test sources it to call one function), and a sourced `set -e` would change the options of
#   whatever sourced it.
#
#   The doctor is sourced from the folder this file is in, taken from this file's path as given and
#   never resolved, so a script linked into another clone reads that clone's doctor.
#
#   Bash 3.2 has no associative arrays, and under `set -u` it takes an empty array's expansion for an
#   unset variable. The lists below are indexed arrays, and a function reads one by name through an
#   indirect expansion guarded for the empty case.

# --- the doctor ----------------------------------------------------------------------------------
# shellcheck source=/dev/null
case "${BASH_SOURCE[0]}" in
  */*) source "${BASH_SOURCE[0]%/*}/doctor.sh" ;;
  *) source "./doctor.sh" ;;
esac

# --- the state a run keeps ----------------------------------------------------------------------
# Five lists, kept as the run goes. Each entry is the text of one line, less its leading "- ". Only
# the unattended form writes the last: what it did not install or add, with the reason.
SETUP_CHANGED=()
SETUP_KEPT=()
SETUP_DECLINED=()
SETUP_NOT_ASKED=()
SETUP_LEFT_OUT=()
# The required tools the unattended form found missing or too old, one line of its stop each.
SETUP_REQUIRED_GAPS=()
SETUP_STOPPED=0
# 1 when the run is the unattended form. Assigned here without a condition and changed only by the
# argument check, never read through a ${...:-} default, so no environment variable can start the
# form.
SETUP_UNATTENDED=0
SETUP_STOP_MESSAGE=""
SETUP_STOP_NEXT=""
SETUP_STOP_AFTER_REPORT=0
SETUP_INPUT_ENDED=0
SETUP_HOME=""
SETUP_BROWSERS=""
# The survey: one entry per tool the doctor's report printed, in its order, in parallel arrays.
# A state is present, missing or too_old.
SETUP_TOOL_GROUPS=()
SETUP_TOOL_LABELS=()
SETUP_TOOL_STATES=()
SETUP_TOOL_VERSIONS=()
SETUP_TOOL_MINIMUMS=()
SETUP_JOURNEY_STATE="missing"
SETUP_JOURNEY_AGENT=""
SETUP_TELEMETRY_STATE="missing"
SETUP_REPORT_TEXT=""
SETUP_JOURNEY_LABEL="journey server"
SETUP_TELEMETRY_LABEL="telemetry package"
SETUP_OPENING="Checking this Mac for the tools kensaiapp needs, and this clone for the parts it can add. Nothing changes unless you answer yes."
# The unattended form's own opening: it waits for no answer, and it runs on Linux too.
SETUP_UNATTENDED_OPENING="Checking this system for the tools kensaiapp needs, and this clone for the parts it can add. This run is unattended: it asks nothing and installs nothing. The only changes it can make are writing the providers file, .providers.toml, when the clone has none, and switching on the commit hooks when no hooks are set up."
SETUP_ROOT=""
SETUP_AGENT_COMMAND="claude"
SETUP_BREW=""
SETUP_PREFIX=""
SETUP_HOSTTYPE=""
SETUP_SHELL=""
SETUP_START_PATH=""
SETUP_SHELL_LINE_DONE=0
# The change a copy of the example providers file is named by, in either form.
SETUP_COPIED_PROVIDERS_CHANGE="Wrote .providers.toml as a copy of .providers.toml.example"
SETUP_CODEX_PROVIDERS_CHANGE="Wrote .providers.toml: Codex wherever a step can run on it, and Claude Code for any step that runs only on Claude Code"
# The Codex choice's stop on an example that holds no statement of its Claude-only entries, or more
# than one. Each %s of the next-step line takes the command that runs the script again.
SETUP_NO_STATEMENT_MESSAGE="Setup stopped: .providers.toml was not written. The Codex choice reads the list of entries that run only on Claude Code from .providers.toml.example. The script found no such list there, or more than one."
SETUP_NO_STATEMENT_NEXT="Next: make .providers.toml.example say, in one list, which of its entries run only on Claude Code, then run %s again. Or run %s again and pick another choice."
# The fixed form of the example providers file's statement of the entries that run only on Claude:
# its heading line, and what each of the item lines directly under it starts with.
SETUP_CLAUDE_ONLY_HEADING="# Entries that run only on Claude:"
SETUP_CLAUDE_ONLY_ITEM="#   - "
SETUP_INSTALLER_URL="https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
SETUP_SCRIPT_COMMAND="/bin/bash onboarding/setup.sh"
# The one argument the script takes, the whole command that names that form, and the command that
# runs this run's own form again. Every line that names the unattended form expands these, so its
# spelling cannot drift between lines (CP-969).
SETUP_UNATTENDED_ARGUMENT="--unattended"
SETUP_UNATTENDED_COMMAND="$SETUP_SCRIPT_COMMAND $SETUP_UNATTENDED_ARGUMENT"
SETUP_RUN_COMMAND="$SETUP_SCRIPT_COMMAND"
SETUP_USAGE="setup: usage: $SETUP_SCRIPT_COMMAND [$SETUP_UNATTENDED_ARGUMENT] (the one argument it takes is $SETUP_UNATTENDED_ARGUMENT, which asks nothing and installs nothing)"
# What a question ends in, one for every yes-or-no question and one for every question with numbered
# choices: the shared start of those prompts, which a test counts in standard output to know how
# many questions a run asked, without copying a sentence.
SETUP_CUE_YES_NO="[y/N]"
SETUP_CUE_CHOICE="Answer 1, 2"

# --- reading a list by name -----------------------------------------------------------------------

# _setup_print_list <array-name>: one "- <entry>" line per entry. The `${!ref+…}` form keeps an empty
# array from reading as unset under `set -u` in bash 3.2.
_setup_print_list() {
  local ref="$1[@]" entry
  set -- ${!ref+"${!ref}"}
  for entry in "$@"; do
    echo "- $entry"
  done
}

# _setup_count_of <array-name>: sets setup_count to the number of entries.
_setup_count_of() {
  local ref="$1[@]"
  set -- ${!ref+"${!ref}"}
  setup_count=$#
}

# --- what the ending names -------------------------------------------------------------------------

# setup_experience_skills <clone-root>: sets setup_skills to the names of the folders matching
# <clone-root>/skills/*/.claude/skills/experience-*, joined with ", ", found now and never listed
# here, so a new experience skill needs no edit to this file.
setup_experience_skills() {
  local folder
  setup_skills=""
  for folder in "$1"/skills/*/.claude/skills/experience-*; do
    [ -d "$folder" ] || continue
    if [ -n "$setup_skills" ]; then
      setup_skills="$setup_skills, ${folder##*/}"
    else
      setup_skills="${folder##*/}"
    fi
  done
}

# _setup_agent_name <command>: sets setup_agent_name to how the person reads that command.
_setup_agent_name() {
  case "$1" in
    codex) setup_agent_name="Codex" ;;
    *) setup_agent_name="Claude Code" ;;
  esac
}

# --- the answers ---------------------------------------------------------------------------------------
# These two functions are the only place a question is printed. Every answer is one line read from
# standard input with the `read` builtin. An input that has ended is not an answer: the first read
# that finds it ended records the stop (CP-983), and every question asked after that returns 2, "no
# one to answer", without printing anything. Each place that asks a question turns a 2 into the
# run's stop.

# _setup_no_one_to_answer: records the stop for a question that has no answer to come. The stop is
# recorded once, whichever question reaches it first, and it names the unattended form.
_setup_no_one_to_answer() {
  if [ "$SETUP_STOPPED" -eq 1 ]; then
    return 0
  fi
  setup_stop 1 "Next: run $SETUP_SCRIPT_COMMAND where you can answer its questions, or run $SETUP_UNATTENDED_COMMAND." \
    "Setup stopped: the script has a question to ask, but its input has ended, so no answer will come."$'\n'"To set up with no one to answer, use the unattended run, which asks nothing and installs nothing."
}

# _setup_read_answer: sets setup_answer to the next line of standard input and returns 0. Returns 1,
# leaving the answer empty, when the input has ended: before this read, or at it with nothing to
# read. A last line with no newline is still an answer, and it ends the input. The builtin's own
# message on a closed input is discarded, so it does not stand beside the stop's words.
_setup_read_answer() {
  setup_answer=""
  if [ "$SETUP_INPUT_ENDED" -eq 1 ]; then
    return 1
  fi
  if IFS= read -r setup_answer 2>/dev/null; then
    # A terminal shows the person's own newline; a pipe shows none, so the prompt's line is ended.
    [ -t 0 ] || echo
    return 0
  fi
  SETUP_INPUT_ENDED=1
  echo
  [ -n "$setup_answer" ]
}

# _setup_say <line>...: prints the lines that lead into a question (what the change is, what it
# does and why), one per argument, only while the input lasts. They are part of the question, and
# once the input has ended no question is printed (CP-958).
_setup_say() {
  local line
  if [ "$SETUP_INPUT_ENDED" -eq 1 ]; then
    return 0
  fi
  for line in "$@"; do
    echo "$line"
  done
}

# setup_ask_yes_no <question>: prints the question, then the cue, and reads one line. Returns 0 for
# `y` or `yes` in any case, 1 for every other line, an empty one included, and 2 when the input has
# ended, which records the stop.
setup_ask_yes_no() {
  if [ "$SETUP_INPUT_ENDED" -eq 1 ]; then
    _setup_no_one_to_answer
    return 2
  fi
  printf '%s %s ' "$1" "$SETUP_CUE_YES_NO"
  if ! _setup_read_answer; then
    _setup_no_one_to_answer
    return 2
  fi
  case "$setup_answer" in
    [yY] | [yY][eE][sS]) return 0 ;;
    *) return 1 ;;
  esac
}

# _setup_choice_prompt <count>: sets setup_prompt to "Answer 1, 2 or 3: " for three choices.
_setup_choice_prompt() {
  local count="$1" index=1 numbers=""
  while [ "$index" -lt "$count" ]; do
    numbers="$numbers${numbers:+, }$index"
    index=$((index + 1))
  done
  setup_prompt="Answer $numbers or $count: "
}

# setup_ask_choice <question> <choice>...: prints the question and the choices numbered from 1, the
# last always the no, and reads a number. An answer that is not one of the numbers asks again,
# unless it was the input's last line, which leaves no read after it. Returns 0 with setup_choice
# set to the number chosen, or 2 when the input has ended, which records the stop and leaves
# setup_choice at the last choice.
setup_ask_choice() {
  local question="$1" count index choice
  shift
  count=$#
  setup_choice=$count
  if [ "$SETUP_INPUT_ENDED" -eq 1 ]; then
    _setup_no_one_to_answer
    return 2
  fi
  echo "$question"
  while :; do
    index=1
    for choice in "$@"; do
      echo "$index) $choice"
      index=$((index + 1))
    done
    _setup_choice_prompt "$count"
    printf '%s' "$setup_prompt"
    if ! _setup_read_answer; then
      _setup_no_one_to_answer
      return 2
    fi
    case "$setup_answer" in
      [1-9] | [1-9][0-9])
        if [ "$setup_answer" -le "$count" ]; then
          setup_choice=$setup_answer
          return 0
        fi
        ;;
    esac
    if [ "$SETUP_INPUT_ENDED" -eq 1 ]; then
      _setup_no_one_to_answer
      return 2
    fi
    echo "That is not one of the choices."
  done
}

# --- the report and the survey ---------------------------------------------------------------------------

# setup_tool_state <label>: sets setup_state, setup_version and setup_minimum from the last survey.
# Returns 1 when the doctor's report held no such tool.
setup_tool_state() {
  local index=0
  while [ "$index" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    if [ "${SETUP_TOOL_LABELS[$index]}" = "$1" ]; then
      setup_state="${SETUP_TOOL_STATES[$index]}"
      setup_version="${SETUP_TOOL_VERSIONS[$index]}"
      setup_minimum="${SETUP_TOOL_MINIMUMS[$index]}"
      return 0
    fi
    index=$((index + 1))
  done
  return 1
}

# _setup_note_tool <group> <label> <rest-of-line>: reads one tool's state from the text the doctor
# printed after its label, `present (<version>)`, `missing…` or `too old (<version>, needs <floor> or
# later)`, and appends it to the survey.
_setup_note_tool() {
  local group="$1" label="$2" rest="$3" state="missing" tool_version="" minimum="" inner
  case "$rest" in
    present*)
      state="present"
      case "$rest" in
        "present ("*)
          tool_version="${rest#present (}"
          tool_version="${tool_version%)}"
          ;;
      esac
      ;;
    "too old"*)
      state="too_old"
      inner="${rest#too old (}"
      inner="${inner%)}"
      tool_version="${inner%%, needs *}"
      minimum="${inner##*needs }"
      minimum="${minimum% or later}"
      ;;
  esac
  SETUP_TOOL_GROUPS+=("$group")
  SETUP_TOOL_LABELS+=("$label")
  SETUP_TOOL_STATES+=("$state")
  SETUP_TOOL_VERSIONS+=("$tool_version")
  SETUP_TOOL_MINIMUMS+=("$minimum")
}

# _setup_journey_server_state: sets SETUP_JOURNEY_STATE to present when a coding-agent command the
# report shows present reports the server registered, run at the clone's root. A command that is not
# present is not asked. `mcp get` starts no session and no agent run.
_setup_journey_server_state() {
  local setup_state setup_version setup_minimum
  SETUP_JOURNEY_STATE="missing"
  SETUP_JOURNEY_AGENT=""
  if setup_tool_state claude && [ "$setup_state" = "present" ] \
    && (cd "$SETUP_ROOT" && "$SETUP_CLAUDE" mcp get kensaiapp) >/dev/null 2>&1 </dev/null; then
    SETUP_JOURNEY_STATE="present"
    SETUP_JOURNEY_AGENT="claude"
  elif setup_tool_state codex && [ "$setup_state" = "present" ] \
    && (cd "$SETUP_ROOT" && "$SETUP_CODEX" mcp get kensaiapp) >/dev/null 2>&1 </dev/null; then
    SETUP_JOURNEY_STATE="present"
    SETUP_JOURNEY_AGENT="codex"
  fi
}

# _setup_telemetry_state: sets SETUP_TELEMETRY_STATE to present when the package's dist-info is in the
# home folder's virtual environment. A plain file test, no process.
_setup_telemetry_state() {
  local folder
  SETUP_TELEMETRY_STATE="missing"
  for folder in "$SETUP_HOME"/.kensaiapp/venv/lib/python*/site-packages/ka_telemetry-*.dist-info; do
    if [ -d "$folder" ]; then
      SETUP_TELEMETRY_STATE="present"
    fi
  done
}

# setup_survey: runs the doctor's own report against the run's PATH, reads each tool's group and state
# from its lines, and builds the text to print: the doctor's lines less its verdict, with a journey
# server line and a telemetry line after the last optional tool. It prints nothing, so it can run
# again after an install. The doctor returns 1 when a required tool is missing; that is not a stop.
setup_survey() {
  local report text line group="" label rest has_optional=0 output=""
  SETUP_TOOL_GROUPS=()
  SETUP_TOOL_LABELS=()
  SETUP_TOOL_STATES=()
  SETUP_TOOL_VERSIONS=()
  SETUP_TOOL_MINIMUMS=()
  report="$(_report "$PATH" "$SETUP_ROOT" "$SETUP_BROWSERS")" || true
  # Parameter expansion splits the text: bash 3.2 writes a here-string to a temporary file.
  text="$report"$'\n'
  while [ -n "$text" ]; do
    line="${text%%$'\n'*}"
    text="${text#*$'\n'}"
    case "$line" in
      "Verdict:"*) continue ;;
      "Required:") group="required" ;;
      "Needed by the product:") group="product" ;;
      "Optional:")
        group="optional"
        has_optional=1
        ;;
      *": "*)
        label="${line%%: *}"
        rest="${line#*: }"
        _setup_note_tool "$group" "$label" "$rest"
        ;;
    esac
    output="$output$line"$'\n'
  done
  if [ "$has_optional" -eq 0 ]; then
    output="${output}Optional:"$'\n'
  fi
  _setup_journey_server_state
  _setup_telemetry_state
  output="$output$SETUP_JOURNEY_LABEL: $SETUP_JOURNEY_STATE"$'\n'
  output="$output$SETUP_TELEMETRY_LABEL: $SETUP_TELEMETRY_STATE"
  SETUP_REPORT_TEXT="$output"
}

# --- stopping ----------------------------------------------------------------------------------------

# _setup_decline <part>: adds the part to the declined list unless it is there already, so the
# ending names each part once: Homebrew, said no to for two tools, is one part declined.
_setup_decline() {
  local entry
  for entry in ${SETUP_DECLINED[@]+"${SETUP_DECLINED[@]}"}; do
    if [ "$entry" = "$1" ]; then
      return 0
    fi
  done
  SETUP_DECLINED+=("$1")
}

# setup_stop <after-report> <next-line> <message>: marks the run stopped. <after-report> is 1 when the
# stop came after the report, so the ending also names what the run changed.
setup_stop() {
  SETUP_STOPPED=1
  SETUP_STOP_AFTER_REPORT="$1"
  SETUP_STOP_NEXT="$2"
  SETUP_STOP_MESSAGE="$3"
}

# --- the endings ---------------------------------------------------------------------------------------

# setup_ending_kind: prints stopped, unattended, declined or set_up. A stop outranks every other;
# the unattended form's end, which asks nothing and so has no part said no to, outranks the other
# two.
setup_ending_kind() {
  local setup_count
  if [ "$SETUP_STOPPED" -eq 1 ]; then
    echo "stopped"
    return 0
  fi
  if [ "$SETUP_UNATTENDED" -eq 1 ]; then
    echo "unattended"
    return 0
  fi
  _setup_count_of SETUP_DECLINED
  if [ "$setup_count" -gt 0 ]; then
    echo "declined"
  else
    echo "set_up"
  fi
}

# _setup_print_changes: what the run changed, or that it changed nothing.
_setup_print_changes() {
  local setup_count
  _setup_count_of SETUP_CHANGED
  if [ "$setup_count" -eq 0 ]; then
    echo "This run changed nothing."
    return 0
  fi
  echo "Changed by this run:"
  _setup_print_list SETUP_CHANGED
}

# _setup_print_closing_blocks: the changes, kept, not-asked-about and left-out blocks, then the next
# steps. The last line it prints is the run's last line.
_setup_print_closing_blocks() {
  local setup_count setup_skills setup_agent_name
  echo
  _setup_print_changes
  _setup_count_of SETUP_KEPT
  if [ "$setup_count" -gt 0 ]; then
    echo
    echo "Kept as it was:"
    _setup_print_list SETUP_KEPT
  fi
  _setup_count_of SETUP_NOT_ASKED
  if [ "$setup_count" -gt 0 ]; then
    echo
    echo "Not asked about:"
    _setup_print_list SETUP_NOT_ASKED
  fi
  _setup_count_of SETUP_LEFT_OUT
  if [ "$setup_count" -gt 0 ]; then
    echo
    echo "Not installed or added by this unattended run:"
    _setup_print_list SETUP_LEFT_OUT
  fi
  echo
  _setup_agent_name "$SETUP_AGENT_COMMAND"
  setup_experience_skills "$SETUP_ROOT"
  if [ -n "$setup_skills" ]; then
    echo "Next steps:"
    echo "- The experience skills, $setup_skills, set how every product in this clone looks and sounds. Ask $setup_agent_name to run them when you start your first product."
  fi
  echo "Next: run $SETUP_AGENT_COMMAND in $SETUP_ROOT and ask it to set up a project."
}

# setup_ending: prints the ending the state leads to and returns its status: 0 for set up, declined
# and unattended, 1 for stopped. It starts no agent run and runs no skill.
setup_ending() {
  case "$(setup_ending_kind)" in
    stopped)
      echo "$SETUP_STOP_MESSAGE"
      if [ "$SETUP_STOP_AFTER_REPORT" -eq 1 ]; then
        echo
        _setup_print_changes
      fi
      echo "$SETUP_STOP_NEXT"
      return 1
      ;;
    declined)
      echo "Setup finished, without the parts you said no to."
      echo "You said no to:"
      _setup_print_list SETUP_DECLINED
      echo "Run $SETUP_SCRIPT_COMMAND again to add any of them."
      _setup_print_closing_blocks
      ;;
    unattended)
      echo "Setup finished, unattended. Every tool kensaiapp requires is on this system."
      _setup_print_closing_blocks
      ;;
    *)
      echo "This clone is set up."
      _setup_print_closing_blocks
      ;;
  esac
  return 0
}

# --- the install call and the required tools ------------------------------------------------------------
# What a failed change says after its own line, and the next step: the run keeps every change it made
# and a second run resumes (CP-946).
SETUP_RESUMES="Running the script again resumes from here."

# setup_brew_package <brewfile> <label>: sets setup_package to the name `brew install` takes for the
# tool <label>: the `brew` or `cask` line of the Brewfile whose last `/` component is the label, with
# `claude` paired to `claude-code`; a label the Brewfile does not carry installs as itself.
setup_brew_package() {
  local brewfile="$1" label="$2" wanted="$2" line name
  setup_package="$label"
  if [ "$label" = "claude" ]; then
    wanted="claude-code"
  fi
  [ -f "$brewfile" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      'brew "'* | 'cask "'*)
        name="${line#*\"}"
        name="${name%%\"*}"
        if [ "${name##*/}" = "$wanted" ]; then
          setup_package="$name"
          return 0
        fi
        ;;
    esac
  done <"$brewfile"
  return 0
}

# _setup_tool_name <label>: sets setup_tool_name to how the person reads the tool's name.
_setup_tool_name() {
  case "$1" in
    claude) setup_tool_name="Claude Code" ;;
    codex) setup_tool_name="Codex" ;;
    podman) setup_tool_name="Podman" ;;
    tart) setup_tool_name="Tart" ;;
    chromium) setup_tool_name="Chromium" ;;
    node) setup_tool_name="Node" ;;
    *) setup_tool_name="$1" ;;
  esac
}

# --- Homebrew --------------------------------------------------------------------------------------------

# _setup_stop_failed <line>: records a failed change: the line, then that the next run resumes. The
# run keeps every change it made (CP-946).
_setup_stop_failed() {
  setup_stop 1 "Next: fix the problem above, then run $SETUP_RUN_COMMAND again." "$1"$'\n'"$SETUP_RESUMES"
}

# setup_homebrew_prefix <host-type> <override>: sets setup_prefix to the override when one is set, and
# otherwise to the folder Homebrew installs into on that kind of Mac.
setup_homebrew_prefix() {
  if [ -n "${2-}" ]; then
    setup_prefix="$2"
    return 0
  fi
  case "$1" in
    arm64 | aarch64) setup_prefix="/opt/homebrew" ;;
    *) setup_prefix="/usr/local" ;;
  esac
}

# _setup_is_intel: returns 0 on an Intel Mac, where this script does not install Homebrew.
_setup_is_intel() {
  case "$SETUP_HOSTTYPE" in
    x86_64 | i386) return 0 ;;
  esac
  return 1
}

# setup_locate_brew: sets SETUP_BREW to the first `brew` on the run's PATH, else to `<prefix>/bin/brew`
# when that is an executable file, and returns 1 when Homebrew is missing. Homebrew found at its prefix
# puts `<prefix>/bin` at the front of the run's own PATH, so the tools it installs are found.
setup_locate_brew() {
  local found_path
  if [ -n "$SETUP_BREW" ]; then
    return 0
  fi
  if _find_executable brew "$PATH"; then
    SETUP_BREW="$found_path"
    return 0
  fi
  if [ -f "$SETUP_PREFIX/bin/brew" ] && [ -x "$SETUP_PREFIX/bin/brew" ]; then
    SETUP_BREW="$SETUP_PREFIX/bin/brew"
    PATH="$SETUP_PREFIX/bin:$PATH"
    return 0
  fi
  return 1
}

# _setup_shell_line: sets setup_line to the line that lets a new shell find Homebrew. It is text this
# script prints or appends and never runs; its first word is written in two pieces so that no search
# of this file for that builtin finds a use of it.
_setup_shell_line() {
  local first="eva""l"
  setup_line="$first \"\$($SETUP_PREFIX/bin/brew shellenv)\""
}

# _setup_shell_file: sets setup_shell_file and setup_shell_display to the setup file of the person's
# shell, and returns 1 for a shell that is neither zsh nor bash.
_setup_shell_file() {
  case "$SETUP_SHELL" in
    */zsh)
      setup_shell_file="$SETUP_HOME/.zprofile"
      setup_shell_display="~/.zprofile"
      ;;
    */bash)
      setup_shell_file="$SETUP_HOME/.bash_profile"
      setup_shell_display="~/.bash_profile"
      ;;
    *) return 1 ;;
  esac
}

# setup_shell_line_once: asks, at most once a run, before adding Homebrew's shell line to the person's
# setup file. Not asked when the shell finds Homebrew already (brew on the PATH the script started
# with) or the file holds the exact line. A no counts as declined; a shell that is neither zsh nor bash
# is told the line and asked nothing. Returns 1 when the line could not be written.
setup_shell_line_once() {
  local found_path entry setup_line setup_shell_file setup_shell_display setup_file_text separator="" status=0
  if [ "$SETUP_SHELL_LINE_DONE" -eq 1 ]; then
    return 0
  fi
  SETUP_SHELL_LINE_DONE=1
  if _find_executable brew "$SETUP_START_PATH"; then
    return 0
  fi
  _setup_shell_line
  if ! _setup_shell_file; then
    echo
    echo "Homebrew is installed, but a new terminal window will not find it until your shell runs this line at startup. Add it to your shell's startup file:"
    echo "$setup_line"
    return 0
  fi
  if [ -f "$setup_shell_file" ]; then
    while IFS= read -r entry || [ -n "$entry" ]; do
      if [ "$entry" = "$setup_line" ]; then
        return 0
      fi
    done <"$setup_shell_file"
  fi
  _setup_say "" \
    "Homebrew is installed, but a new terminal window will not find it or the tools it installs until this line is in $setup_shell_display:" \
    "$setup_line"
  setup_ask_yes_no "Add the line to $setup_shell_display?" || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 0 ]; then
    # A file whose last line has no newline gets one first, so the line is a line of its own.
    if setup_read_file "$setup_shell_file"; then
      case "$setup_file_text" in
        "" | *$'\n') ;;
        *) separator=$'\n' ;;
      esac
    fi
    if ! printf '%s%s\n' "$separator" "$setup_line" >>"$setup_shell_file" 2>/dev/null; then
      _setup_stop_failed "Setup stopped: Homebrew's line could not be added to $setup_shell_display."
      return 1
    fi
    SETUP_CHANGED+=("Added Homebrew's line to $setup_shell_display")
  else
    echo "A new terminal window will not find Homebrew or the tools it installed. To fix that, add this line to $setup_shell_display:"
    echo "$setup_line"
    SETUP_DECLINED+=("Homebrew's line in $setup_shell_display")
  fi
  return 0
}

# _setup_homebrew_blocked <tool-name> <required> <state>: returns 0 when the tool cannot be offered
# because Homebrew is missing on an Intel Mac, where this script does not install it. A required tool
# stops the run, asking nothing and changing nothing; any other tool is named as not asked about.
_setup_homebrew_blocked() {
  local tool="$1" required="$2" state="$3" is_word="missing" install_word="installs"
  if setup_locate_brew || ! _setup_is_intel; then
    return 1
  fi
  if [ "$required" -eq 1 ]; then
    if [ "$state" = "too_old" ]; then
      is_word="too old"
      install_word="upgrades"
    fi
    setup_stop 1 "Next: install $tool yourself, then run $SETUP_SCRIPT_COMMAND again." \
      "Setup stopped: $tool is required, and it is $is_word. It $install_word with Homebrew, and this script cannot install Homebrew on an Intel Mac."
  else
    SETUP_NOT_ASKED+=("$tool: it installs with Homebrew, and this script cannot install Homebrew on an Intel Mac.")
  fi
  return 0
}

# _setup_install_homebrew: downloads Homebrew's installer and runs it through bash with the script's own
# standard input, so its password prompt reaches the person. Returns 1 when the run is stopped.
_setup_install_homebrew() {
  local text
  if ! text="$("$SETUP_CURL" -fsSL "$SETUP_INSTALLER_URL" </dev/null)"; then
    _setup_stop_failed "Setup stopped: the Homebrew installer could not be downloaded."
    return 1
  fi
  if ! "$BASH" -c "$text"; then
    _setup_stop_failed "Setup stopped: the Homebrew installer ended with an error, so Homebrew is not installed."
    return 1
  fi
  if [ ! -f "$SETUP_PREFIX/bin/brew" ] || [ ! -x "$SETUP_PREFIX/bin/brew" ]; then
    _setup_stop_failed "Setup stopped: the Homebrew installer finished, but Homebrew is not in $SETUP_PREFIX."
    return 1
  fi
  SETUP_BREW="$SETUP_PREFIX/bin/brew"
  PATH="$SETUP_PREFIX/bin:$PATH"
  SETUP_CHANGED+=("Installed Homebrew")
  return 0
}

# _setup_brew_ready <tool-name> <required> <state>: makes Homebrew available to an install the person
# said yes to. Returns 0 when it is, 1 when the run is stopped, an ended input included, and 2 when
# a tool that is not required was not installed because the person said no to Homebrew and the run
# goes on.
_setup_brew_ready() {
  local tool="$1" required="$2" status=0
  if setup_locate_brew; then
    setup_shell_line_once || return 1
    return 0
  fi
  _setup_say "" "$tool installs with Homebrew, and Homebrew is not on this Mac. Homebrew installs command-line tools on a Mac."
  setup_ask_yes_no "Install Homebrew? Its installer may ask for your Mac password." || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 1 ]; then
    if [ "$required" -eq 1 ]; then
      setup_stop 1 "Next: run $SETUP_SCRIPT_COMMAND again and answer yes to Homebrew, or install $tool yourself first." \
        "Setup stopped: $tool is required, and it installs with Homebrew, which was not installed."$'\n'"Running the script again picks up where it stopped."
      return 1
    fi
    echo "$tool was not installed, because it needs Homebrew."
    _setup_decline "$tool"
    _setup_decline "Homebrew"
    return 2
  fi
  _setup_install_homebrew || return 1
  setup_shell_line_once || return 1
  return 0
}

# setup_brew_install <label> <state> <required>: runs `brew install` for a tool the person said yes to,
# with standard input from /dev/null so the install cannot read the answers meant for this script, then
# surveys again and checks that the tool is now found first on the run's PATH and new enough. Returns 0
# when it is, and 1 when the run is stopped; the stop is recorded for the ending to print.
setup_brew_install() {
  local label="$1" state="$2" required="$3" word="install" past="Installed" done_word="installed"
  local setup_tool_name setup_package setup_state setup_version setup_minimum found_path
  _setup_tool_name "$label"
  if [ "$state" = "too_old" ]; then
    word="upgrade"
    past="Upgraded"
    done_word="upgraded"
  fi
  _setup_brew_ready "$setup_tool_name" "$required" || return $?
  setup_brew_package "$SETUP_ROOT/onboarding/Brewfile" "$label"
  set -- "$SETUP_BREW" install "$setup_package"
  if ! "$@" </dev/null; then
    _setup_stop_failed "Setup stopped: Homebrew could not $word $setup_tool_name."
    return 1
  fi
  setup_survey
  if ! setup_tool_state "$label" || [ "$setup_state" = "missing" ]; then
    _setup_stop_failed "Setup stopped: $setup_tool_name was $done_word, but this run still cannot find it."
    return 1
  fi
  if [ "$setup_state" = "too_old" ]; then
    _setup_stop_failed "Setup stopped: $setup_tool_name was upgraded, but the $setup_tool_name this Mac finds first is still $setup_version, older than $setup_minimum."
    return 1
  fi
  SETUP_CHANGED+=("$past $setup_tool_name")
  return 0
}

# _setup_required_why <label>: sets setup_why to the sentence that says why kensaiapp needs the tool,
# empty for a tool the doctor's list gains later.
_setup_required_why() {
  case "$1" in
    uv) setup_why="kensaiapp's commit hooks and the scripts that start its runs need it." ;;
    git) setup_why="kensaiapp keeps every change it makes in git." ;;
    claude) setup_why="Every kensaiapp run is a Claude Code or Codex session, so it needs one of them at a version it supports." ;;
    *) setup_why="" ;;
  esac
}

# _setup_print_too_old <tool-name> <version> <minimum>: says a tool is too old, and what kensaiapp needs.
_setup_print_too_old() {
  if [ "$2" = "version unreadable" ]; then
    _setup_say "$1 is installed, but its version could not be read, so it counts as too old. kensaiapp needs $3 or later."
  else
    _setup_say "$1 $2 is too old. kensaiapp needs $3 or later."
  fi
}

# _setup_offer_required <label>: asks about one required tool that is missing or too old and, on a yes,
# installs or upgrades it. Returns 1 when the run is stopped, by a no or by a failed change.
_setup_offer_required() {
  local label="$1" verb="Install" state version minimum codex_state="missing"
  local setup_tool_name setup_why setup_state setup_version setup_minimum status=0
  setup_tool_state "$label" || return 0
  state="$setup_state"
  version="$setup_version"
  minimum="$setup_minimum"
  if setup_tool_state codex; then
    codex_state="$setup_state"
  fi
  _setup_tool_name "$label"
  _setup_required_why "$label"
  if _setup_homebrew_blocked "$setup_tool_name" 1 "$state"; then
    return 1
  fi
  _setup_say ""
  if [ "$state" = "too_old" ]; then
    verb="Upgrade"
    _setup_print_too_old "$setup_tool_name" "$version" "$minimum"
    if [ -n "$setup_why" ]; then
      _setup_say "$setup_why"
    fi
  elif [ "$label" = "claude" ] && [ "$codex_state" = "missing" ]; then
    _setup_say "Neither Claude Code nor Codex is installed. Every kensaiapp run is a Claude Code or Codex session, so it needs one of them."
  elif [ -n "$setup_why" ]; then
    _setup_say "$setup_tool_name is missing. $setup_why"
  else
    _setup_say "$setup_tool_name is missing, and kensaiapp needs it."
  fi
  setup_ask_yes_no "$verb $setup_tool_name with Homebrew?" || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 0 ]; then
    setup_brew_install "$label" "$state" 1 || return 1
    return 0
  fi
  local still="missing"
  if [ "$state" = "too_old" ]; then
    still="too old"
  fi
  setup_stop 1 "Next: run $SETUP_SCRIPT_COMMAND again and answer yes to $setup_tool_name, or install $setup_tool_name yourself first." \
    "Setup stopped: $setup_tool_name is required, and it is still $still."$'\n'"Running the script again picks up where it stopped."
  return 1
}

# _setup_agent_present: returns 0 when any coding-agent command of the doctor's list is present.
_setup_agent_present() {
  local command setup_state setup_version setup_minimum
  for command in "${DOCTOR_AGENT_COMMANDS[@]}"; do
    if setup_tool_state "$command" && [ "$setup_state" = "present" ]; then
      return 0
    fi
  done
  return 1
}

# setup_required_tools <action>: walks the required tools in the doctor's order and hands each gap
# to <action>, a function called as `<action> <target>`. A coding-agent command is met when any one
# is present; when none is, the gap is Claude Code, handed over as `claude`, and Codex never is.
# Returns 1 when the action does, and walks no further. The interactive form's action asks to
# install the tool; the unattended form's records the gap.
setup_required_tools() {
  local action="$1" index=0 label count agent_seen=0 target setup_state setup_version setup_minimum
  local required=()
  while [ "$index" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    if [ "${SETUP_TOOL_GROUPS[$index]}" = "required" ]; then
      required+=("${SETUP_TOOL_LABELS[$index]}")
    fi
    index=$((index + 1))
  done
  count=${#required[@]}
  index=0
  while [ "$index" -lt "$count" ]; do
    label="${required[$index]}"
    index=$((index + 1))
    target="$label"
    if _is_agent_command "$label"; then
      if [ "$agent_seen" -eq 1 ] || _setup_agent_present; then
        continue
      fi
      agent_seen=1
      target="claude"
    else
      setup_tool_state "$label" || continue
      if [ "$setup_state" = "present" ]; then
        continue
      fi
    fi
    "$action" "$target" || return 1
  done
  return 0
}

# --- the providers file --------------------------------------------------------------------------------

# setup_read_file <file>: sets setup_file_text to the file's bytes, a final newline included, which
# `$(<file)` would strip. The read with an empty delimiter returns 1 at the end of the file, and that
# is the whole of it, not a failure. Returns 1 when the file cannot be read.
setup_read_file() {
  setup_file_text=""
  [ -f "$1" ] && [ -r "$1" ] || return 1
  IFS= read -r -d '' setup_file_text <"$1" || true
  return 0
}

# _setup_take_line <text>: sets setup_line to the text's first line, setup_newline to the newline
# that ended it (empty for a last line with none) and setup_rest to what follows. Parameter
# expansion splits the text, because bash 3.2 writes a here-string to a temporary file.
_setup_take_line() {
  case "$1" in
    *$'\n'*)
      setup_line="${1%%$'\n'*}"
      setup_newline=$'\n'
      setup_rest="${1#*$'\n'}"
      ;;
    *)
      setup_line="$1"
      setup_newline=""
      setup_rest=""
      ;;
  esac
}

# setup_claude_only_entries <example-text>: reads the text's statement of the entries that run only
# on Claude, and sets setup_claude_only to their names, one per line, in the statement's order; a
# heading with no items names none. Returns 1 when the text holds no heading line, or more than one.
setup_claude_only_entries() {
  local rest="$1" line headings=0 listing=0 names="" setup_line setup_newline setup_rest
  while [ -n "$rest" ]; do
    _setup_take_line "$rest"
    line="$setup_line"
    rest="$setup_rest"
    if [ "$line" = "$SETUP_CLAUDE_ONLY_HEADING" ]; then
      headings=$((headings + 1))
      listing=1
    elif [ "$listing" -eq 1 ]; then
      case "$line" in
        "$SETUP_CLAUDE_ONLY_ITEM"*) names="$names${line#"$SETUP_CLAUDE_ONLY_ITEM"}"$'\n' ;;
        *) listing=0 ;;
      esac
    fi
  done
  setup_claude_only="${names%$'\n'}"
  [ "$headings" -eq 1 ]
}

# setup_providers_text <example-text> <provider> [<claude-only-names>]: sets setup_providers_text to
# the example's text with the quoted value of every entry (`<key> = "<value>"` outside a comment or
# a table header) replaced, whatever follows the value kept. An entry whose name is among the
# newline-separated <claude-only-names> gets claude, and every other entry gets <provider>. A name
# is `<table>.<key>`, the key as written on its line, or the key alone before any table header. A
# provider of `example` leaves the text as it is.
setup_providers_text() {
  local rest="$1" provider="$2" claude_only=$'\n'"${3-}"$'\n'
  local line newline prefix remainder value name table="" out="" setup_line setup_newline setup_rest
  while [ -n "$rest" ]; do
    _setup_take_line "$rest"
    line="$setup_line"
    newline="$setup_newline"
    rest="$setup_rest"
    case "$line" in
      '#'* | '') ;;
      '['*)
        table="${line#[}"
        table="${table%%]*}."
        ;;
      *' = "'*)
        if [ "$provider" != "example" ]; then
          prefix="${line%% = \"*}"
          remainder="${line#"$prefix = \""}"
          remainder="${remainder#*\"}"
          name="$table$prefix"
          # The name is quoted inside the pattern, so a `*`, `?` or `[` in it matches only itself.
          case "$claude_only" in
            *$'\n'"$name"$'\n'*) value="claude" ;;
            *) value="$provider" ;;
          esac
          line="$prefix = \"$value\"$remainder"
        fi
        ;;
    esac
    out="$out$line$newline"
  done
  setup_providers_text="$out"
}

# setup_write_file <path> <text>: writes the text to a file that is not there yet. The write itself
# refuses an existing file, even one that appeared after the check: `noclobber` makes `>` fail, and it
# is set in a subshell so it reaches nothing else. Returns 1 and leaves the file's bytes as they were.
setup_write_file() {
  (
    set -o noclobber
    printf '%s' "$2" >"$1"
  ) 2>/dev/null
}

# _setup_keep_providers_file: returns 0, naming the providers file as kept, when the clone holds
# one: any file or link by that name, a dangling link included. Returns 1 when it holds none. Both
# forms ask here, so they cannot read "the clone holds a providers file" differently, and neither
# ever overwrites one.
_setup_keep_providers_file() {
  local file="$SETUP_ROOT/.providers.toml"
  if [ -e "$file" ] || [ -L "$file" ]; then
    SETUP_KEPT+=("The providers file, .providers.toml")
    return 0
  fi
  return 1
}

# _setup_stop_no_statement: the failed change of a Codex choice that could read no statement.
_setup_stop_no_statement() {
  local next
  printf -v next "$SETUP_NO_STATEMENT_NEXT" "$SETUP_RUN_COMMAND" "$SETUP_RUN_COMMAND"
  setup_stop 1 "$next" "$SETUP_NO_STATEMENT_MESSAGE"$'\n'"$SETUP_RESUMES"
}

# _setup_write_providers <provider> <changed-line>: writes .providers.toml from the example with
# every entry's value set to <provider> (`example` leaves the example as it is), and records
# <changed-line> as the change. For codex, and no other provider, the entries the example states run
# only on Claude are set to claude instead. Returns 1, the run stopped as a failed change, when the
# example cannot be read, holds no one statement a codex write needs, or the file cannot be written;
# a file that is there is never changed.
_setup_write_providers() {
  local provider="$1" changed="$2"
  local file="$SETUP_ROOT/.providers.toml" example="$SETUP_ROOT/.providers.toml.example"
  local setup_file_text setup_providers_text setup_claude_only=""
  if setup_read_file "$example"; then
    if [ "$provider" = "codex" ] && ! setup_claude_only_entries "$setup_file_text"; then
      _setup_stop_no_statement
      return 1
    fi
    setup_providers_text "$setup_file_text" "$provider" "$setup_claude_only"
    if setup_write_file "$file" "$setup_providers_text"; then
      SETUP_CHANGED+=("$changed")
      return 0
    fi
  fi
  _setup_stop_failed "Setup stopped: .providers.toml could not be written. If a .providers.toml is there now, the script did not change it."
  return 1
}

# setup_providers_file: when the clone has no .providers.toml, says what the file does and offers
# four choices: Claude Code for every step, Codex wherever a step can run on it, the example as it
# is, no. A file already there is never asked about and never overwritten; it is named as kept.
# Returns 1 when the write fails.
setup_providers_file() {
  local status=0
  if _setup_keep_providers_file; then
    return 0
  fi
  _setup_say "" "There is no providers file (.providers.toml). It tells kensaiapp which coding agent each step of its work goes to: Claude Code or Codex. A step that runs only on Claude Code needs Claude Code installed to run, even with the Codex choice."
  setup_ask_choice "Write it now?" \
    "Claude Code for every step" \
    "Codex wherever a step can run on it, and Claude Code for any step that runs only on Claude Code" \
    "A copy of the example file, .providers.toml.example, as it is" \
    "No, don't write it" || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  case "$setup_choice" in
    1) _setup_write_providers claude "Wrote .providers.toml: Claude Code for every step" || return 1 ;;
    2) _setup_write_providers codex "$SETUP_CODEX_PROVIDERS_CHANGE" || return 1 ;;
    3) _setup_write_providers example "$SETUP_COPIED_PROVIDERS_CHANGE" || return 1 ;;
    *) SETUP_DECLINED+=("The providers file, .providers.toml") ;;
  esac
  return 0
}

# --- the commit hooks -----------------------------------------------------------------------------------

# setup_hooks_set <root>: returns 0 when git reports a value for core.hooksPath in the clone, from any
# scope: a local value would override a global one, so a global one is kept as well.
setup_hooks_set() {
  local value
  value="$("$SETUP_GIT" -C "$1" config --get core.hooksPath </dev/null 2>/dev/null)" || true
  [ -n "$value" ]
}

# setup_has_own_hooks <root>: returns 0 when <root>/.git/hooks holds a regular file that is not a
# sample, a hook of the clone's own. A glob of builtins, never `ls`.
setup_has_own_hooks() {
  local hook
  for hook in "$1"/.git/hooks/*; do
    [ -f "$hook" ] || continue
    case "$hook" in
      *.sample) continue ;;
    esac
    return 0
  done
  return 1
}

# setup_hooks_case <root>: sets setup_hooks_case to what the clone's commit hooks are: `none` when
# <root> holds no .git at all, `linked` when .git is a file (a linked git worktree), `set` when git
# reports a core.hooksPath, `own` when the clone has hooks of its own, and `off` when none of those
# holds, the one case where switching the hooks on is offered. Both forms read it, so they cannot
# read the guards differently.
setup_hooks_case() {
  local root="$1"
  if [ ! -d "$root/.git" ]; then
    if [ -f "$root/.git" ]; then
      setup_hooks_case="linked"
    else
      setup_hooks_case="none"
    fi
  elif setup_hooks_set "$root"; then
    setup_hooks_case="set"
  elif setup_has_own_hooks "$root"; then
    setup_hooks_case="own"
  else
    setup_hooks_case="off"
  fi
}

# _setup_keep_hooks_setting: names the commit hooks setting as kept. Both forms record it here.
_setup_keep_hooks_setting() {
  SETUP_KEPT+=("The commit hooks setting")
}

# _setup_keep_own_hooks: names the clone's own hooks as kept, and why the commit hooks stay off.
# Both forms record it here.
_setup_keep_own_hooks() {
  SETUP_KEPT+=("Your own hooks in .git/hooks. kensaiapp's commit hooks stay off, because switching them on would turn yours off.")
}

# _setup_switch_hooks_on <root>: points the clone's git hooks setting at the clone's own
# core/githooks and records the change. Returns 1, the run stopped as a failed change, when git
# cannot set it.
_setup_switch_hooks_on() {
  local root="$1"
  if ! "$SETUP_GIT" -C "$root" config --local core.hooksPath "$root/core/githooks" </dev/null; then
    _setup_stop_failed "Setup stopped: the commit hooks could not be switched on."
    return 1
  fi
  SETUP_CHANGED+=("Switched the commit hooks on")
}

# setup_commit_hooks: asks before switching the clone's commit hooks on, only where <root>/.git is a
# folder (the main working tree), the setting is unset and the clone has no hooks of its own. A setting
# already set, and the clone's own hooks, are kept and named; a linked working tree is named as not
# asked about. Returns 1 when the setting could not be written.
setup_commit_hooks() {
  local root="$SETUP_ROOT" status=0 setup_hooks_case
  setup_hooks_case "$root"
  case "$setup_hooks_case" in
    none) return 0 ;;
    linked)
      SETUP_NOT_ASKED+=("The commit hooks: this folder is a linked git worktree. Run the script in the clone's main folder to switch them on.")
      return 0
      ;;
    set)
      _setup_keep_hooks_setting
      return 0
      ;;
    own)
      _setup_keep_own_hooks
      return 0
      ;;
  esac
  _setup_say "" "kensaiapp's commit hooks are off in this clone. When they are on, they check each commit's message and contents before the commit is made, so a commit that breaks kensaiapp's rules is caught before it lands."
  setup_ask_yes_no "Switch the commit hooks on?" || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 0 ]; then
    _setup_switch_hooks_on "$root" || return 1
  else
    SETUP_DECLINED+=("The commit hooks")
  fi
  return 0
}

# --- what the script reads about the clone -----------------------------------------------------------------
# A project's card is <clone>/system/projects/<name>/project.md. Where a project's checks run is the
# environment entry in § 8 of its docs/nfdr.md, the entry core/tools/gate_suite.py reads too. That reader
# is Python and needs uv, so this file mirrors it in builtins.
# The span that states it, and the group of its value.
SETUP_ENVIRONMENT_SPAN='`environment: ([^`]*)`'

# setup_card_value <card> <field>: sets setup_value to the value of the card's first line that begins
# with the field, cut at the first `<!--` and trimmed of spaces and tabs, as the doctor's _needs_browser
# reads **Behave:**. Returns 1 when the card is not a readable file or holds no such line.
setup_card_value() {
  local line
  setup_value=""
  [ -f "$1" ] && [ -r "$1" ] || return 1
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      "$2"*)
        line="${line#"$2"}"
        line="${line%%'<!--'*}"
        line="${line#"${line%%[!$DOCTOR_BLANKS]*}"}"
        line="${line%"${line##*[!$DOCTOR_BLANKS]}"}"
        setup_value="$line"
        return 0
        ;;
    esac
  done <"$1"
  return 1
}

# setup_projects <clone-root>: sets the array setup_project_names to the name of each project in the
# clone, its folder's name, whose card is a readable regular file.
setup_projects() {
  local card name
  setup_project_names=()
  for card in "$1"/system/projects/*/project.md; do
    [ -f "$card" ] && [ -r "$card" ] || continue
    name="${card%/project.md}"
    setup_project_names+=("${name##*/}")
  done
}

# _setup_checks_group <value>: sets setup_group to podman, tart or neither for a value § 8 may state, and
# to unknown for any other.
_setup_checks_group() {
  case "$1" in
    container) setup_group="podman" ;;
    macos-guest) setup_group="tart" ;;
    owners-mac | neither) setup_group="neither" ;;
    *) setup_group="unknown" ;;
  esac
}

# setup_checks_run <clone-root> <project>: sets setup_checks to podman, tart or neither, the tool the
# project's checks need, or to unknown when the script cannot tell: a Product path that is absolute, no
# nfdr file, a § 8 with no environment span, two different values, or a value outside the four. § 8 is
# the heading whose text starts with 8, at any level; it runs to the next heading of the same level or a
# higher one, and a fenced block is skipped. `[[ =~ ]]` returns only the first match in a line, so each
# span is read and cut off before the next is looked for.
setup_checks_run() {
  local file line hashes text rest fence="" level=0 section_level=0 in_section=0 found="" bad=0
  local setup_group
  setup_checks="unknown"
  setup_card_value "$1/system/projects/$2/project.md" '**Product path:**' || return 0
  case "$setup_value" in
    "" | /*) return 0 ;;
  esac
  file="$1/$setup_value/docs/nfdr.md"
  [ -f "$file" ] && [ -r "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      '```'* | '~~~'*)
        if [ -z "$fence" ]; then
          fence="${line:0:3}"
        elif [ "${line:0:3}" = "$fence" ]; then
          fence=""
        fi
        continue
        ;;
    esac
    [ -z "$fence" ] || continue
    hashes="${line%%[!#]*}"
    if [ -n "$hashes" ]; then
      level=${#hashes}
      text="${line#"$hashes"}"
      text="${text#"${text%%[!$DOCTOR_BLANKS]*}"}"
      if [ "$in_section" -eq 1 ] && [ "$level" -le "$section_level" ]; then
        in_section=0
      fi
      case "$text" in
        8 | 8[!0-9]*)
          if [ "$in_section" -eq 0 ]; then
            in_section=1
            section_level="$level"
          fi
          ;;
      esac
      continue
    fi
    [ "$in_section" -eq 1 ] || continue
    rest="$line"
    while [[ "$rest" =~ $SETUP_ENVIRONMENT_SPAN ]]; do
      text="${BASH_REMATCH[1]}"
      rest="${rest#*"${BASH_REMATCH[0]}"}"
      text="${text#"${text%%[!$DOCTOR_BLANKS]*}"}"
      text="${text%"${text##*[!$DOCTOR_BLANKS]}"}"
      _setup_checks_group "$text"
      if [ "$setup_group" = "unknown" ] || { [ -n "$found" ] && [ "$found" != "$setup_group" ]; }; then
        bad=1
      fi
      found="$setup_group"
    done
  done <"$file"
  if [ "$bad" -eq 0 ] && [ -n "$found" ]; then
    setup_checks="$found"
  fi
  return 0
}

# --- the tools the product needs ------------------------------------------------------------------------------
# Podman and Tart are asked about when a project in the clone needs them and they are missing or too old;
# the browser when a project's card reads `behave`, the doctor's report gave it a line that reads missing, and
# a project that needs it has its behaviour folder. Everything the report showed missing or too old that the
# run does not ask about is named for the closing words, with what it is for and why.

# _setup_join <list> <name>: the list with the name added, joined with ", ".
_setup_join() {
  setup_joined="$1${1:+, }$2"
}

# _setup_offer_checks_tool <label> <state> <version> <minimum> <projects> <project-count> <unknown>: one
# question about Podman or Tart. <projects> are the projects that need it, <unknown> the projects whose need
# the script cannot tell. Returns 1 when the run is stopped.
_setup_offer_checks_tool() {
  local label="$1" state="$2" version="$3" minimum="$4" projects="$5" count="$6" unknown="$7"
  local stem purpose needed verb="Install" status=0 setup_tool_name asked=0
  _setup_tool_name "$label"
  case "$label" in
    podman)
      stem="Podman, which runs a product's checks in a Linux container"
      purpose="It runs Linux containers on this Mac."
      needed="to run checks in a Linux container."
      ;;
    *)
      stem="Tart, which runs a product's checks in a macOS virtual machine"
      purpose="It runs macOS virtual machines on this Mac."
      needed="to run checks in a macOS virtual machine."
      ;;
  esac
  if [ -z "$projects" ]; then
    if [ "$count" -eq 0 ]; then
      SETUP_NOT_ASKED+=("$stem: this clone has no project yet.")
    elif [ -n "$unknown" ]; then
      SETUP_NOT_ASKED+=("$stem: the script cannot tell whether $unknown need it.")
    else
      SETUP_NOT_ASKED+=("$stem: no project says it needs it.")
    fi
    return 0
  fi
  if _setup_homebrew_blocked "$setup_tool_name" 0 "$state"; then
    return 0
  fi
  _setup_say ""
  if [ "$state" = "too_old" ]; then
    verb="Upgrade"
    _setup_print_too_old "$setup_tool_name" "$version" "$minimum"
  else
    _setup_say "$setup_tool_name is missing. $purpose"
  fi
  _setup_say "Needed by $projects, $needed"
  setup_ask_yes_no "$verb $setup_tool_name with Homebrew?" || asked=$?
  if [ "$asked" -eq 2 ]; then
    return 1
  fi
  if [ "$asked" -eq 0 ]; then
    setup_brew_install "$label" "$state" 0 || status=$?
    if [ "$status" -eq 1 ]; then
      return 1
    fi
  else
    SETUP_DECLINED+=("$setup_tool_name")
  fi
  return 0
}

# _setup_offer_browser <projects> <folder>: the browser question. <projects> need it, and <folder> is the
# behaviour folder of the first of them that has one, empty when none does. Returns 1 when the run is stopped.
_setup_offer_browser() {
  local projects="$1" folder="$2" status=0
  local setup_state setup_version setup_minimum
  if [ -z "$folder" ]; then
    SETUP_NOT_ASKED+=("Chromium, the browser behaviour scenarios open: it installs inside the behaviour folder of $projects, which appears after the project's first run. Run the script again then.")
    return 0
  fi
  _setup_say "" \
    "Chromium, the browser that behaviour scenarios open to try a product the way a person would, is missing." \
    "Needed by $projects, to run their behaviour scenarios."
  setup_ask_yes_no "Install Chromium? It installs through the project's own browser tools, not with Homebrew." || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 1 ]; then
    SETUP_DECLINED+=("Chromium")
    return 0
  fi
  # The doctor's own install command, whose first word is uv, run inside the behaviour folder.
  set -- $DOCTOR_BROWSER_INSTALL
  if [ "$1" = "uv" ]; then
    shift
    set -- "$SETUP_UV" "$@"
  fi
  if ! (cd "$folder" && "$@") </dev/null; then
    _setup_stop_failed "Setup stopped: Chromium could not be installed."
    return 1
  fi
  setup_survey
  if ! setup_tool_state chromium || [ "$setup_state" != "present" ]; then
    _setup_stop_failed "Setup stopped: Chromium was installed, but this run still cannot find it."
    return 1
  fi
  SETUP_CHANGED+=("Installed Chromium")
  return 0
}

# setup_product_tools: walks the product group of the report in the doctor's order. Returns 1 when the run
# is stopped.
setup_product_tools() {
  local index=0 project card path count=0 label state version minimum
  local podman_for="" tart_for="" unknown_for="" browser_for="" browser_folder="" untold=0
  local setup_value setup_checks setup_joined setup_project_names
  setup_projects "$SETUP_ROOT"
  set -- ${setup_project_names[@]+"${setup_project_names[@]}"}
  for project in "$@"; do
    count=$((count + 1))
    setup_checks_run "$SETUP_ROOT" "$project"
    case "$setup_checks" in
      podman) _setup_join "$podman_for" "$project"; podman_for="$setup_joined" ;;
      tart) _setup_join "$tart_for" "$project"; tart_for="$setup_joined" ;;
      unknown) _setup_join "$unknown_for" "$project"; unknown_for="$setup_joined" ;;
    esac
    card="$SETUP_ROOT/system/projects/$project/project.md"
    if setup_card_value "$card" '**Behave:**' && [ "$setup_value" = "behave" ]; then
      _setup_join "$browser_for" "$project"
      browser_for="$setup_joined"
      if [ -z "$browser_folder" ] && setup_card_value "$card" '**Product path:**' && [ -n "$setup_value" ]; then
        case "$setup_value" in
          /*) path="$setup_value" ;;
          *) path="$SETUP_ROOT/$setup_value" ;;
        esac
        if [ -d "$path/.behave" ]; then
          browser_folder="$path/.behave"
        fi
      fi
    fi
  done
  # What the person is told once, before the questions: Podman or Tart that no project is known to need.
  for label in podman tart; do
    if setup_tool_state "$label" && [ "$setup_state" != "present" ]; then
      case "$label" in
        podman) [ -n "$podman_for" ] || untold=1 ;;
        tart) [ -n "$tart_for" ] || untold=1 ;;
      esac
    fi
  done
  if [ "$untold" -eq 1 ]; then
    if [ "$count" -eq 0 ]; then
      echo
      echo "This clone has no project yet, so it is too early to tell whether Podman or Tart is needed. Podman runs a product's checks in a Linux container, and Tart runs them in a macOS virtual machine. Run the script again once a project is set up, and it will check again."
    elif [ -n "$unknown_for" ]; then
      echo
      echo "The script cannot tell whether $unknown_for need Podman or Tart: where their checks run is not written down anywhere the script can read. Podman runs a product's checks in a Linux container, and Tart runs them in a macOS virtual machine."
    fi
  fi
  while [ "$index" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    label="${SETUP_TOOL_LABELS[$index]}"
    state="${SETUP_TOOL_STATES[$index]}"
    version="${SETUP_TOOL_VERSIONS[$index]}"
    minimum="${SETUP_TOOL_MINIMUMS[$index]}"
    index=$((index + 1))
    if [ "${SETUP_TOOL_GROUPS[$((index - 1))]}" != "product" ] || [ "$state" = "present" ]; then
      continue
    fi
    case "$label" in
      podman) _setup_offer_checks_tool "$label" "$state" "$version" "$minimum" "$podman_for" "$count" "$unknown_for" || return 1 ;;
      tart) _setup_offer_checks_tool "$label" "$state" "$version" "$minimum" "$tart_for" "$count" "$unknown_for" || return 1 ;;
      chromium)
        if [ -n "$browser_for" ]; then
          _setup_offer_browser "$browser_for" "$browser_folder" || return 1
        fi
        ;;
      *)
        _setup_tool_name "$label"
        SETUP_NOT_ASKED+=("$setup_tool_name, which a product may need: no project says it needs it.")
        ;;
    esac
  done
  return 0
}

# --- the optional tools ---------------------------------------------------------------------------------------
# Each missing optional tool of the doctor's list is offered in its order, installed by `brew install` under its
# Brewfile name or, for a label the Brewfile does not carry, under the label. A tool that is too old is named
# for the closing words, not offered: the script offers only optional tools that are missing.

# _setup_optional_why <label>: sets setup_why to the sentence that says what the tool is for.
_setup_optional_why() {
  case "$1" in
    osv-scanner) setup_why="osv-scanner is missing. It is one of the three scanners kensaiapp's security review runs: it looks for known security holes in the packages a product depends on." ;;
    semgrep) setup_why="semgrep is missing. It is one of the three scanners kensaiapp's security review runs: it looks for risky patterns in a product's code." ;;
    gitleaks) setup_why="gitleaks is missing. It is one of the three scanners kensaiapp's security review runs: it looks for passwords and keys written into a product's files." ;;
    node) setup_why="Node is missing. It is needed to run kensaiapp's tests and any JavaScript or TypeScript product's tests." ;;
    *) setup_why="$1 is missing. It is optional." ;;
  esac
}

# setup_optional_tools: walks the optional group of the report in the doctor's order. Returns 1 when the run
# is stopped.
setup_optional_tools() {
  local index=0 label state status asked
  local setup_tool_name setup_why
  while [ "$index" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    label="${SETUP_TOOL_LABELS[$index]}"
    state="${SETUP_TOOL_STATES[$index]}"
    if [ "${SETUP_TOOL_GROUPS[$index]}" = "optional" ] && [ "$state" != "present" ]; then
      _setup_tool_name "$label"
      if [ "$state" = "too_old" ]; then
        SETUP_NOT_ASKED+=("$setup_tool_name ${SETUP_TOOL_VERSIONS[$index]}, older than ${SETUP_TOOL_MINIMUMS[$index]}: the script offers only optional tools that are missing. To upgrade it: brew upgrade $label")
      elif ! _setup_homebrew_blocked "$setup_tool_name" 0 "$state"; then
        _setup_optional_why "$label"
        _setup_say "" "$setup_why" "The setup is complete without it."
        asked=0
        setup_ask_yes_no "Install $setup_tool_name with Homebrew?" || asked=$?
        if [ "$asked" -eq 2 ]; then
          return 1
        fi
        if [ "$asked" -eq 0 ]; then
          status=0
          setup_brew_install "$label" "$state" 0 || status=$?
          if [ "$status" -eq 1 ]; then
            return 1
          fi
        else
          SETUP_DECLINED+=("$setup_tool_name")
        fi
      fi
    fi
    index=$((index + 1))
  done
  return 0
}

# --- the journey server ---------------------------------------------------------------------------------------
# Offered when the report's line reads missing and a coding-agent command is present. Two questions with
# numbered choices: this clone or every session, then, when both commands are present, which of them. The
# add command is the one `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` gives for each.

# _setup_add_journey_server <label> <every-session>: runs one agent command's `mcp add`, built with `set --`
# so what ran is what the stub's log shows, at the clone's root, with standard input from /dev/null. Returns 1
# when the run is stopped.
_setup_add_journey_server() {
  local label="$1" every_session="$2" command setup_agent_name where
  _setup_agent_name "$label"
  case "$label" in
    codex) command="$SETUP_CODEX" ;;
    *) command="$SETUP_CLAUDE" ;;
  esac
  if [ "$every_session" -eq 1 ]; then
    set -- "$command" mcp add
    if [ "$label" = "claude" ]; then
      set -- "$@" --scope user
    fi
    set -- "$@" kensaiapp -- "$SETUP_ROOT/core/tools/locked_python.sh" "$SETUP_ROOT/core/mcp/kensaiapp_server.py"
    where="for every session on this Mac"
  else
    set -- "$command" mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
    where="for this clone"
  fi
  if ! (cd "$SETUP_ROOT" && "$@") </dev/null; then
    _setup_stop_failed "Setup stopped: $setup_agent_name could not add the journey server."
    return 1
  fi
  SETUP_CHANGED+=("Added the journey server to $setup_agent_name, $where")
  return 0
}

# _setup_keep_journey_server: names the journey server as kept, with the coding agent that holds it.
# Both forms record it here.
_setup_keep_journey_server() {
  local setup_agent_name
  _setup_agent_name "$SETUP_JOURNEY_AGENT"
  SETUP_KEPT+=("The journey server, already added to $setup_agent_name")
}

# setup_journey_server: the journey-server offer. A server already added is named as kept; a no leaves the
# clone as it was and counts as declined. Returns 1 when the run is stopped.
setup_journey_server() {
  local claude_present=0 codex_present=0 every_session=0 which setup_agent_name status=0
  local setup_state setup_version setup_minimum
  if [ "$SETUP_JOURNEY_STATE" = "present" ]; then
    _setup_keep_journey_server
    return 0
  fi
  if setup_tool_state claude && [ "$setup_state" = "present" ]; then
    claude_present=1
  fi
  if setup_tool_state codex && [ "$setup_state" = "present" ]; then
    codex_present=1
  fi
  if [ "$claude_present" -eq 0 ] && [ "$codex_present" -eq 0 ]; then
    return 0
  fi
  _setup_say "" "The journey server is missing. It lets a Claude Code or Codex session see where each project in this clone stands and start its next step."
  if [ "$claude_present" -eq 1 ] && [ "$codex_present" -eq 1 ]; then
    which="both"
    setup_ask_choice "Add it for this clone only, or for every session on this Mac?" \
      "This clone only" "Every session on this Mac" "No, don't add it" || status=$?
  else
    which="claude"
    if [ "$codex_present" -eq 1 ]; then
      which="codex"
    fi
    _setup_agent_name "$which"
    setup_ask_choice "Add it to $setup_agent_name for this clone only, or for every $setup_agent_name session on this Mac?" \
      "This clone only" "Every session on this Mac" "No, don't add it" || status=$?
  fi
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  case "$setup_choice" in
    1) every_session=0 ;;
    2) every_session=1 ;;
    *)
      SETUP_DECLINED+=("The journey server")
      return 0
      ;;
  esac
  if [ "$which" = "both" ]; then
    setup_ask_choice "Add it to which coding agent?" "Claude Code" "Codex" "Both" "No, don't add it" || status=$?
    if [ "$status" -eq 2 ]; then
      return 1
    fi
    case "$setup_choice" in
      1) which="claude" ;;
      2) which="codex" ;;
      3) which="both" ;;
      *)
        SETUP_DECLINED+=("The journey server")
        return 0
        ;;
    esac
  fi
  if [ "$which" != "codex" ]; then
    _setup_add_journey_server claude "$every_session" || return 1
  fi
  if [ "$which" != "claude" ]; then
    _setup_add_journey_server codex "$every_session" || return 1
  fi
  return 0
}

# --- the telemetry package ---------------------------------------------------------------------------------
# Offered last, when the report's line reads missing. It goes into a virtual environment under the person's
# home folder, made with uv when it is not there, never into the clone.

# _setup_keep_telemetry_package: names the telemetry package as kept. Both forms record it here.
_setup_keep_telemetry_package() {
  SETUP_KEPT+=("The telemetry package, already installed in ~/.kensaiapp/venv")
}

# setup_telemetry_package: the telemetry offer. A package already installed is named as kept; a no counts as
# declined. An existing environment is kept and installed into. Returns 1 when the run is stopped.
setup_telemetry_package() {
  local venv="$SETUP_HOME/.kensaiapp/venv" status=0
  if [ "$SETUP_TELEMETRY_STATE" = "present" ]; then
    _setup_keep_telemetry_package
    return 0
  fi
  _setup_say "" \
    "The telemetry package (ka-telemetry) is missing. kensaiapp's context cap uses it: when a run's conversation grows past a size you set, the cap has the run finish its task and leave the rest to a fresh run. Without it, kensaiapp still runs and nothing is capped." \
    "It installs ka-telemetry 0.3.0 in ~/.kensaiapp/venv, in your home folder, not in this clone."
  setup_ask_yes_no "Install it?" || status=$?
  if [ "$status" -eq 2 ]; then
    return 1
  fi
  if [ "$status" -eq 1 ]; then
    SETUP_DECLINED+=("The telemetry package")
    return 0
  fi
  if [ ! -e "$venv/bin/python" ]; then
    if ! "$SETUP_UV" venv "$venv" </dev/null; then
      _setup_stop_failed "Setup stopped: the telemetry package could not be installed."
      return 1
    fi
  fi
  if ! "$SETUP_UV" pip install --python "$venv/bin/python" ka-telemetry==0.3.0 </dev/null; then
    _setup_stop_failed "Setup stopped: the telemetry package could not be installed."
    return 1
  fi
  SETUP_CHANGED+=("Installed the telemetry package, ka-telemetry 0.3.0, in ~/.kensaiapp/venv")
  return 0
}

# setup_pick_agent_command: sets SETUP_AGENT_COMMAND, the command the next-step line names, from the last
# survey: Claude Code when it is present, Codex when it is the only one present, Claude Code when neither is.
setup_pick_agent_command() {
  local setup_state setup_version setup_minimum
  SETUP_AGENT_COMMAND="claude"
  if setup_tool_state claude && [ "$setup_state" = "present" ]; then
    return 0
  fi
  if setup_tool_state codex && [ "$setup_state" = "present" ]; then
    SETUP_AGENT_COMMAND="codex"
  fi
}

# --- the unattended walk ----------------------------------------------------------------------------------
# What the unattended form does after the report. It calls no question function and none of the
# Homebrew or install functions, so it reads nothing from standard input and installs nothing.

# _setup_gap_line <tool-name> <state> <version> <minimum>: sets setup_gap_line to the line that
# names a tool the report shows missing or too old, in the doctor's own words.
_setup_gap_line() {
  if [ "$2" = "too_old" ]; then
    setup_gap_line="$1: too old ($3, needs $4 or later)"
  else
    setup_gap_line="$1: missing"
  fi
}

# _setup_note_required_gap <target>: records one required gap. The coding-agent gap names both
# commands, because either one would close it. Returns 0, so the walk of the required tools goes on
# and the one stop names every gap.
_setup_note_required_gap() {
  local setup_tool_name setup_state setup_version setup_minimum setup_gap_line
  if _is_agent_command "$1"; then
    SETUP_REQUIRED_GAPS+=("Claude Code or Codex: neither is installed at a version kensaiapp supports, and kensaiapp needs one of them")
    return 0
  fi
  setup_tool_state "$1" || return 0
  _setup_tool_name "$1"
  _setup_gap_line "$setup_tool_name" "$setup_state" "$setup_version" "$setup_minimum"
  SETUP_REQUIRED_GAPS+=("$setup_gap_line")
}

# _setup_stop_required_gaps: records the stop that names every required gap. This form installs
# nothing, so it cannot go on.
_setup_stop_required_gaps() {
  local gap message="Setup stopped: kensaiapp requires each tool listed below, and the unattended run installs nothing."
  for gap in ${SETUP_REQUIRED_GAPS[@]+"${SETUP_REQUIRED_GAPS[@]}"}; do
    message="$message"$'\n'"- $gap"
  done
  setup_stop 1 "Next: install or upgrade each tool listed above, then run $SETUP_UNATTENDED_COMMAND again." "$message"
}

# _setup_unattended_hooks: the unattended form's commit hooks. It switches them on where the
# interactive form would ask to, keeps and names what that form keeps, and in a linked git worktree
# names them as left out. Returns 1 when the setting could not be written.
_setup_unattended_hooks() {
  local setup_hooks_case
  setup_hooks_case "$SETUP_ROOT"
  case "$setup_hooks_case" in
    off) _setup_switch_hooks_on "$SETUP_ROOT" || return 1 ;;
    set) _setup_keep_hooks_setting ;;
    own) _setup_keep_own_hooks ;;
    linked)
      SETUP_LEFT_OUT+=("The commit hooks: not switched on, because this folder is a linked git worktree. Run the script in the clone's main folder to switch them on.")
      ;;
  esac
  return 0
}

# _setup_leave_out_tools: names as left out each tool needed by the product, and each optional tool,
# that the report shows missing or too old. It reads the survey's own arrays, so a tool the report
# gave no line is never named.
_setup_leave_out_tools() {
  local index=0 state setup_tool_name setup_gap_line
  while [ "$index" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    state="${SETUP_TOOL_STATES[$index]}"
    case "${SETUP_TOOL_GROUPS[$index]}" in
      product | optional)
        if [ "$state" != "present" ]; then
          _setup_tool_name "${SETUP_TOOL_LABELS[$index]}"
          _setup_gap_line "$setup_tool_name" "$state" "${SETUP_TOOL_VERSIONS[$index]}" "${SETUP_TOOL_MINIMUMS[$index]}"
          SETUP_LEFT_OUT+=("$setup_gap_line")
        fi
        ;;
    esac
    index=$((index + 1))
  done
}

# _setup_unattended_journey_server: a journey server the clone has is kept and named, and a missing
# one is named as left out. This form adds none.
_setup_unattended_journey_server() {
  if [ "$SETUP_JOURNEY_STATE" = "present" ]; then
    _setup_keep_journey_server
  else
    SETUP_LEFT_OUT+=("The journey server: missing")
  fi
}

# _setup_unattended_telemetry_package: an installed telemetry package is kept and named, and a
# missing one is named as left out. This form installs none.
_setup_unattended_telemetry_package() {
  if [ "$SETUP_TELEMETRY_STATE" = "present" ]; then
    _setup_keep_telemetry_package
  else
    SETUP_LEFT_OUT+=("The telemetry package: missing")
  fi
}

# setup_unattended_walk: the unattended form's walk. Returns 1 when the run is stopped. A required
# tool missing or too old stops it before any change. A providers file the clone holds is kept, and
# a clone with none gets a copy of the example. The commit hooks come after the providers file. What
# is left changes nothing: the parts are named in the interactive form's stage order.
setup_unattended_walk() {
  local setup_count
  setup_required_tools _setup_note_required_gap || return 1
  _setup_count_of SETUP_REQUIRED_GAPS
  if [ "$setup_count" -gt 0 ]; then
    _setup_stop_required_gaps
    return 1
  fi
  _setup_keep_providers_file || _setup_write_providers example "$SETUP_COPIED_PROVIDERS_CHANGE" || return 1
  _setup_unattended_hooks || return 1
  _setup_leave_out_tools
  _setup_unattended_journey_server
  _setup_unattended_telemetry_package
  return 0
}

# --- the composition root ---------------------------------------------------------------------------------

# setup_start_checks <ostype> <working-directory> <clone-root> [<argument>...]: the three checks
# that come before anything is printed or asked, in this order: the argument, the system, the
# working directory. No argument is the interactive form; exactly the unattended argument is the
# unattended form, which also sets the command that runs it again. The interactive form runs on a
# Mac only, and the unattended form on a Mac or on Linux. Both paths are physical (`pwd -P`).
# Returns 2 for an argument and 1 for a stop; a stop is recorded for the ending to print.
setup_start_checks() {
  local ostype="$1" working_directory="$2" root="$3" supported=1
  shift 3
  if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ "$1" != "$SETUP_UNATTENDED_ARGUMENT" ]; }; then
    echo "$SETUP_USAGE" >&2
    return 2
  fi
  if [ "$#" -eq 1 ]; then
    SETUP_UNATTENDED=1
    SETUP_RUN_COMMAND="$SETUP_UNATTENDED_COMMAND"
  fi
  case "$ostype" in
    darwin*) ;;
    linux*)
      if [ "$SETUP_UNATTENDED" -eq 0 ]; then
        supported=0
      fi
      ;;
    *) supported=0 ;;
  esac
  if [ "$supported" -eq 0 ]; then
    if [ "$SETUP_UNATTENDED" -eq 1 ]; then
      setup_stop 0 "Next: run $SETUP_UNATTENDED_COMMAND on a Mac or on Linux." \
        "Setup stopped: the unattended run works on a Mac or on Linux, and this system is neither."
    else
      setup_stop 0 "Next: run $SETUP_SCRIPT_COMMAND on a Mac." \
        "Setup stopped: this version of the script sets up a Mac only, and this system is not a Mac."$'\n'"To set up a clone with no one to answer, such as in CI, run $SETUP_UNATTENDED_COMMAND. It runs on a Mac or on Linux and installs nothing, so the system must already have the tools kensaiapp requires."
    fi
    return 1
  fi
  if [ "$working_directory" != "$root" ]; then
    setup_stop 0 "Next: cd \"$root\" && $SETUP_RUN_COMMAND" \
      "Setup stopped: run this script from the clone's root folder, $root."
    return 1
  fi
  return 0
}

# setup_main: the one function that reads the environment and names the programs that reach outside
# the script. Every other function takes what it needs as arguments or through the variables above.
setup_main() {
  local clone_root physical_root working_directory browsers status=0
  SETUP_GIT="${SETUP_GIT:-git}"
  SETUP_UV="${SETUP_UV:-uv}"
  SETUP_CLAUDE="${SETUP_CLAUDE:-claude}"
  SETUP_CODEX="${SETUP_CODEX:-codex}"
  SETUP_CURL="${SETUP_CURL:-curl}"
  _clone_root_of "${BASH_SOURCE[0]}"
  # A clone reached through a symlink is the same clone, so both sides are compared as physical paths.
  physical_root="$(cd "$clone_root" 2>/dev/null && pwd -P)" || physical_root="$clone_root"
  working_directory="$(pwd -P)"
  SETUP_ROOT="$physical_root"
  setup_start_checks "${OSTYPE-}" "$working_directory" "$physical_root" "$@" || status=$?
  if [ "$status" -eq 2 ]; then
    return 2
  fi
  if [ "$SETUP_STOPPED" -eq 0 ]; then
    SETUP_HOME="${HOME-}"
    SETUP_HOSTTYPE="${HOSTTYPE-}"
    SETUP_SHELL="${SHELL-}"
    SETUP_START_PATH="$PATH"
    setup_homebrew_prefix "${HOSTTYPE-}" "${SETUP_HOMEBREW_PREFIX-}"
    SETUP_PREFIX="$setup_prefix"
    _browsers_folder "${PLAYWRIGHT_BROWSERS_PATH-}" "${OSTYPE-}" "${HOME-}" "${XDG_CACHE_HOME-}"
    SETUP_BROWSERS="$browsers"
    if [ "$SETUP_UNATTENDED" -eq 1 ]; then
      echo "$SETUP_UNATTENDED_OPENING"
    else
      echo "$SETUP_OPENING"
    fi
    setup_survey
    echo "$SETUP_REPORT_TEXT"
    if [ "$SETUP_UNATTENDED" -eq 1 ]; then
      setup_unattended_walk || true
    else
      setup_required_tools _setup_offer_required && setup_providers_file && setup_commit_hooks && setup_product_tools && setup_optional_tools && setup_journey_server && setup_telemetry_package || true
    fi
    setup_pick_agent_command
  fi
  setup_ending
}

# Run only when executed, never when sourced (see WHY THIS EXISTS).
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -euo pipefail
  setup_main "$@"
  exit $?
fi
