#!/usr/bin/env python3
"""Add environment entries to a run's settings document.

WHY THIS EXISTS: the skill launcher hands the agent runner one settings document, and that
document already carries the run's telemetry. Each new thing a run must know through its
environment (its phase ledger, its resume setting) would otherwise be spliced into that JSON by
shell text. This command does the merge once, in a language that reads JSON: it keeps every key and
every `env` entry the document holds and adds each `NAME=VALUE` pair, a later pair of a name winning.

Usage: `run_settings.py --settings '<json, or empty>' NAME=VALUE…` prints the merged document on
stdout. A bad document or pair exits 2 with one line on stderr naming which, and prints nothing on
stdout.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence

__version__ = "1.0.0"

_SETTINGS_FLAG = "--settings"


class SettingsError(ValueError):
    """A settings document or a `NAME=VALUE` pair that cannot be merged; the message names which."""


def _load(document: str) -> dict:
    if not document.strip():
        return {}
    try:
        loaded = json.loads(document)
    except ValueError as error:
        raise SettingsError(f"the settings document is not valid JSON ({error})") from error
    if not isinstance(loaded, dict):
        raise SettingsError("the settings document is not a JSON object")
    return loaded


def _split(pair: str) -> tuple[str, str]:
    name, separator, value = pair.partition("=")
    if not separator or not name:
        raise SettingsError(f"'{pair}' is not NAME=VALUE")
    return name, value


def merge_settings(document: str, pairs: Sequence[str]) -> dict:
    """The settings document with each `NAME=VALUE` pair added to its `env`. Raises
    `SettingsError` for a document or a pair that cannot be merged."""
    settings = _load(document)
    if not pairs:
        return settings
    env = settings.get("env", {})
    if not isinstance(env, dict):
        raise SettingsError("the settings document's env is not a JSON object")
    merged = dict(env)
    for pair in pairs:
        name, value = _split(pair)
        merged[name] = value
    return {**settings, "env": merged}


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) < 2 or arguments[0] != _SETTINGS_FLAG:
        print(
            f"run_settings: {_SETTINGS_FLAG} <json, or empty> is required — usage: "
            f"run_settings.py {_SETTINGS_FLAG} '<json>' NAME=VALUE…",
            file=sys.stderr,
        )
        return 2
    try:
        merged = merge_settings(arguments[1], arguments[2:])
    except SettingsError as error:
        print(f"run_settings: {error}", file=sys.stderr)
        return 2
    print(json.dumps(merged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
