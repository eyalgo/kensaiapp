"""The text git prints and reads, as the git adapter handles it.

Git ends each record of a `-z` listing with a NUL byte, and a path may hold any byte but that one.
"""

from __future__ import annotations

__all__ = ["decoded", "listed_paths", "nul_records", "quoted_path"]


def nul_records(output: str) -> list[str]:
    """The records of an output git ended each one of with a NUL byte (`-z`)."""
    return output.removesuffix("\0").split("\0") if output else []


def listed_paths(output: str) -> list[tuple[list[str], str]]:
    """Each record of a `-z` listing as the fields before its first tab, and the path after it.

    Only the first tab separates: a path may itself hold a tab or a space.
    """
    split_records = (record.split("\t", 1) for record in nul_records(output))
    return [(fields.split(" "), path) for fields, path in split_records]


def quoted_path(path: str) -> str:
    """`path` C-quoted as `update-index --index-info` reads one: plain ASCII whatever its bytes.

    The runner encodes standard input as strict UTF-8, so a path byte that is not UTF-8 could not
    travel as it is.
    """
    quoted = (
        chr(byte) if 32 <= byte < 127 and byte not in b'"\\' else f"\\{byte:03o}"
        for byte in path.encode("utf-8", errors="surrogateescape")
    )
    return f'"{"".join(quoted)}"'


def decoded(output: bytes) -> str:
    return output.decode("utf-8", errors="surrogateescape")
