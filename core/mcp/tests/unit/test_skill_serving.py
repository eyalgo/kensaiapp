"""Tests for skill_serving: the catalogue a served skill is listed, fetched and read from, with
the skill's files a fake of the port."""

from __future__ import annotations

import base64
import hashlib
import random
from pathlib import Path

import pytest
import yaml
from kensai_mcp.domain.journey.skill_serving import (
    ServedSkill,
    SkillCatalogue,
    UnknownSkillUri,
    UnservableSkill,
    listed_frontmatter,
    renamed_skill_md,
)
from kensai_mcp.ports.journey import SkillFiles

FOLDER = Path("/skills/tech-lead/.claude/skills/ad-hoc-plan")
SKILL_MD = """---
name: ad-hoc-plan
description: >-
  Plans a hand-opened change
  end to end.
when_to_use: >-
  Trigger phrases — "plan this".
license: MIT
metadata:
  author: Someone
  version: "2.3.0"
  tags: a, b
---

# ad-hoc-plan

Read `templates/brief.md`.
"""


class _Files(SkillFiles):
    """A fake of the port holding the bytes of each file it has, keyed by absolute path."""

    def __init__(self, files: dict[Path, bytes]) -> None:
        self._files = files

    def files_under(self, folder: Path) -> list[Path]:
        return [path.relative_to(folder) for path in self._files if folder in path.parents]

    def read_bytes(self, folder: Path, relative: Path) -> bytes:
        """As the port: an OSError for a path that is no file of the folder."""
        if folder / relative not in self._files:
            raise FileNotFoundError(relative)
        return self._files[folder / relative]


def _catalogue(served_name: str = "ad-hoc-plan", extra: dict[str, bytes] | None = None):
    files = {
        FOLDER / "SKILL.md": SKILL_MD.encode(),
        FOLDER / "templates" / "brief.md": b"# brief\n",
    }
    files.update({FOLDER / name: data for name, data in (extra or {}).items()})
    return SkillCatalogue(_Files(files), (ServedSkill(served_name, FOLDER),))


def test_a_skill_is_listed_with_its_uri_its_whole_frontmatter_and_every_file():
    [entry] = _catalogue().entries()

    assert entry["uri"] == "skill://ad-hoc-plan/SKILL.md"
    assert entry["frontmatter"] == {
        "name": "ad-hoc-plan",
        "description": "Plans a hand-opened change end to end.",
        "when_to_use": 'Trigger phrases — "plan this".',
        "license": "MIT",
        "metadata": {"author": "Someone", "version": "2.3.0", "tags": "a, b"},
    }
    assert [resource["uri"] for resource in entry["resources"]] == [
        "skill://ad-hoc-plan/SKILL.md",
        "skill://ad-hoc-plan/templates/brief.md",
    ]


def test_each_listed_file_carries_the_digest_and_size_of_what_is_served():
    catalogue = _catalogue("plan-a-change")
    [entry] = catalogue.entries()

    for resource in entry["resources"]:
        served = catalogue.read(resource["uri"])["text"].encode()
        assert resource["digest"] == "sha256:" + hashlib.sha256(served).hexdigest()
        assert resource["size"] == len(served)


def test_a_skill_served_under_another_name_states_that_name_in_its_uri_listing_and_file():
    catalogue = _catalogue("plan-a-change")
    [entry] = catalogue.entries()
    served = catalogue.read("skill://plan-a-change/SKILL.md")["text"]

    assert entry["uri"] == "skill://plan-a-change/SKILL.md"
    assert entry["frontmatter"]["name"] == "plan-a-change"
    assert listed_frontmatter(served.encode()) == entry["frontmatter"]
    assert served.splitlines()[1] == "name: plan-a-change"
    assert served.split("\n---", 1)[1] == SKILL_MD.split("\n---", 1)[1]


def test_get_answers_a_skills_md_with_its_listing_and_refuses_any_other_file():
    catalogue = _catalogue()

    assert catalogue.entry("skill://ad-hoc-plan/SKILL.md") == catalogue.entries()[0]
    with pytest.raises(UnknownSkillUri):
        catalogue.entry("skill://ad-hoc-plan/templates/brief.md")


def test_a_markdown_file_is_read_as_markdown_text():
    assert _catalogue().read("skill://ad-hoc-plan/templates/brief.md") == {
        "uri": "skill://ad-hoc-plan/templates/brief.md",
        "mimeType": "text/markdown",
        "text": "# brief\n",
    }


def test_a_file_that_is_not_utf8_is_read_as_a_base64_blob():
    data = b"\x89PNG\xff\x00"
    read = _catalogue(extra={"icon.png": data}).read("skill://ad-hoc-plan/icon.png")

    assert read["mimeType"] == "application/octet-stream"
    assert base64.b64decode(read["blob"]) == data
    assert "text" not in read


@pytest.mark.parametrize(
    "uri",
    [
        "skill://ad-hoc-plan/missing.md",
        "skill://ad-hoc-plan/../../etc/passwd",
        "skill://ad-hoc-plan/templates/../SKILL.md",
        "skill://other/SKILL.md",
        "file:///skills/tech-lead/.claude/skills/ad-hoc-plan/SKILL.md",
        "skill://ad-hoc-plan",
    ],
)
def test_a_uri_naming_no_listed_file_is_refused(uri):
    with pytest.raises(UnknownSkillUri):
        _catalogue().read(uri)


def test_a_catalogue_handed_no_skill_lists_none():
    assert SkillCatalogue(_Files({}), ()).entries() == []


def _yaml_header(text: str) -> dict:
    lines = text.split("\n")
    end = next(i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---")
    return yaml.safe_load("\n".join(lines[1:end]))


def _held(skills: dict[str, bytes], extra: dict[Path, bytes] | None = None) -> _Files:
    held = {Path("/skills") / name / "SKILL.md": data for name, data in skills.items()}
    held.update(extra or {})
    return _Files(held)


def _skill(name: str, folder: str | None = None) -> ServedSkill:
    return ServedSkill(name, Path("/skills") / (folder or name))


@pytest.mark.parametrize(
    "header",
    [
        "name: x\ndescription: d",
        "name: x\ndescription: 'it is: #quoted'\nversion: \"2.3.0\"",
        "name: x\nargument-hint: <project>\ncompatibility: Claude Code CLI",
        "name: x\ndescription: >-\n  a\n\n  b\nmetadata:\n  author: Someone\n  tags: a, b",
        "name: x\ndescription: |\n  one\n  two\n\nlicense: MIT",
        "name: x\ndescription: plain — with § and 日本 and (parens), commas; end.",
    ],
)
def test_the_listing_is_what_a_yaml_parser_reads_from_the_served_file(header):
    text = f"---\n{header}\n---\n# body\n"
    catalogue = SkillCatalogue(_held({"x": text.encode()}), (_skill("x"),))

    [entry] = catalogue.entries()

    assert entry["frontmatter"] == _yaml_header(text)
    assert catalogue.read("skill://x/SKILL.md")["text"] == text


@pytest.mark.parametrize(
    "line",
    [
        "flag: true",
        "count: 3",
        "version: 1:30",
        "when: 2026-11-26",
        "nothing: null",
        "tilde: ~",
        "merge: <<",
        "comment: a # c",
        "colon: a: b",
        "escaped: \"say \\\"hi\\\"\"",
        "doubled: 'it''s'",
        "flow: [a, b]",
        "anchor: &x value",
        "yes: a key YAML reads as true",
        "tab: a\tb",
        "nbsp: a\u00a0b",
        "crlf: a\r",
        "bell: \x07",
        "list:\n  - a",
        "continued: first\n  second",
        "indented: |\n  one\n    two",
        "spaced: |\n  one \n  two",
        "empty:",
        "metadata:\n  inner:\n    deeper: x",
        "# a comment",
        "description: d\ndescription: again",
    ],
)
def test_the_reader_refuses_a_shape_it_would_read_otherwise_than_yaml(line):
    with pytest.raises(UnservableSkill):
        listed_frontmatter(f"---\nname: a\n{line}\n---\n".encode())


_ATOMS = (
    "a", "word", "é", "—", "§", "日本", "<p>", "(c)", "x.y", "a,b", "ok!", "a#b", "a:b",
    "it's",
    "1", "0x1F", "1:30", "2026-11-26", "yes", "null", "~", "=", "<<", ".inf", "+1", "-", "#",
    " #c", ":", ": ", "'", '"', "\\", "[", "{", "&a", "*a", "!t", "%", "@", "`", "|", ">", " ",
    "\t", "\r", "\u00a0", "\u2028", "\x85", "\x07", "\ufeff", "true", "on", "0b1", "1e3",
)
_KEYS = ("name", "description", "k", "x-y", "k_1", "yes", "null", "1a", "é", "a b", "-k")


def _random_header(rng: random.Random) -> list[str]:
    def value() -> str:
        return "".join(rng.choice(_ATOMS) for _ in range(rng.randint(0, 4)))

    lines = []
    for _ in range(rng.randint(1, 4)):
        key = rng.choice(_KEYS)
        shape = rng.random()
        if shape < 0.5:
            lines.append(f"{key}:{rng.choice([' ', '  ', ''])}{value()}")
        elif shape < 0.8:
            lines.append(f"{key}: {rng.choice(['>', '>-', '|', '|-'])}{rng.choice(['', ' '])}")
            for _ in range(rng.randint(0, 4)):
                lines.append(rng.choice(["", "   ", " " * rng.choice([2, 3, 4]) + value()]))
        else:
            lines.append(f"{key}:")
            lines.extend(f"  {rng.choice(_KEYS)}: {value()}" for _ in range(rng.randint(1, 3)))
    return lines


def test_every_frontmatter_the_reader_accepts_reads_as_a_yaml_parser_reads_it():
    # A seeded sample of the shapes around the subset; the reader may refuse any, misread none.
    rng = random.Random(2026_11_26)
    accepted = 0
    for _ in range(20_000):
        header = _random_header(rng)
        try:
            listed = listed_frontmatter(("---\n" + "\n".join(header) + "\n---\n").encode())
        except UnservableSkill:
            continue
        accepted += 1
        assert listed == yaml.safe_load("\n".join(header) + "\n"), header
    assert accepted > 100


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"---\nname: x\ndescription: caf\xe9\n---\n", "its SKILL.md is not UTF-8"),
        (b"# no frontmatter\nname: x\n", "its SKILL.md opens no frontmatter"),
        (b"---\nname: x\nnever closed\n", "its SKILL.md never closes its frontmatter"),
        (b"---\ndescription: d\n---\n", "its served SKILL.md does not name it x"),
        (b"---\nname: y\n---\n", "its served SKILL.md does not name it x"),
        (b"---\n- a list\n---\n", "a shape the server does not read"),
        (b"---\nname: x\ncreated: 2026-11-26\n---\n", "a shape the server does not read"),
        (b"---\nname: x\nbell: \x07\n---\n", "the character U+0007"),
    ],
)
def test_a_skill_that_cannot_be_listed_truly_is_left_out_with_its_reason(data, reason):
    catalogue = SkillCatalogue(_held({"x": data}), (_skill("x"),))

    assert catalogue.entries() == []
    [out] = catalogue.left_out
    assert out.skill == _skill("x")
    assert reason in out.reason


def test_a_skill_holding_a_file_that_cannot_be_read_is_left_out():
    class _Unreadable(_Files):
        def read_bytes(self, folder: Path, relative: Path) -> bytes:
            if relative.name == "locked.txt":
                raise PermissionError(13, "Permission denied")
            return super().read_bytes(folder, relative)

    held = {
        Path("/skills/x/SKILL.md"): b"---\nname: x\n---\n",
        Path("/skills/x/locked.txt"): b"",
    }
    catalogue = SkillCatalogue(_Unreadable(held), (_skill("x"),))

    assert catalogue.entries() == []
    assert "a file of it cannot be read (Permission denied)" in catalogue.left_out[0].reason


def test_a_served_name_already_taken_leaves_the_later_skill_out():
    good = b"---\nname: x\ndescription: d\n---\n"
    held = {Path("/a/x/SKILL.md"): good, Path("/b/x/SKILL.md"): good}
    first, second = ServedSkill("x", Path("/a/x")), ServedSkill("x", Path("/b/x"))

    catalogue = SkillCatalogue(_Files(held), (first, second))

    assert [entry["uri"] for entry in catalogue.entries()] == ["skill://x/SKILL.md"]
    assert [(out.skill, out.reason) for out in catalogue.left_out] == [
        (second, "the served name x is already served")
    ]


def test_one_skill_failing_after_the_build_leaves_the_others_listed_and_is_reported():
    held = {
        Path("/skills/a/SKILL.md"): b"---\nname: a\n---\n",
        Path("/skills/b/SKILL.md"): b"---\nname: b\n---\n",
    }
    reported: list[str] = []
    catalogue = SkillCatalogue(_Files(held), (_skill("a"), _skill("b")), reported.append)
    held[Path("/skills/a/SKILL.md")] = b"\xff"

    assert [entry["frontmatter"]["name"] for entry in catalogue.entries()] == ["b"]
    assert reported == ["the skill a is left out: its SKILL.md is not UTF-8"]


@pytest.mark.parametrize(
    "served_name", ["plan-a-change", r"back\1ref", "with space and: colon-free"]
)
def test_a_renamed_skill_md_changes_its_name_line_alone_and_reads_as_its_listing(served_name):
    original = "---\r\nname: ad-hoc-plan  \r\ndescription: d\r\n---\r\nname: in the body\r\n"
    renamed = renamed_skill_md(original.encode(), served_name).decode()

    assert renamed == original.replace("name: ad-hoc-plan  \r", f"name: {served_name}\r", 1)


@pytest.mark.parametrize(
    "header",
    [
        "name: >-\n  folded",
        "name: |\n  literal",
        "name: 'quoted'",
        "description: d",
        "name: a\nname: b",
    ],
)
def test_a_skill_md_with_no_one_plain_name_line_is_not_renamed(header):
    with pytest.raises(UnservableSkill):
        renamed_skill_md(f"---\n{header}\n---\n".encode(), "served")


@pytest.mark.parametrize("served_name", ["123", "yes", "null"])
def test_a_served_name_yaml_reads_as_no_string_leaves_the_skill_out(served_name):
    catalogue = SkillCatalogue(
        _held({"x": b"---\nname: x\n---\n"}), (_skill(served_name, folder="x"),)
    )

    assert catalogue.entries() == []
    assert "the value of name is no plain string" in catalogue.left_out[0].reason


def test_a_skill_md_gone_from_the_folders_listing_is_no_longer_read():
    held = {Path("/skills/x/SKILL.md"): b"---\nname: x\n---\n"}
    catalogue = SkillCatalogue(_Files(held), (_skill("x"),))
    del held[Path("/skills/x/SKILL.md")]

    with pytest.raises(UnknownSkillUri):
        catalogue.read("skill://x/SKILL.md")
    assert catalogue.entries() == []


@pytest.mark.parametrize("served_name", ["plan-a-change", r"back\1ref", "with space and words"])
def test_a_renamed_skill_is_listed_as_a_yaml_parser_reads_its_served_file(served_name):
    text = "---\nname: x\ndescription: >-\n  d\nmetadata:\n  author: A\n---\nname: body\n"
    catalogue = SkillCatalogue(_held({"x": text.encode()}), (_skill(served_name, folder="x"),))

    [entry] = catalogue.entries()
    served = catalogue.read(f"skill://{served_name}/SKILL.md")["text"]

    expected = {**_yaml_header(text), "name": served_name}
    assert entry["frontmatter"] == _yaml_header(served) == expected
    assert served == text.replace("name: x\n", f"name: {served_name}\n", 1)
