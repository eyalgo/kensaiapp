"""Skills served over MCP: the `io.modelcontextprotocol/skills` extension's catalogue.

A served skill is a skill folder on disk shown to the client under a served name, which may
differ from the folder's own. The URI of a file is
`skill://<served name>/<path relative to the skill folder>`. A skill's listing gives its whole
frontmatter and the manifest of every file it holds, with each file's SHA-256 and size.

A client refuses a skill whose listing and SKILL.md disagree, so the listing is read from the very
bytes served. The server uses the standard library alone, so the reader is this module's own, and
it reads a closed subset of YAML that it reads exactly as a YAML parser does: it refuses every
other shape rather than guess. A skill served under its
folder's name is served byte for byte. A skill served under another name has the one plain
`name:` line of its frontmatter replaced by the served name, and nothing else.

A skill is served only when its listing can be told truly. When the catalogue is built, each skill
it is handed is listed once: one whose SKILL.md is not UTF-8, opens no frontmatter or never closes
it, holds frontmatter in a shape the reader refuses, has no `name` equal to its served
name once served, or holds a file that cannot be read, is left out with its reason, and so is a
served name already taken. A skill that fails later, because its files changed after the build,
is left out of that one listing and reported, so one skill never fails another's.

Which skills a role sees is the caller's choice: this module serves the entries it is handed.
"""

from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from kensai_mcp.ports.journey import SkillFiles

SCHEME = "skill://"
SKILL_FILE = "SKILL.md"
FENCE = "---"

# A `name:` line whose value is one plain scalar on that line, the only kind the rename replaces.
_PLAIN_NAME_LINE = re.compile(r"^name:[ \t]+[^\s|>'\"&*!%@`#{}\[\],?:-][^#]*$")
_MIME_TYPES = {".md": "text/markdown", ".json": "application/json", ".py": "text/x-python"}


@dataclass(frozen=True)
class ServedSkill:
    """One skill as served: the name the client sees and the folder its files are read from."""

    served_name: str
    folder: Path


@dataclass(frozen=True)
class LeftOutSkill:
    """A skill not served, and why."""

    skill: ServedSkill
    reason: str


class UnknownSkillUri(Exception):
    """A URI that names no file of a served skill."""


class UnservableSkill(ValueError):
    """A skill whose listing cannot be told truly; the message says why."""


class SkillCatalogue:
    """Answers skills/list, skills/get and resources/read for the skills it is handed."""

    def __init__(
        self,
        files: SkillFiles,
        skills: tuple[ServedSkill, ...],
        report: Callable[[str], None] = lambda line: None,
    ) -> None:
        """List each of `skills` once; the ones that cannot be served are in `left_out`. A skill
        that fails a later listing is handed to `report` as one line."""
        self._files = files
        self._report = report
        self._skills: dict[str, ServedSkill] = {}
        left_out: list[LeftOutSkill] = []
        for skill in skills:
            if skill.served_name in self._skills:
                reason = f"the served name {skill.served_name} is already served"
                left_out.append(LeftOutSkill(skill, reason))
                continue
            try:
                self._entry(skill)
            except (UnservableSkill, OSError) as error:
                left_out.append(LeftOutSkill(skill, _reason(error)))
                continue
            self._skills[skill.served_name] = skill
        self.left_out = tuple(left_out)

    def entries(self) -> list[dict]:
        listed = []
        for skill in self._skills.values():
            try:
                listed.append(self._entry(skill))
            except (UnservableSkill, OSError) as error:
                self._report(f"the skill {skill.served_name} is left out: {_reason(error)}")
        return listed

    def entry(self, uri: str) -> dict:
        skill, relative = self._locate(uri)
        if relative != SKILL_FILE:
            raise UnknownSkillUri(uri)
        try:
            return self._entry(skill)
        except UnservableSkill:
            raise UnknownSkillUri(uri) from None

    def read(self, uri: str) -> dict:
        """The file's contents, as text when it is UTF-8 and as base64 under `blob` otherwise."""
        skill, relative = self._locate(uri)
        served = self._served_bytes(skill, relative)
        try:
            return {"uri": uri, "mimeType": _mime_type(relative), "text": served.decode("utf-8")}
        except UnicodeDecodeError:
            encoded = base64.b64encode(served).decode("ascii")
            return {"uri": uri, "mimeType": "application/octet-stream", "blob": encoded}

    def _entry(self, skill: ServedSkill) -> dict:
        served_skill_md = self._served_bytes(skill, SKILL_FILE)
        listed = listed_frontmatter(served_skill_md)
        if listed.get("name") != skill.served_name:
            raise UnservableSkill(f"its served SKILL.md does not name it {skill.served_name}")
        return {
            "uri": _uri(skill, SKILL_FILE),
            "frontmatter": listed,
            "resources": [
                {
                    "uri": _uri(skill, relative),
                    "digest": "sha256:" + hashlib.sha256(served).hexdigest(),
                    "size": len(served),
                }
                for relative in self._relatives(skill)
                for served in [self._served_bytes(skill, relative)]
            ],
        }

    def _relatives(self, skill: ServedSkill) -> list[str]:
        relatives = sorted(path.as_posix() for path in self._files.files_under(skill.folder))
        if SKILL_FILE not in relatives:
            raise UnservableSkill("its folder holds no SKILL.md")
        return [SKILL_FILE] + [relative for relative in relatives if relative != SKILL_FILE]

    def _served_bytes(self, skill: ServedSkill, relative: str) -> bytes:
        raw = self._files.read_bytes(skill.folder, Path(relative))
        if relative != SKILL_FILE or skill.served_name == skill.folder.name:
            return raw
        return renamed_skill_md(raw, skill.served_name)

    def _locate(self, uri: str) -> tuple[ServedSkill, str]:
        if not uri.startswith(SCHEME):
            raise UnknownSkillUri(uri)
        served_name, _, relative = uri[len(SCHEME) :].partition("/")
        skill = self._skills.get(served_name)
        try:
            listed = skill is not None and relative in self._relatives(skill)
        except UnservableSkill:
            listed = False
        if not listed:
            raise UnknownSkillUri(uri)
        assert skill is not None
        return skill, relative


def listed_frontmatter(skill_md: bytes) -> dict:
    """The frontmatter a listing gives for these SKILL.md bytes: the block between the opening
    `---` line and the next one, read as a YAML parser reads it. Raises UnservableSkill when the
    bytes are not UTF-8, hold no closed frontmatter, or hold one outside the subset `_mapping`
    reads."""
    lines = _decoded(skill_md).split("\n")
    end = _fence_end(lines)
    header = lines[1:end]
    for line in header:
        _refuse_characters(line)
    return _mapping(header, 0, top=True)


# The subset. Top-level keys, each holding a plain or quoted one-line string, a `>`, `>-`, `|` or
# `|-` block whose lines all sit at one indentation, or, at the top level only, a mapping of such
# keys one level in. Every shape outside it is refused, each where a YAML parser would read it as
# something other than this reader's string, or fail.
_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_BLOCK_STYLES = (">", ">-", "|", "|-")
# A plain scalar may not open with one of these, and one opening with a digit, a sign or a dot
# could resolve as a number or a date.
_PLAIN_OPENERS = set("-?:,[]{}#&*!|>'\"%@`0123456789+.~=")
_TYPED_WORDS = {
    word.lower()
    for word in ("yes", "no", "true", "false", "on", "off", "null", "<<")
}
_SINGLE_QUOTED = re.compile(r"'([^']*)'")
_DOUBLE_QUOTED = re.compile(r'"([^"\\]*)"')


def _refuse_characters(line: str) -> None:
    """A tab, a carriage return, and every control, format, private-use, unassigned or separator
    character but the plain space are refused: YAML reads each of them otherwise, or fails."""
    for character in line:
        if character == " ":
            continue
        category = unicodedata.category(character)
        if character in "\t\r" or category[0] in "CZ":
            raise UnservableSkill(
                f"its frontmatter holds the character U+{ord(character):04X}, which the server"
                " does not read"
            )


def _mapping(lines: list[str], indent: int, *, top: bool) -> dict:
    result: dict = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line == "":
            continue
        if _indent(line) != indent:
            raise _shape(f"a line out of its mapping's indentation: {line.strip()}")
        key, colon, rest = line[indent:].partition(":")
        if not colon or not _KEY.fullmatch(key) or key.lower() in _TYPED_WORDS:
            raise _shape(f"a line that is no plain key and value: {line.strip()}")
        if rest and not rest.startswith(" "):
            raise _shape(f"no space after the colon of {key}")
        if key in result:
            raise _shape(f"the key {key} given twice")
        block = []
        while index < len(lines) and (lines[index] == "" or _indent(lines[index]) > indent):
            block.append(lines[index])
            index += 1
        while block and block[-1] == "":
            block.pop()
        rest = rest.strip(" ")
        if rest in _BLOCK_STYLES:
            result[key] = _block(key, block, rest)
        elif rest == "" and block and top:
            result[key] = _mapping(block, _indent(block[0]), top=False)
        elif block:
            raise _shape(f"the value of {key} goes on past its line")
        else:
            result[key] = _scalar(key, rest)
    return result


def _block(key: str, block: list[str], style: str) -> str:
    if not block:
        raise _shape(f"the block of {key} is empty")
    base = _indent(block[0])
    for line in block:
        if line != "" and (_indent(line) != base or line.endswith(" ")):
            raise _shape(f"a line of the block of {key} indented past its first, or spaced after")
        if line != "" and line.strip(" ") == "":
            raise _shape(f"a line of spaces in the block of {key}")
    texts = [line[base:] for line in block]
    if style.startswith("|"):
        text = "\n".join(texts)
    else:
        text = ""
        for part in texts:
            if part == "":
                text += "\n"
            elif text and not text.endswith("\n"):
                text += " " + part
            else:
                text += part
    return text if style.endswith("-") else text + "\n"


def _scalar(key: str, rest: str) -> str:
    quoted = _SINGLE_QUOTED.fullmatch(rest) or _DOUBLE_QUOTED.fullmatch(rest)
    if quoted:
        return quoted.group(1)
    if rest == "" or rest[0] in _PLAIN_OPENERS or rest.lower() in _TYPED_WORDS:
        raise _shape(f"the value of {key} is no plain string")
    if " #" in rest or ": " in rest or rest.endswith(":"):
        raise _shape(f"the value of {key} holds a comment or a colon a YAML parser reads otherwise")
    return rest


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _shape(detail: str) -> UnservableSkill:
    return UnservableSkill(
        f"its frontmatter is written in a shape the server does not read: {detail}"
    )


def renamed_skill_md(skill_md: bytes, served_name: str) -> bytes:
    """The SKILL.md bytes with the frontmatter's one plain `name:` line replaced by `served_name`,
    each other byte kept. Raises UnservableSkill when the frontmatter holds no such line."""
    lines = _decoded(skill_md).split("\n")
    end = _fence_end(lines)
    named = [
        index
        for index in range(1, end)
        if _PLAIN_NAME_LINE.match(lines[index].rstrip("\r"))
    ]
    if len(named) != 1:
        raise UnservableSkill("its frontmatter holds no one plain name line to serve it under")
    index = named[0]
    ending = "\r" if lines[index].endswith("\r") else ""
    lines[index] = f"name: {served_name}{ending}"
    return "\n".join(lines).encode("utf-8")


def _decoded(skill_md: bytes) -> str:
    try:
        return skill_md.decode("utf-8")
    except UnicodeDecodeError:
        raise UnservableSkill("its SKILL.md is not UTF-8") from None


def _fence_end(lines: list[str]) -> int:
    """The index of the line that closes the frontmatter the first line opens."""
    if lines[0].rstrip("\r") != FENCE:
        raise UnservableSkill("its SKILL.md opens no frontmatter")
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r") == FENCE:
            return index
    raise UnservableSkill("its SKILL.md never closes its frontmatter")


def _reason(error: Exception) -> str:
    if isinstance(error, OSError):
        return f"a file of it cannot be read ({error.strerror or error})"
    return str(error)


def _mime_type(relative: str) -> str:
    return _MIME_TYPES.get(Path(relative).suffix, "text/plain")


def _uri(skill: ServedSkill, relative: str) -> str:
    return f"{SCHEME}{skill.served_name}/{relative}"
