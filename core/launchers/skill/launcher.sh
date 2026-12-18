#!/usr/bin/env bash
#
# launcher.sh (skill) — the one launcher for every skill that declares an unattended launch. It
# reads that skill's own `launcher.md` and starts the run the file describes through the selected
# provider: the one --provider names, else KENSAIAPP_AGENT_PROVIDER, else this launcher's
# `launchers.skill` entry in .providers.toml at the instance root, else a refusal. Whichever
# provider that is, the run is one detached process the provider-neutral agent runner starts and
# one watcher observes.
# Version: 4.12.0 — apply one rule for instance-root and refuse stray launcher arguments
# Version: 4.11.0 — a launched developer run gets each phase prompt only in its phase
# Version: 4.10.0 — the change chain's plan step runs on the Tech Lead's two skills, fetched from the journey server by the agent runner
# Version: 4.9.2 — a launched run's seat is read, not judged — the launcher stamps it and every seat gate checks it
# Version: 4.9.1 — launchers run on the locked Python
# Version: 4.9.0 — skill launcher runs on the package's turn-on through a thin helper
# Version: 4.8.1 — launchers and launch scripts take a portable mktemp template, so they run on Linux
# Version: 4.8.0 — ollama is a provider — a launch can run on the owner's local Ollama models
# Version: 4.7.0 — the board drops a halt another launcher resumed, and shows a single skill run
# Version: 4.6.0 — the 19 agents load from their groups — agent files move to skills/<agent>/.claude/agents/ and every reader resolves them there
# Version: 4.5.0 — the providers file lives in the instance — each instance reads its own .providers.toml, and a tracked .providers.toml.example is the template
# Version: 4.4.0 — the launchers accept hf — the seven launchers, the run tools and the structure map take hf as a Claude run aimed at Hugging Face's router
# Version: 4.3.0 — a stop ends the wait — one shared stop that ends a live walk across chain, chain_development and build_idea, marks it ended with a reason and leaves the state file readable
# Version: 4.2.0 — a pinned run sees only its own skill group
# Version: 4.1.0 — the eight skill launchers read their provider from the central providers file and refuse naming the entry when it is missing — no literal claude
# Version: 4.0.0 — the providers file is reverted — every provider is back in code, and SDD runs on one provider again
# Version: 3.6.0 — a skill launched on its own reads its provider from providers.toml
# Version: 3.5.0 — experience-voice and experience-visual launch through the skill launcher
# Version: 3.4.0 — kensaiapp-writing-bar launches through the skill launcher
# Version: 3.3.0 — the eleven other instrumented launchers stamp provider, model, effort and source through one shared resolution
# Version: 3.2.1 — Gemini launcher runs are handed the run ID and OTEL settings; agy 1.2.13 cannot emit, so the change is not reached
# Version: 3.2.0 — runs record provider, model, effort and source, and run_provenance.py finds them by run ID
# Version: 3.1.0 — a Codex launcher run emits to the receiver
# Version: 3.0.0 — Grok is removed — the providers are Claude, Codex and Gemini
# Version: 2.4.0 — chain skills carry their own intelligence — model and effort set per skill in intelligence/<provider>.md, no agent pins a model
# Version: 2.3.0 — adapt Google Gemini as fourth model provider
# Version: 2.2.0 — Load Codex skills natively from the current pin across all three launchers
# Version: 2.1.0 — Grok runs as a provider, model and effort
# Version: 2.0.0 — the three chains run Claude as a detached claude -p process, not claude --bg
# Version: 1.8.0 — a launcher.md effort reaches the run — agent_run.py takes --effort, the skill launcher forwards **Effort:**, twenty chain-started declarations carry their levels
# Version: 1.7.2 — the first refactor sweep of core/launchers: four behaviour-neutral packets and its report
# Version: 1.7.1 — a dry run with no pin in force still resolves its agent file
# Version: 1.7.0 — a run keeps the version it started on — every launcher enters a pin of core/, .claude/ and skills/
# Version: 1.6.0 — enable provider-neutral unattended execution with Codex
# Version: 1.5.0 — the skill launcher looks the skill up under the host root, so a satellite needs no skills symlink
# Version: 1.4.0 — nemawashi-unpick launches through the skill launcher, which gains a bounded reason argument
# Version: 1.3.0 — a launcher.md may name its completion reporter, and the eight product declarations do
# Version: 1.2.0 — tobiishi-open moves to the skills/pm/ group, and the skill launcher grants a grouped skill its group
# Version: 1.1.0 — the skill launcher's message names the instance and the project beside the skill
# Version: 1.0.0 — created in place under the bare-identity folder name <CORE>/launchers/skill/
#   (no relocation, no prior name, so no provenance block).
#
# WHAT IS GENERAL HERE, AND WHAT IS THE SKILL'S
#   This file names no skill. What differs from one skill to the next — the agent, the arguments the
#   run takes, the prompt it receives and the reporter its completion message is written by — is
#   read from `<skill dir>/launcher.md`, and the model and effort the run goes at from
#   `<skill dir>/intelligence/<provider>.md` (INTELLIGENCE below).
#   What is the same for every run — resolving <CORE> and the instance, refusing a malformed call
#   before anything spawns, the telemetry tag, `--dry-run`, the detach and the completion
#   notification — lives here, once. A skill gains a launch by gaining a `launcher.md`; neither its
#   SKILL.md nor this file changes.
#
# WHY A LAUNCHER (same reason as every sibling)
#   A session asked to "run this skill" *composes* the run's prompt, and that is the one place
#   stray context leaks in. The prompt is a FIXED literal in launcher.md; a caller passes only the
#   argument values that file declares. Nothing else a caller types reaches the run.
#
# THE launcher.md CONTRACT, INTELLIGENCE, MODEL TIER, THE RUN'S PROVENANCE, GROUPED SKILLS, SERVED SKILLS, PERMISSIONS
#   Described beside the code they govern: the contract of a declaration and what an argument
#   name means in core/tools/kensai/entrypoints/skill_launch/declaration.sh, and the run's model,
#   effort, provider and command in core/tools/kensai/entrypoints/skill_launch/render.sh. This
#   file sources both.
#
# THE SKILLS ARE THE HOST'S
#   The skill is looked up under the host root, `<CORE>/..`, which this launcher knows from its own
#   path — not under the instance root it was started from. Under a pin, `<CORE>/..` is the pin root,
#   so the skill is looked up in the pin. A satellite binds <CORE> to its host and holds no skills, so
#   looking under the satellite only ever reached the host through a `skills` symlink. In the host
#   itself the two roots are the same directory and nothing changes. The agent file, the project and
#   the cwd stay the instance's. LAUNCH_SKILL_SKILLS_ROOT overrides the host root, for the tests.
#
# NO WORKTREE IS OPENED
#   The run works in the instance root this launcher sets as its working directory; whether the
#   skill opens a worktree of its own is that skill's.
#
# USAGE
#   <CORE>/launchers/skill/launcher.sh <skill> [<argument>...] [--provider claude|codex|gemini|hf|ollama] [--model-tier fable|opus|sonnet|haiku] [--dry-run] [--keep-awake]
#            (run from the instance root)
#     <skill>       a skill NAME whose directory holds a launcher.md — never a path
#     <argument>    the values launcher.md's **Arguments:** declares, in its order
#     --dry-run     print the resolved skill, its arguments and the exact provider command; launch nothing
#     --keep-awake  keep the Mac awake for the observed run's duration, whatever the provider
#     --provider    claude, codex, gemini, hf or ollama; else KENSAIAPP_AGENT_PROVIDER, else the
#                   `launchers.skill` entry of .providers.toml at the instance root, else a
#                   refusal — there is no default. An hf run is the Claude run, aimed at Hugging
#                   Face's router, and it is refused unless ~/.env holds a non-empty HF_TOKEN.
#                   An ollama run is the Claude run, aimed at the local Ollama server, and it is
#                   refused unless that server answers
#     --model-tier  run a skill with no intelligence/ folder at this tier (MODEL TIER above)
#     --instance-root <dir>   override the instance root (default: cwd); must come first
#   The four flags may sit anywhere after <skill>. Any other argument starting with '--', or
#   starting with '-' and holding no space, and any value past the ones launcher.md declares, is
#   REFUSED, never silently ignored. An argument starting with a single '-' and holding a space is
#   a value, which only a <reason> accepts.
#
# COMPLETION NOTIFICATION
#   agent_run.py --background starts the run as a detached process and returns its pid, the log it
#   writes (system/logs/<provider>-<skill>-<UTC stamp>-<pid>.jsonl — Claude's stream-json, Codex's
#   JSONL) and, for Claude, the session id it named the conversation with. watch_process.py observes
#   that process through detach_process_watcher.sh until the provider ends the turn, and reports
#   through KENSAIAPP_NOTIFIER, hands the chain's DETACH_WATCHER_ON_COMPLETE hook its outcome, and
#   owns the reporter and keep-awake contract. With no executable notifier the watch still runs, so
#   a chain's hook still fires. Override the pair with LAUNCH_SKILL_WATCHER / LAUNCH_SKILL_NOTIFIER.
#
# THE SHARED HOMES (<CORE>/tools/agent_run.py, <CORE>/tools/detached_run.sh,
#                   <CORE>/tools/detach_process_watcher.sh, <CORE>/tools/run_telemetry.sh,
#                   <CORE>/tools/skill_path.py)
#   Sourced or called, never hand-copied. No env override: no test or caller ever wants a stub in
#   their place, only the real files at their real relative depth.
#
#
set -euo pipefail

# --- resolve the instance root (the caller's cwd) and cd there ----------------------
#   This tool lives in <CORE>/launchers/skill/ and is shared across instances, so it CANNOT derive
#   its instance from its own location. The instance is the caller's cwd; --instance-root
#   overrides. The cd is load-bearing: the selected provider inherits THIS shell's cwd.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # <CORE>/launchers/skill
CORE_DIR="${SCRIPT_DIR%/launchers/*}"
[ "$CORE_DIR" != "$SCRIPT_DIR" ] || { echo "skill: no /launchers/ ancestor above $SCRIPT_DIR — refusing to guess <CORE>" >&2; exit 1; }
SCRIPT_PATH="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"
# shellcheck source=/dev/null
source "$CORE_DIR/tools/pin_run.sh"
pin_enter "$CORE_DIR" "$SCRIPT_PATH" "$@" || exit $?
source "$CORE_DIR/tools/kensai/domain/pin_arguments.sh"
pin_instance_root skill "$@" || exit 1   # sets INSTANCE_ROOT, absolute, and stands in it
shift "$PIN_INSTANCE_ROOT_TAKEN"
SKILLS_ROOT="${LAUNCH_SKILL_SKILLS_ROOT:-${CORE_DIR%/core}}"   # the host root — THE SKILLS ARE THE HOST'S

# Completion-notification pair (see the watcher block at the bottom).
WATCHER="${LAUNCH_SKILL_WATCHER:-$CORE_DIR/tools/watch_process.py}"
NOTIFIER="${LAUNCH_SKILL_NOTIFIER:-${KENSAIAPP_NOTIFIER:-}}"
DETACH_LIB="$CORE_DIR/tools/detach_process_watcher.sh"
RUN_LIB="$CORE_DIR/tools/detached_run.sh"
INSTRUMENT_LIB="$CORE_DIR/tools/run_telemetry.sh"
RESOLVER="$CORE_DIR/tools/skill_path.py"
AGENT_RUN="$CORE_DIR/tools/agent_run.py"
RUN_INTELLIGENCE="$CORE_DIR/tools/run_intelligence.py"
PROVIDERS_TOOL="$CORE_DIR/tools/providers.py"
MODEL_ASSIGNMENT="$CORE_DIR/tools/model_assignment.py"
PIN_TOOL="$CORE_DIR/tools/pin.py"
RUN_SETTINGS="$CORE_DIR/tools/kensai/entrypoints/run_settings.py"
SKILL_LAUNCH_DIR="$CORE_DIR/tools/kensai/entrypoints/skill_launch"   # the two libraries this file sources
for part in declaration render; do
  [ -f "$SKILL_LAUNCH_DIR/$part.sh" ] || { echo "skill: no $part library at $SKILL_LAUNCH_DIR/$part.sh" >&2; exit 1; }
done
# shellcheck source=/dev/null
source "$SKILL_LAUNCH_DIR/declaration.sh"
# shellcheck source=/dev/null
source "$SKILL_LAUNCH_DIR/render.sh"

die() { echo "skill: $*" >&2; exit 1; }

# The change chain's mark on its plan step (THE PLAN STEP'S SERVED SKILLS): read, then removed
# before this file starts anything else, so nothing it starts inherits it.
served_skills="${KENSAIAPP_SERVED_SKILLS:-}"
unset KENSAIAPP_SERVED_SKILLS
case "$served_skills" in
  ""|1) ;;
  *) die "KENSAIAPP_SERVED_SKILLS is '$served_skills', and only 1 or empty is accepted — the change chain sets it to 1 on its plan step's launch" ;;
esac

usage="usage: <CORE>/launchers/skill/launcher.sh <skill> [<argument>...] [--provider claude|codex|gemini|hf|ollama] [--model-tier fable|opus|sonnet|haiku] [--dry-run] [--keep-awake]"

# --- args ----------------------------------------------------------------------------
skill="${1:-}"
case "$skill" in
  ""|-*) die "$usage
    <skill> is required — a skill whose directory holds a launcher.md" ;;
esac
shift

case "$skill" in
  */*|.*) die "'$skill' looks like a path — this launcher takes a SKILL NAME, and the launcher.md it reads is derived from it, never typed directly. $usage" ;;
esac

dry_run=""
keep_awake=""
provider=""
provider_given=""   # --provider was on the command line, whatever its value (an empty one is refused)
model_tier=""
values=()
while [ $# -gt 0 ]; do
  arg="$1"
  case "$arg" in
    --dry-run)    dry_run=1 ;;
    --keep-awake) keep_awake=1 ;;
    --provider)
      [ $# -ge 2 ] || die "--provider needs claude, codex, gemini, hf or ollama. $usage"
      provider="$2"
      provider_given=1
      shift ;;
    --model-tier)
      [ $# -ge 2 ] || die "--model-tier needs fable, opus, sonnet or haiku. $usage"
      model_tier="$2"
      shift ;;
    --*) die "unknown argument: $arg — the prompt is fixed; the only flags are --provider, --model-tier, --dry-run and --keep-awake. $usage" ;;
    -*[[:space:]]*) values+=("$arg") ;;
    -*) die "unknown argument: $arg — the prompt is fixed; the only flags are --provider, --model-tier, --dry-run and --keep-awake. $usage" ;;
    *)  values+=("$arg") ;;
  esac
  shift
done

resolve_provider

# --- the skill must resolve, and must declare a launch --------------------------------
resolved_err="$(mktemp "${TMPDIR:-/tmp}/kensaiapp-skill-resolve.XXXXXX")"
resolved="$("$CORE_DIR/tools/locked_python.sh" "$RESOLVER" "$skill" --root "$SKILLS_ROOT" 2>"$resolved_err")" && rc=0 || rc=$?
resolve_msg="$(cat "$resolved_err")"
rm -f "$resolved_err"
case $rc in
  0) skill_dir="$resolved" ;;
  3) die "no skill named '$skill' under $SKILLS_ROOT" ;;
  4) die "'$skill' is ambiguous — $resolve_msg" ;;
  *) die "could not resolve '$skill' — $resolve_msg" ;;
esac

launcher_md="$skill_dir/launcher.md"
[ -f "$launcher_md" ] || die "no launcher.md at $launcher_md — '$skill' declares no unattended launch"

group_dir=""
case "$skill_dir" in
  "$SKILLS_ROOT/skills/"*"/.claude/skills/$skill") group_dir="${skill_dir%"/.claude/skills/$skill"}" ;;
esac

echo "Skill:     $skill"
echo "Launcher:  $launcher_md"
[ -z "$group_dir" ] || echo "Group:     $group_dir"

# --- read the declaration -------------------------------------------------------------
read_declaration
resolve_intelligence
judge_agent
judge_reporter
judge_arguments
judge_prompt
judge_settings
judge_caller_values
judge_requires
resolve_product_grant
resolve_reporter_artifact
render_prompt
render_settings

# --- tag this run before it spawns (the telemetry helper over the package's turn-on) ---------
#   Unconditional, not behind a flag. Called ahead of the dry-run branch too, so a dry run states
#   the arm it would run under; the exports it makes die with this script when --dry-run exits.
#   A settings document inherited from whatever started this launcher is never this run's, so it is
#   dropped here, before the helper is looked for: a missing helper must not forward it either.
unset INSTRUMENT_RUN_SETTINGS
if [ -f "$INSTRUMENT_LIB" ]; then
  # shellcheck source=/dev/null
  source "$INSTRUMENT_LIB"
  run_telemetry skill="$skill" project="$project" provider="$provider" model="$model" effort="$effort" source="$source"
else
  echo "          (no instrument library at $INSTRUMENT_LIB — run uninstrumented)"
fi

[ -f "$AGENT_RUN" ] || die "no provider runner at $AGENT_RUN"
[ -f "$RUN_LIB" ] || die "no detached-run library at $RUN_LIB"
# shellcheck source=/dev/null
source "$RUN_LIB"

run_log="$INSTANCE_ROOT/system/logs/$provider-$skill-$(date -u +%Y%m%d-%H%M%S)-$$.jsonl"
merge_run_settings
build_launch_command
set -- "${launch_argv[@]}" --background --log "$run_log"

if [ -n "$dry_run" ]; then
  echo "DRY RUN — would launch:"
  print_detached_run "$@" || die "the $provider launch was refused — nothing would launch"
  exit 0
fi

# --- the message's headline: where the run happened ---------------------------------
common_dir="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
if [ -n "$common_dir" ]; then
  instance="$(basename "$(dirname "$common_dir")")"
else
  instance="$(basename "$INSTANCE_ROOT")"
fi
label="$instance · ${project:+$project · }$skill"

# --- launch: one detached process, whichever the provider (the shared home) --------------
mkdir -p "$INSTANCE_ROOT/system/logs"

# --- a run no engine started names its own identity, so the board can see it ---------------
#   An engine's launch writes into the engine's state file, which `chain_board.py` reads. A single
#   run has none, so it records its identity and a run record beside the state files, one pair per
#   skill and project, each run overwriting the last. `chain_board.py` reads the record and shows the
#   run while its identity is live.
skill_run_record=""
skill_run_started="$(date -u +%Y-%m-%dT%H:%M:%S+00:00)"
if [ -z "${DETACHED_RUN_IDENTITY_FILE:-}" ]; then
  skill_run_stem="$INSTANCE_ROOT/system/logs/skill-$skill${project:+@$project}"
  DETACHED_RUN_IDENTITY_FILE="$skill_run_stem.identity.json"
  skill_run_record="$skill_run_stem.run.json"
fi

echo "Launching $skill run through $provider (background)…"
start_detached_run "$@" || die "the $provider launch did not start — nothing launched"
announce_detached_run "$run_log"

# --- background the completion watcher, through the shared home --------------------
#   A missing library is reported and skipped, never fatal — the primary run has already launched.
if [ -f "$DETACH_LIB" ]; then
  # shellcheck source=/dev/null
  source "$DETACH_LIB"
  detach_process_watcher \
    --watcher "$WATCHER" --provider "$provider" --notifier "$NOTIFIER" \
    --instance-root "$INSTANCE_ROOT" --label "$label" --log-stem "$skill" \
    --reporter "$watch_reporter" --pid "$DETACHED_RUN_PID" --run-log "$run_log" \
    ${artifact_path:+--artifact-path "$artifact_path"} \
    ${keep_awake:+--keep-awake}
else
  echo "          (no completion-watch library at $DETACH_LIB — completion watch skipped)"
fi

# --- record who this launch is, for the engine that named a file for it ---------------------
#   After the watcher block, so its pid is known. A no-op when the engine named no file, and it
#   never fails the launch (`core/tools/detached_run.sh`).
record_detached_run_identity

# --- the run record the board reads, for a run no engine started --------------------------------
#   Written beside its target and moved into place, so the board never reads half a file. A record
#   that cannot be written costs a note, never the launch.
if [ -n "$skill_run_record" ]; then
  "$CORE_DIR/tools/locked_python.sh" -c 'import json, sys; print(json.dumps(dict(zip(("skill", "project", "started_at", "identity"), sys.argv[1:]))))' \
    "$skill" "$project" "$skill_run_started" "$DETACHED_RUN_IDENTITY_FILE" >"$skill_run_record.tmp" \
    && mv -f "$skill_run_record.tmp" "$skill_run_record" \
    || echo "(could not write the run record at $skill_run_record — the board will not show this run)" >&2
fi
