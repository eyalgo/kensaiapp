#!/usr/bin/env bash
# pin_arguments.sh — shared argument reader for launchers that accept --instance-root
# Version: 1.0.0 — parse a launcher's leading instance-root flag
#
# A launcher that takes `--instance-root <dir>` then reads it here, in this order: `pin_enter`,
# then `pin_instance_root <its own message prefix> "$@"`, then its own argument loop.
#   - `pin_instance_root` takes a leading `--instance-root <dir>` pair and enters `<dir>`. On
#     success the shell stands in the instance root, `INSTANCE_ROOT` holds it, and
#     `PIN_INSTANCE_ROOT_TAKEN` is the number of arguments for the caller to shift: 2 with a pair,
#     0 without one, where the root is the working directory. It returns 1, enters nothing and
#     says why on one stderr line when the pair has no `<dir>`, an empty one or one that cannot be
#     entered, and when `--instance-root` stands anywhere else.
#   - `pin_argument_refusal <argument>` prints the message for an argument a launcher does not
#     take, which the launcher hands to its own `die`.

pin_instance_root() {
  local identity="$1"
  shift
  local dir="" path position=0 argument
  PIN_INSTANCE_ROOT_TAKEN=0
  if [ "${1:-}" = "--instance-root" ]; then
    if [ "$#" -lt 2 ]; then
      echo "${identity}: '--instance-root' needs a directory after it, and nothing follows it" >&2
      return 1
    fi
    dir="$2"
    if [ -z "${dir}" ]; then
      echo "${identity}: the directory after --instance-root is empty — name a directory, or leave --instance-root out to use the working directory" >&2
      return 1
    fi
    PIN_INSTANCE_ROOT_TAKEN=2
  fi

  # The flag works only as the first argument, so every later one is refused. With no leading pair
  # the first argument is not the flag, and the scan passes it either way.
  for argument in "$@"; do
    position=$((position + 1))
    if [ "${position}" -gt "${PIN_INSTANCE_ROOT_TAKEN}" ] && [ "${argument}" = "--instance-root" ]; then
      echo "${identity}: unknown argument: --instance-root after the first argument — '--instance-root' must be the first argument, and given once" >&2
      return 1
    fi
  done

  if [ -n "${dir}" ]; then
    # `./` keeps `cd` from reading `-` as the previous directory, and from searching `CDPATH`.
    case "${dir}" in
      /*) path="${dir}" ;;
      *) path="./${dir}" ;;
    esac
    if [ ! -d "${path}" ] || ! cd "${path}" 2>/dev/null; then
      echo "${identity}: --instance-root '${dir}' is not a directory this launch can enter" >&2
      return 1
    fi
  fi
  INSTANCE_ROOT="${PWD}"
  return 0
}

# The message for an argument a launcher does not take: `<argument>`.
pin_argument_refusal() {
  if [ -z "$1" ]; then
    printf '%s\n' "unknown argument: '' — the argument is empty"
  else
    printf "unknown argument: '%s'\n" "$1"
  fi
}
