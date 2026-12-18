#!/usr/bin/env bash
#
# declaration.sh (skill_launch) — judges a skill launch against the skill's own `launcher.md`: the
# fields it declares, the argument shape and the fixed prompt, then the caller's values against them.
# Sourced by <CORE>/launchers/skill/launcher.sh, never run. A sourced library sets no shell options
# (`set -euo pipefail` would change the options of the script that sources it), so every function here
# runs under the options the launcher set. Each function is called by the launcher at the point in the
# launch where the code it holds stood before the split, so a declaration's defects and a caller's
# mistakes are reported in the order the launcher always reported them.
# Version: 1.0.0 — split out of core/launchers/skill/launcher.sh, which was over its file budget
#
# WHY THIS EXISTS
#   core/launchers/skill/launcher.sh was 890 lines against the shell budget of 400
#   (core/doctrine/engineering/languages/shell/conventions.md § File and function budget). The
#   declaration's reading and judging is one job and carries the whole of THE launcher.md CONTRACT
#   below, so it moved out whole, with the header section that describes it.
#
# THE launcher.md CONTRACT
#   Found in the skill's directory, which <CORE>/tools/skill_path.py resolves from the name (flat
#   or grouped layout) under the host — the instance whose core/ this launcher lives in — never
#   under the caller's instance: a satellite holds no skills of its own (see THE SKILLS ARE THE
#   HOST'S in launcher.sh). Each field is the first line that BEGINS with its bold label; a trailing
#   `<!-- comment -->` is stripped. Every other line is prose for a reader and is never read here.
#
#     **Agent:**      the `--agent` the run starts under. Its agent file must exist, in a group as
#                     `skills/<group>/.claude/agents/<agent>.md`, or as the instance's own
#                     `.claude/agents/<agent>.md`, which wins by name.
#                     Optional, but a file with no **Agent:** is refused when its skill has no
#                     `intelligence/` folder: such a run has neither a seat nor a declared model.
#     **Arguments:**  the argument shape, space-separated: `<name>` is required, `[<name>]` is
#                     optional, and every optional one follows every required one. Absent means the
#                     run takes no argument.
#     **Prompt:**     the fixed prompt, one line — required. `{name}` becomes that argument's value.
#                     A `[ … ]` segment is dropped whole when a placeholder inside it names an
#                     optional argument the caller did not give; an optional argument's placeholder
#                     outside such a segment is a defect.
#     **Reporter:**   the completion watcher's `--reporter`: a name in REGISTRY in
#                     core/tools/reporters.py. Absent means `generic`, which is what every
#                     declaration written before this field gets, unchanged. Any other reporter
#                     needs **Reads:**, because every one of them reads the thing the run authored.
#     **Reads:**      what that reporter reads, handed to the watcher as `--artifact-path`:
#                       product   the project's Product path, resolved as for the grant in launcher.sh
#                       project   the project's own directory, system/projects/<project>
#                       instance  the instance root the run starts in — for an instance-level
#                                 skill, whose document belongs to no project
#                     The first two need `<project>` in **Arguments:**; `instance` needs no
#                     argument. A **Reads:** with no **Reporter:** is a defect.
#     **Requires:**   programs the run cannot do without, space-separated bare names. Each is
#                     looked up with `command -v` after the caller's values are judged and before
#                     anything spawns, `--dry-run` included, and a missing one refuses the launch
#                     naming it: a run that would reach a step with nothing to run is refused
#                     while someone is still there to install it. Absent means none.
#     **Settings:**   environment variables the run is given, space-separated `NAME={argument}` tokens.
#                     `{argument}` names an argument **Arguments:** declares, and `NAME` is capitals,
#                     digits and `_`. The run gets each token whose argument the caller supplied, as a
#                     variable of that name holding that value, and a token whose optional argument
#                     was not given is dropped. A token of another shape, one naming no declared
#                     argument, and one with another kind of name are defects. Absent means none.
#                     Every run also gets KENSAIAPP_PHASE_LEDGER, which no declaration names.
#
#   A declared reporter is best-effort at launch, like the product grant: when the path it reads
#   is not there — no card, no Product path line, no directory, an optional <project> not given —
#   the launcher warns and the watch falls back to `generic`. The message is never why a run is
#   refused.
#
#   What an argument NAME means is fixed here, never in launcher.md:
#     project    a project name: refused when path-shaped or when system/projects/<name>/ does not
#                exist. Its card's `Product path:`, when absolute or `~` and present on disk, is
#                granted with `--add-dir` — best-effort: a missing card, line or directory warns
#                and the launch goes on, because what the product holds is the skill's to read.
#     *path      a path that must exist — absolute, `~`, or relative to the instance root.
#     reason     free text a prompt carries inside double quotes: refused when it is not valid
#                UTF-8, when it is blank, when it holds a line break, any other control character or
#                an invisible format character (a zero-width space, a bidi override), when it holds a
#                double quote (which would close the quoted value and put the rest of the text
#                outside it), or when it is longer than 300 characters — counted as characters,
#                whatever the locale. It is the one argument that may begin with '-': a reason such
#                as "- blocked upstream" is prose.
#     any other  a bare word: refused when path-shaped (contains '/', or begins with '.') or when it
#                begins with '-'.
#
#   A defect in launcher.md is refused naming the file, before any argument value is judged and
#   before anything spawns — it is a fault in the skill's declaration, not in the call.
#   A **Model:** or an **Effort:** line is one: a run's intelligence is its skill's, not its
#   declaration's (INTELLIGENCE in launcher.sh).

# The bounds on a <reason> value, judged in Python so a character is a character in any locale.
# Prints why a value is refused and exits 1; prints nothing and exits 0 for a value in bounds.
REASON_BOUNDS='
import sys, unicodedata
v = sys.argv[1]
line_breaks = "\n\r\v\f\x1c\x1d\x1e\x85  "
if any(unicodedata.category(c) == "Cs" for c in v):
    print("is not valid UTF-8"); sys.exit(1)
if not "".join(c for c in v if unicodedata.category(c) != "Cf").strip():
    print("is blank"); sys.exit(1)
if any(c in line_breaks for c in v):
    print("must be one line"); sys.exit(1)
if any(unicodedata.category(c) == "Cc" for c in v):
    print("holds a control character"); sys.exit(1)
if any(unicodedata.category(c) == "Cf" for c in v):
    print("holds an invisible format character"); sys.exit(1)
if chr(34) in v:
    print("holds a double quote, which would close the quoted value in the prompt"); sys.exit(1)
if len(v) > 300:
    print("is %d characters — at most 300" % len(v)); sys.exit(1)
'

# The one path an agent name resolves to. The instance's own `.claude/agents/<name>.md` wins when
# it holds one. Otherwise it is the group file `skills/<group>/.claude/agents/<name>.md`: the pin's,
# or with no pin in force, the instance's and then the host's. Echoes the path on stdout, or nothing
# (and a non-zero exit) when none holds it.
resolve_agent_file() {
  # `${KENSAIAPP_PIN:-}` — a `--dry-run` before any pin exists on this host makes none and sets
  # nothing, and `set -u` would abort the dry run on the bare name. `pin.py` reads an empty value
  # as "no pin in force" and answers from the instance (its own file, then its groups) and then
  # from the host's groups.
  "$CORE_DIR/tools/locked_python.sh" "$PIN_TOOL" agent-file --pin "${KENSAIAPP_PIN:-}" --instance-root "$INSTANCE_ROOT" --name "$1"
}

# --- read the declaration -------------------------------------------------------------
defect() { die "$launcher_md: $*"; }

field() {
  grep -m1 -E "^\*\*$1:\*\*" "$launcher_md" \
    | sed -E "s/^\*\*$1:\*\*[[:space:]]*//; s/[[:space:]]*<!--.*$//; s/[[:space:]]*$//" || true
}

read_declaration() {
  agent="$(field Agent)"
  arguments="$(field Arguments)"
  prompt="$(field Prompt)"

  # Judged by the line's presence, not its value: a bare `**Model:**` is as much a stale declaration.
  for label in Model Effort; do
    ! grep -q -E "^\*\*$label:\*\*" "$launcher_md" \
      || defect "**$label:** belongs in intelligence/<provider>.md beside the skill, not here — a launcher.md carries no model and no effort"
  done
  [ -n "$prompt" ] || defect "no **Prompt:** line — the run's fixed prompt is required"
}

# The agent: named, or the run's model comes from the skill's intelligence folder.
judge_agent() {
  [ -n "$agent" ] || [ "$source" = intelligence ] \
    || defect "no **Agent:** and no intelligence/ folder — a run with no seat and no declared model has nothing to say what it is"
  case "$agent" in
    *[[:space:]/]*|.*) defect "**Agent:** '$agent' is not an agent name" ;;
  esac
  agent_file=""
  if [ -n "$agent" ]; then
    agent_file="$(resolve_agent_file "$agent")" \
      || defect "**Agent:** $agent has no agent file in any group (skills/<group>/.claude/agents/$agent.md)"
  fi
}

judge_reporter() {
  reporter="$(field Reporter)"
  reads="$(field Reads)"
  case "$reads" in
    ""|product|project|instance) ;;
    *) defect "**Reads:** '$reads' is not product, project or instance" ;;
  esac
  [ -z "$reads" ] || [ -n "$reporter" ] \
    || defect "**Reads:** $reads names no **Reporter:** to read it"
  if [ -n "$reporter" ]; then
    # Read off the registry's source, never imported: a declaration is judged without running the
    # reporters, and an unknown name would otherwise fall back to `generic` without a word.
    "$CORE_DIR/tools/locked_python.sh" - "$CORE_DIR/tools/reporters.py" "$reporter" <<'PY' \
      || defect "**Reporter:** '$reporter' is not a name in REGISTRY in $CORE_DIR/tools/reporters.py"
import ast, sys
try:
    tree = ast.parse(open(sys.argv[1]).read())
except OSError:
    sys.exit(1)
names = {
    k.value
    for node in ast.walk(tree)
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "REGISTRY" for t in node.targets)
    for k in node.value.keys
    if isinstance(k, ast.Constant)
}
sys.exit(0 if sys.argv[2] in names else 1)
PY
    [ "$reporter" = generic ] || [ -n "$reads" ] \
      || defect "**Reporter:** $reporter needs **Reads:** — it reads the thing the run authored"
  fi
}

# The argument shape. `[<name>]` is a glob pattern, so the split runs with globbing off — it must
# never expand against whatever the instance root happens to hold.
judge_arguments() {
  names=()
  optional=()
  seen_optional=""
  set -f
  for token in $arguments; do
    case "$token" in
      "[<"*">]")
        name="${token#"[<"}"; name="${name%">]"}"
        is_optional=1; seen_optional=1 ;;
      "<"*">")
        name="${token#"<"}"; name="${name%">"}"
        [ -z "$seen_optional" ] || defect "**Arguments:** the required $token follows an optional argument"
        is_optional="" ;;
      *) defect "**Arguments:** '$token' is neither <name> nor [<name>]" ;;
    esac
    # Classes, never ranges: under a collating locale `[a-z]` matches upper case too.
    case "$name" in
      ""|-*|*[![:lower:][:digit:]-]*) defect "**Arguments:** '$token' — a name is lowercase letters, digits and '-'" ;;
    esac
    for existing in ${names[@]+"${names[@]}"}; do
      [ "$existing" != "$name" ] || defect "**Arguments:** <$name> is declared twice"
    done
    names+=("$name")
    optional+=("$is_optional")
  done
  set +f
}

# Echoes the index of a declared argument, or nothing.
declared_index() {
  local i=0
  while [ "$i" -lt "${#names[@]}" ]; do
    if [ "${names[$i]}" = "$1" ]; then echo "$i"; return 0; fi
    i=$((i + 1))
  done
  return 0
}

judge_prompt() {
  # The prompt's `[ … ]` segments: balanced, never nested. `outside` is the prompt with every
  # segment taken out, which is where an optional placeholder must not be.
  outside=""
  rest="$prompt"
  while case "$rest" in *"["*) true ;; *) false ;; esac; do
    outside="$outside${rest%%"["*}"
    rest="${rest#*"["}"
    case "$rest" in *"]"*) ;; *) defect "**Prompt:** a '[' is never closed" ;; esac
    segment="${rest%%"]"*}"
    case "$segment" in *"["*) defect "**Prompt:** '[' segments do not nest" ;; esac
    rest="${rest#*"]"}"
  done
  outside="$outside$rest"
  case "$outside" in *"]"*) defect "**Prompt:** a ']' closes no '['" ;; esac

  # Every placeholder names a declared argument.
  rest="$prompt"
  while case "$rest" in *"{"*) true ;; *) false ;; esac; do
    rest="${rest#*"{"}"
    case "$rest" in *"}"*) ;; *) defect "**Prompt:** a '{' is never closed" ;; esac
    placeholder="${rest%%"}"*}"
    rest="${rest#*"}"}"
    [ -n "$(declared_index "$placeholder")" ] \
      || defect "**Prompt:** {$placeholder} names no argument that **Arguments:** declares"
  done

  # Every declared argument is used, and an optional one only inside a segment.
  required_count=0
  declares_project=""
  i=0
  while [ "$i" -lt "${#names[@]}" ]; do
    n="${names[$i]}"
    case "$prompt" in *"{$n}"*) ;; *) defect "**Prompt:** never uses <$n>, which **Arguments:** declares" ;; esac
    [ "$n" != project ] || declares_project=1
    if [ -z "${optional[$i]}" ]; then
      required_count=$((required_count + 1))
    else
      case "$outside" in *"{$n}"*) defect "**Prompt:** the optional {$n} sits outside a [ … ] segment" ;; esac
    fi
    i=$((i + 1))
  done
  # `instance` reads the root the run starts in, which no argument names.
  [ -z "$reads" ] || [ "$reads" = instance ] || [ -n "$declares_project" ] \
    || defect "**Reads:** $reads needs <project> in **Arguments:**"
}

# The `**Settings:**` tokens: each is NAME={argument}, the argument declared and the name capitals,
# digits and `_`. The split runs with globbing off, as the argument shape's does.
judge_settings() {
  settings_tokens=()
  set -f
  for token in $(field Settings); do
    name="${token%%=*}"
    placeholder="${token#*=}"
    case "$placeholder" in
      "{"*"}") placeholder="${placeholder#"{"}"; placeholder="${placeholder%"}"}" ;;
      *) placeholder="" ;;
    esac
    case "$token" in *=*) ;; *) placeholder="" ;; esac
    if [ -z "$placeholder" ] || [ -z "$(declared_index "$placeholder")" ]; then
      set +f
      defect "**Settings:** '$token' names no argument that **Arguments:** declares — a token is NAME={argument}"
    fi
    case "$name" in
      ""|*[![:upper:][:digit:]_]*) set +f; defect "**Settings:** '$name' — a name is capitals, digits and '_'" ;;
    esac
    settings_tokens+=("$name=$placeholder")
  done
  set +f
}

# --- judge the caller's values against the declaration ------------------------------------
judge_caller_values() {
  if [ "${#values[@]}" -gt "${#names[@]}" ]; then
    die "unexpected argument: ${values[${#names[@]}]} — '$skill' takes ${arguments:-no argument}. $usage"
  fi
  if [ "${#values[@]}" -lt "$required_count" ]; then
    die "'$skill' needs <${names[${#values[@]}]}> — it takes $arguments. $usage"
  fi

  project=""
  i=0
  while [ "$i" -lt "${#values[@]}" ]; do
    n="${names[$i]}"
    v="${values[$i]}"
    [ -n "$v" ] || die "<$n> is empty. $usage"
    case "$n" in
      project)
        case "$v" in
          */*|.*) die "<project> '$v' looks like a path — it is a PROJECT NAME under system/projects/" ;;
        esac
        [ -d "$INSTANCE_ROOT/system/projects/$v" ] \
          || die "no system/projects/$v/ at $INSTANCE_ROOT (is '$v' a real project?)"
        project="$v" ;;
      *path)
        case "$v" in
          "~"/*) p="${HOME}/${v#\~/}" ;;
          /*)    p="$v" ;;
          *)     p="$INSTANCE_ROOT/$v" ;;
        esac
        [ -e "$p" ] || die "<$n> '$v' does not exist" ;;
      reason)
        why="$(PYTHONIOENCODING=utf-8 "$CORE_DIR/tools/locked_python.sh" -c "$REASON_BOUNDS" "$v")" || die "<reason> $why. $usage" ;;
      *)
        case "$v" in
          */*|.*) die "<$n> '$v' looks like a path — it is a bare name" ;;
          -*) die "<$n> '$v' begins with '-' — only a <reason> may. $usage" ;;
        esac ;;
    esac
    echo "Argument:  <$n> $v"
    i=$((i + 1))
  done
}

# --- the programs the run cannot do without -----------------------------------------------
#   After the caller's values: a mistyped argument is the caller's error and is reported first;
#   the toolchain is the machine's.
#   Split with `read -a`, never an unquoted expansion, so a value is never globbed.
judge_requires() {
  read -r -a required <<< "$(field Requires)"
  for program in "${required[@]+"${required[@]}"}"; do
    case "$program" in */*|.*|-*) defect "**Requires:** '$program' is not a bare program name" ;; esac
    command -v "$program" >/dev/null 2>&1 \
      || die "$program not found on PATH — '$skill' requires it ($launcher_md). Install it before launching."
  done
}
