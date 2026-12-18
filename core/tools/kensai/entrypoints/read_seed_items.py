#!/usr/bin/env python3
"""Writes the item grammar's reading of a seed's text as one JSON array.

The journey server cannot import the grammar, so it runs this program and reads what it writes.
`run` reads the seed's text from its incoming bytes and writes one object for each item
`kensai.domain.seed_items.parse_items` returns, in its order, each with a `tick`, a `name` and a
`slug`. It restates no rule of the grammar. `main` wires the process's streams to `run`.

The output is ASCII-escaped, so its bytes do not depend on the locale the program runs in.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import BinaryIO, TextIO

# This file runs as a script, which puts only its own folder on the path. The folder that holds
# `kensai` is added from the file's own place, so the repository's core and a pinned copy of it
# each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.domain.seed_items import parse_items  # noqa: E402

__version__ = "1.0.0"


def run(incoming: BinaryIO, outgoing: TextIO, diagnostics: TextIO) -> int:
    """Write the items of the seed text on `incoming` to `outgoing`; return the exit status.

    A text that is not UTF-8 writes one line to `diagnostics`, nothing to `outgoing`, and returns 1.
    """
    try:
        text = incoming.read().decode("utf-8")
    except UnicodeDecodeError as error:
        print(
            f"error: the seed text is not UTF-8 ({error.reason} at byte {error.start}); "
            "give the seed's file as it is saved",
            file=diagnostics,
        )
        return 1
    readings = [
        {
            "tick": None if item.tick is None else item.tick.name.lower(),
            "name": item.name,
            "slug": item.slug,
        }
        for item in parse_items(text)
    ]
    outgoing.write(json.dumps(readings))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write the item grammar's reading of the seed text on standard input as JSON."
    )
    parser.parse_args(argv)
    return run(sys.stdin.buffer, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
