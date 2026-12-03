#!/usr/bin/env bash
# run.sh — run every test_*.sh file under one folder, and name each as passed or failed.
#
# WHY THIS EXISTS
#   A shell product has no test framework installed, and the Shell pack says none is needed
#   (`testing.md` § A product's shell has a unit tier of its own). This file is the whole of the
#   unit command: `bash tests/run.sh tests/unit`, run from the product root. It names `bash`, so it
#   never depends on this file's executable bit.
#
# USAGE
#   bash tests/run.sh <folder>
#
#   Exactly one argument, the folder to run, as a path from where you stand. One trailing `/` is
#   taken off. Every regular `test_*.sh` file at any depth under it runs, in path order, each with
#   the bash running this file, from where you stand, with standard input closed. A test passes by
#   exiting 0.
#
# THE CONTRACT
#   stdout   one line per test, after it ends: `<path>: passed` or `<path>: failed`. A test's own
#            output passes through.
#   exit 0   at least one test ran and every one passed.
#   exit 1   a test failed (every test still ran, so each is named), or this file refused: no
#            folder given, the argument is not a folder, or the folder holds no test. A refusal is
#            one line on stderr starting `run.sh:`.
#
# A BASH 3.2 NOTE
#   The loop is fed from a process substitution, never a pipe: a `find | sort | while` loop runs in
#   a subshell on bash 3.2, which has no `lastpipe`, so the failure count set inside it is lost and
#   a failing run would exit 0. Nothing here uses an array, `mapfile` or `declare -A`.
set -euo pipefail

die() { echo "run.sh: $*" >&2; exit 1; }

# --- args ---
[ "$#" -eq 1 ] && [ -n "$1" ] ||
  die "usage: bash $0 <folder> — give one folder, and every test_*.sh file under it runs"
given="$1"
[ -d "$given" ] || die "no folder at $given — name the folder whose test_*.sh files should run"
folder="${given%/}"

# --- run every test, in path order, and keep going after a failure ---
ran=0
failed=0
while IFS= read -r test_path; do
  ran=$((ran + 1))
  # `</dev/null`: a test that reads standard input must not eat this loop's list of tests.
  if "$BASH" "$test_path" </dev/null; then
    echo "$test_path: passed"
  else
    echo "$test_path: failed"
    failed=$((failed + 1))
  fi
done < <(find "$folder" -type f -name 'test_*.sh' | LC_ALL=C sort)

# --- the verdict ---
[ "$ran" -gt 0 ] ||
  die "no test_*.sh file under $folder, so nothing ran — add a test there, or name the folder that holds the tests"
[ "$failed" -eq 0 ] || exit 1
