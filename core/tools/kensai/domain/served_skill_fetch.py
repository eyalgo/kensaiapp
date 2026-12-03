"""The fetch of the plan step's skills from the journey server, and the checks it makes before
anything is written.

`fetch_served_skills` asks the `SkillServer` it is handed for `server/discover`, then `skills/list`,
then one `resources/read` for each file of each skill it names, and for nothing else. It picks the
skills from the listing by served name, because the listing names no role. By default they are
`PLAN_STEP_SKILLS`, the Tech Lead's `development-plan` and `ad-hoc-plan`, and a skill the listing
holds beyond them is never read. Each file is checked against the listing's SHA-256 and size. Only
once every file of every named skill has passed does the fetch ask the `CopyWriter` it is handed for
a fresh folder and write each file into it, at `<root>/<name>/<path inside the skill>`. A failed
fetch raises `FetchFailed` with a one-line message, and it leaves no folder and no partial copy
behind.

Pure: it reaches the server only through that `SkillServer`, and the disk only through that
`CopyWriter`.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from kensai.ports.served_copy import CopyWriter
from kensai.ports.skill_server import SkillServer, SkillServerError

__all__ = ["PLAN_STEP_SKILLS", "FetchFailed", "fetch_served_skills", "not_fetched"]

PLAN_STEP_SKILLS = ("development-plan", "ad-hoc-plan")

_SKILLS_EXTENSION = "io.modelcontextprotocol/skills"
_SKILL_FILE = "SKILL.md"
_DIGEST_PREFIX = "sha256:"


class FetchFailed(Exception):
    """The plan step's skills were not fetched. The message names the skill, the file where one is
    involved, and what failed, in one line.
    """


class _Unusable(Exception):
    """What was wrong with the server's answers, before the line's lead is put in front of it."""


@dataclass(frozen=True)
class _ListedFile:
    skill: str
    uri: str
    relative: str
    digest: str
    size: int


def not_fetched(detail: str, names: Sequence[str] = PLAN_STEP_SKILLS) -> str:
    """The one line that says `names` were not fetched, and `detail`, why not."""
    line = f"{' and '.join(names)} were not fetched, so no run was started: {detail}"
    return " ".join(line.split())


def fetch_served_skills(
    server: SkillServer, writer: CopyWriter, names: Sequence[str] = PLAN_STEP_SKILLS
) -> Path:
    """Fetch the skills `names` from `server`, write them through `writer`, and answer the root
    that holds one folder per name. Raises `FetchFailed`.
    """
    try:
        checked = [(listed, _read(server, listed)) for listed in _listed_files(server, names)]
        return _write_copy(writer, checked)
    except (_Unusable, SkillServerError) as error:
        raise FetchFailed(not_fetched(str(error), names)) from error


def _listed_files(server: SkillServer, names: Sequence[str]) -> list[_ListedFile]:
    capabilities = server.request("server/discover", {}).get("capabilities")
    extensions = capabilities.get("extensions") if isinstance(capabilities, dict) else None
    if not isinstance(extensions, dict) or _SKILLS_EXTENSION not in extensions:
        raise _Unusable(f"the journey server declares no skills extension, {_SKILLS_EXTENSION}")
    listing = server.request("skills/list", {}).get("skills")
    entries = listing if isinstance(listing, list) else []
    return [
        listed
        for name in names
        for listed in _skill_files(name, _entry_of(name, entries))
    ]


def _skill_root(name: str) -> str:
    return f"skill://{name}/"


def _entry_of(name: str, entries: list) -> dict:
    skill_md = _skill_root(name) + _SKILL_FILE
    matching = [
        entry for entry in entries if isinstance(entry, dict) and entry.get("uri") == skill_md
    ]
    if not matching:
        raise _Unusable(f"the journey server does not list {name}")
    if len(matching) > 1:
        raise _Unusable(f"the journey server lists {name} more than once")
    return matching[0]


def _skill_files(name: str, entry: dict) -> list[_ListedFile]:
    resources = entry.get("resources")
    files: dict[str, _ListedFile] = {}
    for resource in resources if isinstance(resources, list) else []:
        listed = _listed_file(name, resource)
        if listed.uri in files:
            raise _Unusable(f"the journey server lists {listed.uri} more than once")
        files[listed.uri] = listed
    skill_md = _skill_root(name) + _SKILL_FILE
    if skill_md not in files:
        raise _Unusable(f"the journey server does not list {skill_md}")
    return list(files.values())


def _listed_file(name: str, resource: object) -> _ListedFile:
    fields = resource if isinstance(resource, dict) else {}
    uri = fields.get("uri")
    if not isinstance(uri, str) or not uri.startswith(_skill_root(name)):
        raise _Unusable(f"{name} lists the file {uri}, which is not under {_skill_root(name)}")
    relative = uri.removeprefix(_skill_root(name))
    if not _stays_inside(relative):
        raise _Unusable(
            f"{name} lists the file {uri}, whose path the runner does not write: a served path is "
            'relative, with no empty, ".", or ".." part, no backslash and no NUL'
        )
    digest = fields.get("digest")
    if not isinstance(digest, str) or not digest.startswith(_DIGEST_PREFIX):
        raise _Unusable(f"the listing gives {name}'s file {uri} no usable digest")
    size = fields.get("size")
    # `bool` is an `int` to Python, and no file's size.
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise _Unusable(f"the listing gives {name}'s file {uri} no usable size")
    return _ListedFile(name, uri, relative, digest, size)


def _stays_inside(relative: str) -> bool:
    """Whether writing `relative` below a skill's folder can only make a file below it. An empty
    path and a leading `/` both show as an empty part.
    """
    if "\\" in relative or "\0" in relative:
        return False
    return not any(part in ("", ".", "..") for part in relative.split("/"))


def _read(server: SkillServer, listed: _ListedFile) -> bytes:
    """The file's bytes as served, once they match the listing's digest and size."""
    contents = server.request("resources/read", {"uri": listed.uri}).get("contents")
    data = _decoded(listed.uri, contents)
    read_digest = _DIGEST_PREFIX + hashlib.sha256(data).hexdigest()
    file = f"{listed.skill}'s file {listed.relative}"
    if read_digest != listed.digest:
        raise _Unusable(f"{file} has SHA-256 {read_digest}, and the listing gives {listed.digest}")
    if len(data) != listed.size:
        raise _Unusable(f"{file} is {len(data)} bytes, and the listing gives {listed.size}")
    return data


def _decoded(uri: str, contents: object) -> bytes:
    one = contents[0] if isinstance(contents, list) and len(contents) == 1 else None
    kinds = [kind for kind in ("text", "blob") if isinstance(one, dict) and kind in one]
    if len(kinds) != 1 or one.get("uri") != uri or not isinstance(one[kinds[0]], str):
        raise _Unusable(
            f"the reply to the read of {uri} is not one content for that file holding either text "
            "or a blob"
        )
    value = one[kinds[0]]
    if kinds[0] == "text":
        try:
            return value.encode("utf-8")
        except UnicodeEncodeError:
            raise _Unusable(
                f"the read of {uri} returned text that cannot be written as UTF-8"
            ) from None
    try:
        return base64.b64decode(value, validate=True)
    # `binascii.Error` is a `ValueError`, and so is the refusal of a non-ASCII string.
    except ValueError:
        raise _Unusable(f"the read of {uri} returned a blob that is not valid base64") from None


def _write_copy(writer: CopyWriter, checked: list[tuple[_ListedFile, bytes]]) -> Path:
    # A writer's own failure has no published line, so the line carries the system's words, after
    # the skill and file where one was being written.
    try:
        root = writer.new_root()
    except OSError as error:
        raise _Unusable(str(error)) from error
    for listed, data in checked:
        relative = PurePosixPath(listed.skill, listed.relative)
        try:
            writer.write(root, relative, data)
        # A name the filesystem cannot encode is refused as a `ValueError`.
        except (OSError, ValueError) as error:
            raise _Unusable(f"{relative}: {error}") from error
    return root
