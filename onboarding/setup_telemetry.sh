#!/usr/bin/env bash
#
# setup_telemetry.sh — the telemetry package's part of setup.sh: the version of ka-telemetry a clone
# runs on, the report's state for it, and the offer that installs it in ~/.kensaiapp/venv. setup.sh
# sources it from the folder it is in, as it sources the doctor; sourcing defines functions and one
# variable and runs nothing. It is not run on its own.
#
# Version: 1.0.0 — the telemetry package's pinned version, its state and its offer, sourced by setup.sh

# SETUP_TELEMETRY_VERSION: the ka-telemetry release kensaiapp runs on; the README names the same one.
SETUP_TELEMETRY_VERSION="0.4.1"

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
    "It installs ka-telemetry $SETUP_TELEMETRY_VERSION in ~/.kensaiapp/venv, in your home folder, not in this clone."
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
  if ! "$SETUP_UV" pip install --python "$venv/bin/python" "ka-telemetry==$SETUP_TELEMETRY_VERSION" </dev/null; then
    _setup_stop_failed "Setup stopped: the telemetry package could not be installed."
    return 1
  fi
  SETUP_CHANGED+=("Installed the telemetry package, ka-telemetry $SETUP_TELEMETRY_VERSION, in ~/.kensaiapp/venv")
  return 0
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
