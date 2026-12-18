"""The file `--body-file` names, from its read to its removal."""

from __future__ import annotations

import sys
from collections.abc import Callable

from kensai.domain.commit_builder.body_file_text import (
    body_file_missing_refusal,
    body_file_not_removed_notice,
    body_file_unreadable_refusal,
)


def read_body_file(path: str) -> str:
    """The file's text, read as UTF-8 with no newline conversion: a `\\r\\n` inside the body
    reaches the message as written, which `Path.read_text` would turn into `\\n`."""
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def body_from_file(
    path: str, read_body_file: Callable[[str], str]
) -> tuple[str | None, str | None]:
    """`(body, None)` for a readable file, `(None, refusal)` for one that is missing or cannot be
    read. The body is the text with its trailing newline characters removed and nothing else."""
    try:
        return read_body_file(path).rstrip("\r\n"), None
    except FileNotFoundError:
        return None, body_file_missing_refusal(path)
    except (OSError, UnicodeDecodeError) as error:
        reason = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
        return None, body_file_unreadable_refusal(path, reason)


def remove_body_file(path: str, remove_file: Callable[[str], None]) -> None:
    """Delete the body file after its commit landed. The commit stands whatever happens here, so
    a failed removal is a notice on stderr and never a changed exit status."""
    try:
        remove_file(path)
    except OSError as error:
        print(body_file_not_removed_notice(path, error.strerror or str(error)), file=sys.stderr)
