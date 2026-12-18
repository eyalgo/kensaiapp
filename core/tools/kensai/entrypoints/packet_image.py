#!/usr/bin/env python3
"""Print the container image each asked-for language's packet names.

WHY THIS EXISTS: a developer run writes the gate's container evidence, and a later run opens no
packet file. This command hands it each image with the line that names it.

Usage: `packet_image.py <language> [<language> ...]`. It prints one JSON array, one object for each
language in call order, and exits 0. Exit 1 means a file it needs cannot be read, and exit 2 means
the call itself was wrong; neither prints anything on stdout.

`main` is the composition root: the core folder, the file reader and the streams are handed to it,
and `cli` is the one place the real ones are built.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from chain import Files  # noqa: E402

from kensai.domain.language_registry import (  # noqa: E402
    PACKET_ROOT,
    REGISTRY_FILE,
    PacketRow,
    registry_rows,
    row_for,
)
from kensai.domain.packet_image import packet_image  # noqa: E402

_USAGE = "usage: packet_image.py <language> [<language> ...]"
_NO_LANGUAGE = f"packet_image: <language> is required — {_USAGE}"
_UNEXPECTED = "packet_image: unexpected argument '{word}' — " + _USAGE
_NO_IMAGE = "packet_image: no image is given for any language — "
_NO_REGISTRY = _NO_IMAGE + "cannot read the language registry's table in {registry}"
_NO_ENVIRONMENT = (
    _NO_IMAGE + "cannot read the {language} packet's gate environment at {environment}"
)


class Refusal(Exception):
    """No answer for any language; the message is the whole stderr line."""


def main(
    argv: Sequence[str],
    *,
    core_root: Path,
    files: Files,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """The command's whole behaviour."""
    flag = next((word for word in argv if word.startswith("-")), None)
    if not argv or flag is not None:
        print(_NO_LANGUAGE if not argv else _UNEXPECTED.format(word=flag), file=stderr)
        return 2
    try:
        rows = _rows(core_root, files)
        answers = [_answer(word, rows, core_root, files) for word in argv]
    except Refusal as refusal:
        print(refusal, file=stderr)
        return 1
    print(json.dumps(answers, ensure_ascii=False, indent=2), file=stdout)
    return 0


def _rows(core_root: Path, files: Files) -> tuple[PacketRow, ...]:
    registry = core_root / REGISTRY_FILE
    rows = registry_rows(files.read_text(str(registry)) or "")
    if not rows:
        raise Refusal(_NO_REGISTRY.format(registry=registry))
    return rows


def _answer(
    word: str, rows: Sequence[PacketRow], core_root: Path, files: Files
) -> dict[str, object]:
    row = row_for(rows, word)
    if row is None:
        return {"language": word.lower(), "image": None}
    relative = PACKET_ROOT / row.folder / "environment.md"
    text = files.read_text(str(core_root / relative))
    if text is None:
        raise Refusal(
            _NO_ENVIRONMENT.format(language=row.language, environment=core_root / relative)
        )
    found = packet_image(text)
    if found is None:
        return {"language": row.folder, "image": None}
    return {
        "language": row.folder,
        "image": found.image,
        "image_source": {"root": "core", "file": str(relative), "anchor": found.anchor},
        "stated_in": found.stated_in,
    }


def cli() -> int:
    """The one place the real collaborators are built."""
    return main(
        sys.argv[1:],
        core_root=Path(__file__).resolve().parents[3],
        files=Files(),
        stdout=sys.stdout,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(cli())
