#!/usr/bin/env bash
#
# render.sh (skill_launch) — builds the run's launch command from what the declaration and the
# caller gave: the model and effort the run goes at, the product directory and the reporter's artifact
# it is handed, the fixed prompt with its values in, and the provider's command line. Sourced by
# <CORE>/launchers/skill/launcher.sh, never run. A sourced library sets no shell options, so every
# function here runs under the options the launcher set, and each is called at the point in the launch
# where its code stood before the split.
# Version: 1.0.0 — split out of core/launchers/skill/launcher.sh, which was over its file budget
#
# WHY THIS EXISTS
#   core/launchers/skill/launcher.sh was 890 lines against the shell budget of 400
#   (core/doctrine/engineering/languages/shell/conventions.md § File and function budget). What the run
#   is handed is one job, and the header sections that describe the provider command moved out with it.
#   The command is built into `launch_argv`, because a function's `set --` changes only its own
#   positional parameters, and the launcher puts that array back as its own.
#
# INTELLIGENCE — THE MODEL AND EFFORT A RUN GOES AT
#   `<skill dir>/intelligence/<provider>.md` (core/doctrine/governance/skill_intelligence.md) holds
#   `**Model:**` and, optionally, `**Effort:**` for one provider. `<CORE>/tools/run_intelligence.py`
#   is the one resolution every instrumented launcher shares — it reads that file through
#   `intelligence.py`, else a named tier through `model_assignment.py` — and its exit status and
#   `source=` answer are what this launcher acts on:
#     0, `source=intelligence`  the file's model goes on as `--model <id>` and its effort, when
#        declared, as `--effort <level>`, raw, on every provider. No Kensaiapp tier is resolved and
#        no agent file is read for a model.
#     0, `source=default`  the skill has no `intelligence/` folder and no tier was named: no
#        `--model` and no effort, so the run goes at the provider's own default.
#     0, `source=tier`  no folder, and the caller named a tier (MODEL TIER below).
#     4  the folder holds no file for the provider: refused naming the missing path, nothing
#        spawned — there is no fallback.
#     2  the file is malformed: refused naming it and why.
#
# MODEL TIER — A SKILL WITH NO INTELLIGENCE, AT A NAMED TIER
#   `--model-tier fable|opus|sonnet|haiku` is judged right after the provider, through
#   <CORE>/tools/model_assignment.py, which refuses any other tier with one line naming the four. It
#   is refused on a skill that has an `intelligence/` folder — whatever the folder holds, a file,
#   none for the provider, or a malformed one (the resolver's exit 6) — because that skill's model
#   and effort come from its intelligence file, not from a tier. On a skill with none the runner is
#   handed `--model-tier`, never the model and effort it resolves to, so the run and its stamp read
#   the one resolver.
#
# THE RUN'S PROVENANCE, STAMPED
#   The one run_telemetry call hands over provider=, model=, effort= and source=, exactly as
#   run_intelligence.py answered them: `intelligence` (the file's values), `tier` (a named tier,
#   model_assignment.py's values) or `default` (neither — no model, no effort). They reach the
#   printed `Telemetry:` line with the rest.
#
# PERMISSIONS / CONTEXT (identical rationale to the sibling launchers)
#   A Claude run is `claude --print --output-format stream-json`, never `claude --bg`, with
#   --permission-mode auto --permission-prompts none: nobody can answer a prompt in an unattended
#   run, and a --print run with no prompt to fall back to denies the action and keeps working rather
#   than waiting (https://code.claude.com/docs/en/permission-modes.md § When auto mode falls back;
#   https://code.claude.com/docs/en/headless.md § Turn off permission prompts in unattended runs).
#   NOT a bypass, NOT --dangerously-skip-permissions — see ~/.claude/CLAUDE.md § Permission mode.
#
# A GROUPED SKILL'S GROUP IS GRANTED
#   A skill at `skills/<group>/.claude/skills/<name>/` is hidden from a session at startup, so a run
#   started without its group never sees the skill it was launched for. When the resolved directory
#   is grouped, `skills/<group>/` is granted with `--add-dir` — on the Codex path. A Claude run
#   reaches the group instead because this launcher grants the skill (`--grant-skill`), which puts
#   the skill's group, and the groups its `depends-on:` names, in the pin's plugin; no group
#   `--add-dir` on that path. The group is read off where the skill lives, never off **Agent:** —
#   a declaration with no **Agent:** still reaches its skill. A flat skill is indexed from cwd and
#   gains no flag.
#   The change chain's plan step is the exception on both paths (THE PLAN STEP'S SERVED SKILLS).
#
# THE PLAN STEP'S SERVED SKILLS
#   KENSAIAPP_SERVED_SKILLS is the change chain's mark on its plan step: core/tools/chain_development.py
#   sets it to 1 on that launch and removes it from every other. This launcher reads it once it has
#   entered its pin, then removes it from its own environment, so no run, watcher or completion shim
#   it starts inherits it. Any value other than empty or 1 is refused before anything spawns.
#   With 1, the Claude branch (claude, hf, ollama) hands the agent runner --served-skills. The runner
#   then fetches development-plan and ad-hoc-plan from the journey server and gives the run that copy
#   in place of the two skills' links in the pin's plugin (core/tools/agent_run.py's header). The
#   Codex branch hands the runner --skill-name <skill> --served-skills in place of --skill-path, and
#   grants no group --add-dir, so the native skill run selects the fetched SKILL.md. The Gemini branch
#   builds the command it builds with the variable unset. With the variable empty or unset, every
#   branch builds the command the launcher's header describes elsewhere.

# --- the provider: the flag, else the variable, else the launcher's entry in .providers.toml ---
resolve_provider() {
  # The reader (core/tools/providers.py) owns that rule and is handed the force; a force is never
  # looked up in the file. An exported-but-empty variable is no force, and an explicitly given empty
  # --provider is no force either — it falls through to the check below and is refused as unknown.
  # `providers.py` imports the intelligence resolver, so both are checked before the reader is run.
  if [ -n "$provider_given" ]; then
    forced="$provider"
  else
    forced="${KENSAIAPP_AGENT_PROVIDER:-}"
  fi
  if [ -n "$provider_given" ] && [ -z "$forced" ]; then
    provider=""
  else
    [ -f "$PROVIDERS_TOOL" ] || die "no provider reader at $PROVIDERS_TOOL"
    [ -f "$RUN_INTELLIGENCE" ] || die "no intelligence resolver at $RUN_INTELLIGENCE"
    provider_err="$(mktemp "${TMPDIR:-/tmp}/kensaiapp-skill-provider.XXXXXX")"
    provider="$("$CORE_DIR/tools/locked_python.sh" "$PROVIDERS_TOOL" launcher skill --instance-root "$INSTANCE_ROOT" --forced "$forced" 2>"$provider_err")" && rc=0 || rc=$?
    provider_msg="$(cat "$provider_err")"
    rm -f "$provider_err"
    [ "$rc" -eq 0 ] || die "${provider_msg:-could not read the provider for the skill launcher}"
  fi
  case "$provider" in
    claude|codex|gemini|hf|ollama) ;;
    *) die "unknown provider '$provider' — available providers: claude, codex, gemini, hf, ollama. $usage" ;;
  esac
  echo "Provider:  $provider"

  # A caller-named tier is judged here, right after the provider and before the skill: which tiers
  # exist is a property of the call, not of the skill (MODEL TIER above). model_assignment.py owns
  # the vocabulary and says what it is when it refuses. What the tier resolves to is not kept here:
  # run_intelligence.py resolves it again below, as the one answer the run and its stamp share.
  if [ -n "$model_tier" ]; then
    [ -f "$MODEL_ASSIGNMENT" ] || die "no model-tier resolver at $MODEL_ASSIGNMENT"
    tier_err="$(mktemp "${TMPDIR:-/tmp}/kensaiapp-skill-tier.XXXXXX")"
    "$CORE_DIR/tools/locked_python.sh" "$MODEL_ASSIGNMENT" --provider "$provider" --tier "$model_tier" >/dev/null 2>"$tier_err" && rc=0 || rc=$?
    tier_msg="$(cat "$tier_err")"
    rm -f "$tier_err"
    [ "$rc" -eq 0 ] || die "--model-tier '$model_tier' refused — ${tier_msg#model-assignment: }"
  fi
}

# The run's model and effort: the one resolution (INTELLIGENCE in launcher.sh) — the skill's
# intelligence file for this provider, else the named tier, else neither.
resolve_intelligence() {
  resolution_args=(--provider "$provider" --skill-dir "$skill_dir")
  [ -z "$model_tier" ] || resolution_args+=(--tier "$model_tier")
  intelligence_err="$(mktemp "${TMPDIR:-/tmp}/kensaiapp-skill-intelligence.XXXXXX")"
  intelligence_out="$("$CORE_DIR/tools/locked_python.sh" "$RUN_INTELLIGENCE" "${resolution_args[@]}" 2>"$intelligence_err")" && rc=0 || rc=$?
  intelligence_msg="$(cat "$intelligence_err")"
  rm -f "$intelligence_err"
  # The resolver's status is what this file acts on, and this file never tests the directory. 6 is a
  # tier named for a skill that HAS an intelligence/ folder, refused whatever that folder holds — a
  # file for this provider, none, or a malformed one: the folder existing is the skill declaring its
  # own intelligence, and a tier must not silently win over it or lose to it. 4 and 2 carry
  # intelligence.py's own message. There is no 3: an absent folder is answered as `tier` or
  # `default` by the resolver itself (5, an unknown tier, was refused above before the skill).
  case "$rc" in
    0) ;;
    6) die "--model-tier is refused for '$skill' — its model and effort come from its intelligence file, not from a tier ($skill_dir/intelligence/)" ;;
    4) die "$intelligence_msg" ;;
    2) defect "$intelligence_msg" ;;
    *) die "could not read the intelligence for '$skill' — $intelligence_msg" ;;
  esac
  model="$(printf '%s\n' "$intelligence_out" | sed -n 's/^model=//p')"
  effort="$(printf '%s\n' "$intelligence_out" | sed -n 's/^effort=//p')"
  source="$(printf '%s\n' "$intelligence_out" | sed -n 's/^source=//p')"
  case "$source" in
    intelligence) echo "Intelligence: $skill_dir/intelligence/$provider.md" ;;
    tier)         echo "Intelligence: none — tier $model_tier: $model${effort:+ at $effort}" ;;
    default)      echo "Intelligence: none — provider default" ;;
    *) die "could not read the intelligence for '$skill' — the resolver answered no source" ;;
  esac
}

# --- a project's product directory, granted best-effort -----------------------------------
resolve_product_grant() {
  add_dir=""
  product_path=""
  if [ -n "$project" ]; then
    project_md="$INSTANCE_ROOT/system/projects/$project/project.md"
    if [ ! -f "$project_md" ]; then
      echo "          (warning: no project card at $project_md — no product directory granted)"
    else
      raw_path="$(grep -m1 -E '^\*\*Product path:\*\*' "$project_md" \
        | sed -E 's/^\*\*Product path:\*\*[[:space:]]*//; s/[[:space:]]*<!--.*$//; s/[[:space:]]*$//' || true)"
      if [ -z "$raw_path" ]; then
        echo "          (warning: no 'Product path:' line in $project_md — no product directory granted)"
      else
        case "$raw_path" in
          "~"/*) product_path="${HOME}/${raw_path#\~/}"; add_dir=1 ;;
          /*)    product_path="$raw_path";              add_dir=1 ;;
          *)     product_path="$INSTANCE_ROOT/$raw_path" ;;   # internal: covered by cwd, no --add-dir
        esac
        if [ -n "$add_dir" ] && [ ! -d "$product_path" ]; then
          echo "          (warning: Product path: $product_path does not exist — no product directory granted)"
          add_dir=""
        fi
        echo "Product:   $product_path"
      fi
    fi
  fi
}

# --- the completion message's reporter, and what it reads -------------------------------
#   Best-effort, as the grant above: a path that is not there warns and falls back to `generic`.
resolve_reporter_artifact() {
  watch_reporter="${reporter:-generic}"
  artifact_path=""
  if [ -n "$reads" ]; then
    case "$reads" in
      product) artifact_path="$product_path" ;;
      project) [ -z "$project" ] || artifact_path="$INSTANCE_ROOT/system/projects/$project" ;;
      instance) artifact_path="$INSTANCE_ROOT" ;;
    esac
    if [ -z "$artifact_path" ] || [ ! -d "$artifact_path" ]; then
      echo "          (warning: nothing for the $reporter reporter to read${artifact_path:+ at $artifact_path} — the completion message falls back to generic)"
      watch_reporter="generic"
      artifact_path=""
    fi
  fi
  echo "Reporter:  $watch_reporter${artifact_path:+ reads $artifact_path}"
}

# --- render the fixed prompt ------------------------------------------------------------
# Echoes a declared argument's value, or nothing when the caller did not give it.
value_of() {
  local idx
  idx="$(declared_index "$1")"
  if [ "$idx" -lt "${#values[@]}" ]; then printf '%s' "${values[$idx]}"; fi
}

render_prompt() {
  rendered=""
  rest="$prompt"
  while case "$rest" in *"["*) true ;; *) false ;; esac; do
    rendered="$rendered${rest%%"["*}"
    rest="${rest#*"["}"
    segment="${rest%%"]"*}"
    rest="${rest#*"]"}"
    keep=1
    for n in ${names[@]+"${names[@]}"}; do
      case "$segment" in
        *"{$n}"*) [ -n "$(value_of "$n")" ] || keep="" ;;
      esac
    done
    [ -z "$keep" ] || rendered="$rendered$segment"
  done
  rendered="$rendered$rest"

  # One left-to-right pass, so a value is never itself scanned for a placeholder.
  run_prompt=""
  rest="$rendered"
  while case "$rest" in *"{"*) true ;; *) false ;; esac; do
    run_prompt="$run_prompt${rest%%"{"*}"
    rest="${rest#*"{"}"
    placeholder="${rest%%"}"*}"
    rest="${rest#*"}"}"
    run_prompt="$run_prompt$(value_of "$placeholder")"
  done
  run_prompt="$run_prompt$rest"
}

# The run's settings: each `**Settings:**` token whose argument the caller gave, as `NAME=value`, in
# `settings_pairs`. A token whose optional argument was not given is dropped, as a `[ … ]` segment is.
render_settings() {
  settings_pairs=()
  for token in ${settings_tokens[@]+"${settings_tokens[@]}"}; do
    value="$(value_of "${token#*=}")"
    [ -z "$value" ] || settings_pairs+=("${token%%=*}=$value")
  done
}

# The run's phase ledger and its rendered settings, added to the settings document the provider
# branches hand on: the ledger is the run log's path with `.jsonl` replaced by `.phases.jsonl`.
# Called once `run_log` is known and before `build_launch_command` reads INSTRUMENT_RUN_SETTINGS.
merge_run_settings() {
  phase_ledger="${run_log%.jsonl}.phases.jsonl"
  INSTRUMENT_RUN_SETTINGS="$("$CORE_DIR/tools/locked_python.sh" "$RUN_SETTINGS" --settings "${INSTRUMENT_RUN_SETTINGS:-}" \
    "KENSAIAPP_PHASE_LEDGER=$phase_ledger" ${settings_pairs[@]+"${settings_pairs[@]}"})" \
    || die "could not add the run's phase ledger and settings to its settings document"
}

# --- build the launch command: the declared prompt, agent and provider ------------------
# What the run goes at, handed to the runner the same way on every provider branch below. A tier is
# handed over AS the tier, never as the --model/--effort it resolved to: agent_run.py refuses a raw
# `--effort xhigh` for a non-Claude provider, yet runs Codex's own `fable` tier at xhigh, so the
# resolved pair would refuse a legal tier. An intelligence file's model and effort go on raw.
build_launch_command() {
  intelligence_args=()
  if [ "$source" = tier ]; then
    intelligence_args=(--model-tier "$model_tier")
  else
    [ -z "$model" ] || intelligence_args+=(--model "$model")
    [ -z "$effort" ] || intelligence_args+=(--effort "$effort")
  fi

  if [ "$provider" = claude ] || [ "$provider" = hf ] || [ "$provider" = ollama ]; then
    # `hf` and `ollama` are the Claude run aimed at another endpoint, so they take this branch and
    # the runner's `--provider "$provider"` picks the adapter; the Codex and Gemini branches below
    # stay as they are.
    # The adapter builds the whole command (Task 13) — `--shape turn` is `claude --print
    # --output-format stream-json`, named up front with a session id. The group `--add-dir` is
    # absent on this path (the skill is granted with --grant-skill, so its group reaches the run
    # through the pin's plugin, except with served skills, where the plan step's two skills come
    # from the runner's copy); the product `--add-dir` rides through --add-dir below, and
    # INSTRUMENT_RUN_SETTINGS is handed to the adapter as the caller's own --settings rather than
    # appended a second time (it folds into the pin's one merged document).
    set -- "$CORE_DIR/tools/locked_python.sh" "$AGENT_RUN" --provider "$provider" --shape turn --pin auto \
      --instance-root "$INSTANCE_ROOT" --prompt "$run_prompt" --grant-skill "$skill"
    [ -z "$served_skills" ] || set -- "$@" --served-skills
    [ -z "$agent" ] || set -- "$@" --agent "$agent"
    set -- "$@" ${intelligence_args[@]+"${intelligence_args[@]}"}
    [ -z "$add_dir" ] || set -- "$@" --add-dir "$product_path"
    [ -z "${INSTRUMENT_RUN_SETTINGS:-}" ] || set -- "$@" --settings "$INSTRUMENT_RUN_SETTINGS"
  else
    if [ "$provider" = gemini ]; then
      set -- "$CORE_DIR/tools/locked_python.sh" "$AGENT_RUN" --provider gemini --prompt "$run_prompt" \
        --core-dir "$CORE_DIR" --instance-root "$INSTANCE_ROOT" \
        --add-dir "$skill_dir"
      set -- "$@" ${intelligence_args[@]+"${intelligence_args[@]}"}
      [ -z "$agent" ] || set -- "$@" --agent "$agent"
      [ -z "$group_dir" ] || set -- "$@" --add-dir "$group_dir"
      [ -z "$add_dir" ] || set -- "$@" --add-dir "$product_path"
      # The run's telemetry, handed over as the Codex branch below does. `agy` takes no settings
      # file, so the adapter turns the document's `env` into the leading `env` prefix that carries
      # the printed run ID; without it a Gemini dry run printed a run ID its command never held.
      [ -z "${INSTRUMENT_RUN_SETTINGS:-}" ] || set -- "$@" --settings "$INSTRUMENT_RUN_SETTINGS"
    else
      codex_prompt="You are running a Kensaiapp unattended skill${agent:+ as the $agent agent}. "
      codex_prompt+="For every instruction in this run, <CORE> resolves to: $CORE_DIR. "
      codex_prompt+="The instance root is: $INSTANCE_ROOT. "
      if [ -n "$agent" ]; then
        codex_prompt+="Before doing anything else, read and follow the agent instructions in: $agent_file. "
        [ "$provider" = codex ] || codex_prompt+="Then read and follow the skill instructions in: $skill_dir/SKILL.md. "
      else
        [ "$provider" = codex ] || codex_prompt+="Before doing anything else, read and follow the skill instructions in: $skill_dir/SKILL.md. "
      fi
      codex_prompt+="Execute this fixed task: $run_prompt"

      set -- "$CORE_DIR/tools/locked_python.sh" "$AGENT_RUN" --provider "$provider" --prompt "$codex_prompt" \
        --core-dir "$CORE_DIR"
      set -- "$@" ${intelligence_args[@]+"${intelligence_args[@]}"}
      # With served skills the runner selects the fetched SKILL.md, and the group folder, which
      # is the skill folder, is not granted.
      codex_group_dir="$group_dir"
      if [ "$provider" = codex ]; then
        if [ -n "$served_skills" ]; then
          set -- "$@" --skill-name "$skill" --served-skills
          codex_group_dir=""
        else
          set -- "$@" --skill-name "$skill" --skill-path "$skill_dir/SKILL.md"
        fi
      fi
      # Codex takes the agent in the prompt, not as `--agent`, so the seat is named on its own.
      [ -z "$agent" ] || set -- "$@" --seat "$agent"
      [ -n "$codex_group_dir" ] && set -- "$@" --add-dir "$codex_group_dir"
      [ -n "$add_dir" ] && set -- "$@" --add-dir "$product_path"
      # The run's telemetry, as the Claude branch hands it over: the adapter turns it into the
      # `env` prefix that carries the printed run ID and Codex's own exporter config.
      [ -z "${INSTRUMENT_RUN_SETTINGS:-}" ] || set -- "$@" --settings "$INSTRUMENT_RUN_SETTINGS"
    fi
  fi
  launch_argv=("$@")
}
