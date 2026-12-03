"""The paths a git index file records, read from its bytes in plain Python.

The format is git's `index-format` for a SHA-1 repository: a 12-byte header (`DIRC`, the version,
the entry count, big-endian), the entries, the extensions, and a 20-byte checksum of all of it.
Versions 2, 3 and 4 are read. Anything this module does not read exactly raises `UnreadableIndex`,
so a caller never takes a partial list of paths for the whole one: a split or sparse index (their
paths are not all here), a gitlink or directory entry (its files are not listed), and any extension
git marks as one a reader must understand, by a signature that does not start `A` to `Z`.
"""

from __future__ import annotations

import hashlib
import struct

__all__ = ["UnreadableIndex", "index_paths"]

_SIGNATURE = b"DIRC"
_VERSIONS = (2, 3, 4)
_PREFIX_COMPRESSED = 4

_HEADER = struct.Struct(">4sII")
_WORD = struct.Struct(">I")
_FLAGS = struct.Struct(">H")

# Ten 4-byte stat fields, a 20-byte object id and the 2-byte flags come before each path.
_MODE_AT = 24
_FLAGS_AT = 60
_PATH_AT = 62
_EXTENDED_FLAG = 0x4000
_ENTRY_ALIGNMENT = 8

_TYPE_BITS = 0o170000
# A regular file and a symbolic link: the only entries whose one path is the whole of them.
_FILE_TYPES = (0o100000, 0o120000)

_SIGNATURE_SIZE = 4
_OPTIONAL_EXTENSIONS = range(ord("A"), ord("Z") + 1)
_CHECKSUM_SIZE = 20
# What `index.skipHash` writes in place of a checksum.
_NO_CHECKSUM = bytes(_CHECKSUM_SIZE)


class UnreadableIndex(Exception):
    """The bytes are not an index this module reads exactly."""


def index_paths(data: bytes) -> list[str]:
    """Every path the index in `data` records, in index order, a path at several conflict stages
    once. A path is decoded as UTF-8, a byte that is not kept as a surrogate escape.
    """
    body, checksum = data[:-_CHECKSUM_SIZE], data[-_CHECKSUM_SIZE:]
    if len(body) < _HEADER.size:
        raise UnreadableIndex("the index is shorter than its header and checksum")
    signature, version, count = _HEADER.unpack_from(body)
    if signature != _SIGNATURE:
        raise UnreadableIndex(f"the index starts {signature!r}, not {_SIGNATURE!r}")
    if version not in _VERSIONS:
        raise UnreadableIndex(f"index version {version} is not read")
    if checksum != _NO_CHECKSUM and checksum != hashlib.sha1(body).digest():
        raise UnreadableIndex("the index does not match its checksum")
    paths: list[bytes] = []
    offset = _HEADER.size
    previous = b""
    for _ in range(count):
        previous, offset = _entry(body, offset, version, previous)
        paths.append(previous)
    _check_extensions(body, offset)
    return [path.decode("utf-8", "surrogateescape") for path in dict.fromkeys(paths)]


def _entry(body: bytes, start: int, version: int, previous: bytes) -> tuple[bytes, int]:
    """The path of the entry at `start`, and where what follows the entry begins."""
    if start + _PATH_AT > len(body):
        raise UnreadableIndex("an entry runs past the end of the index")
    (mode,) = _WORD.unpack_from(body, start + _MODE_AT)
    if mode & _TYPE_BITS not in _FILE_TYPES:
        raise UnreadableIndex(f"an entry of mode {mode:o} is neither a file nor a link")
    (flags,) = _FLAGS.unpack_from(body, start + _FLAGS_AT)
    path_start = start + _PATH_AT
    if flags & _EXTENDED_FLAG:
        if version == 2:
            raise UnreadableIndex("a version 2 entry claims extended flags")
        path_start += _FLAGS.size
    if version == _PREFIX_COMPRESSED:
        stripped, path_start = _strip_count(body, path_start)
        if stripped > len(previous):
            raise UnreadableIndex("an entry strips more than the previous path holds")
        suffix, end = _terminated(body, path_start)
        return previous[: len(previous) - stripped] + suffix, end
    path, end = _terminated(body, path_start)
    # The path's NUL is the first of one to eight that round the entry up to a multiple of eight.
    padded_end = start + (end - 1 - start) // _ENTRY_ALIGNMENT * _ENTRY_ALIGNMENT + _ENTRY_ALIGNMENT
    if body[end - 1 : padded_end] != bytes(padded_end - end + 1):
        raise UnreadableIndex("an entry is not padded with NULs to its full length")
    return path, padded_end


def _terminated(body: bytes, start: int) -> tuple[bytes, int]:
    """The bytes from `start` up to the next NUL, and the position after that NUL."""
    nul = body.find(b"\0", start)
    if nul < 0:
        raise UnreadableIndex("a path runs past the end of the index")
    return body[start:nul], nul + 1


def _strip_count(body: bytes, start: int) -> tuple[int, int]:
    """Git's offset encoding of a count at `start`, and the position after it.

    It is not LEB128: the high bits come first, and each continuation adds one before shifting, so
    that no count has two spellings.
    """
    position = start
    byte = _byte(body, position)
    count = byte & 0x7F
    while byte & 0x80:
        position += 1
        byte = _byte(body, position)
        count = ((count + 1) << 7) | (byte & 0x7F)
    return count, position + 1


def _byte(body: bytes, position: int) -> int:
    if position >= len(body):
        raise UnreadableIndex("a count runs past the end of the index")
    return body[position]


def _check_extensions(body: bytes, start: int) -> None:
    """Hold that what follows the entries is whole extensions, each safe to skip, ending exactly
    where the checksum begins."""
    offset = start
    while offset < len(body):
        content = offset + _SIGNATURE_SIZE + _WORD.size
        if content > len(body):
            raise UnreadableIndex("the index ends inside an extension's header")
        signature = body[offset : offset + _SIGNATURE_SIZE]
        if signature[0] not in _OPTIONAL_EXTENSIONS:
            raise UnreadableIndex(f"the index needs its {signature!r} extension understood")
        (size,) = _WORD.unpack_from(body, offset + _SIGNATURE_SIZE)
        offset = content + size
    if offset != len(body):
        raise UnreadableIndex("the index ends somewhere other than at its checksum")
