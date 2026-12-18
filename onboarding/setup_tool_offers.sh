#!/usr/bin/env bash
#
# setup_tool_offers.sh — the two stages of setup.sh that offer tools a setup is complete without:
# the code-quality analyzers a walk's code-quality step runs, and the optional tools of the
# doctor's list. setup.sh sources it from the folder it is in, as it sources the doctor; sourcing
# defines functions and runs nothing. It is not run on its own.
#
# Version: 1.0.0 — the code-quality analyzers' offer, and the optional tools' offer moved out of
# setup.sh unchanged

# --- the code-quality analyzers ------------------------------------------------------------------------------
# A walk's code-quality step halts on an analyzer that is missing or at any version but its pin, so each one
# the report shows missing is offered where its stated install, the doctor's, is `brew install`, the two whose
# Homebrew formula is at the pin. Every other analyzer missing or at another version is named for the closing
# words with the command that installs it, and is not run from here.

# setup_quality_tools: walks the code-quality group of the report in the doctor's order. Returns 1 when the run
# is stopped.
setup_quality_tools() {
  local index=-1 label state asked status install
  while [ "$((index += 1))" -lt "${#SETUP_TOOL_LABELS[@]}" ]; do
    label="${SETUP_TOOL_LABELS[$index]}"
    state="${SETUP_TOOL_STATES[$index]}"
    if [ "${SETUP_TOOL_GROUPS[$index]}" != "quality" ] || [ "$state" = "present" ]; then
      continue
    fi
    _quality_install "$label" || install=""
    if [ "$state" = "wrong_version" ]; then
      SETUP_NOT_ASKED+=("$label ${SETUP_TOOL_VERSIONS[$index]}, which the code-quality step does not accept: it needs exactly ${SETUP_TOOL_MINIMUMS[$index]}. A product's docs/code-quality.md gives the commands that install the pinned release on a Mac.")
      continue
    fi
    case "$install" in
      "brew install $label") ;;
      *)
        SETUP_NOT_ASKED+=("$label, which the code-quality step runs: the script does not install it. To install it: $install")
        continue
        ;;
    esac
    if _setup_homebrew_blocked "$label" 0 "$state"; then
      continue
    fi
    _setup_say "" "$label is missing. A walk's code-quality step runs it, and halts without it." "The setup is complete without it."
    asked=0
    setup_ask_yes_no "Install $label with Homebrew?" || asked=$?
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
      SETUP_DECLINED+=("$label")
    fi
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
