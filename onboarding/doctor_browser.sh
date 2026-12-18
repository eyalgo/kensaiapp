#!/usr/bin/env bash
#
# doctor_browser.sh — the browser part of doctor.sh: whether a clone needs the Chromium its
# projects' behaviour scenarios open, where Playwright keeps it, and the report's line for it.
# doctor.sh sources it from the folder it is in; sourcing defines one variable and functions and
# runs nothing. It is not run on its own, and like the doctor it uses Bash builtins only.
#
# Version: 1.0.0 — the browser's install command, the clone root, the cards' Behave line and the
# browser folder, moved out of doctor.sh unchanged
#
# clone_root and browsers are set here for doctor.sh and setup.sh to read.
# shellcheck disable=SC2034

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
# The blanks a card's value is trimmed of; setup.sh trims a card's field by the same set.
DOCTOR_BLANKS=$' \t'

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
