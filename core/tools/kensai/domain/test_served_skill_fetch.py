"""Tests of the fetch of the plan step's skills, `kensai.domain.served_skill_fetch`.

The fetch is handed a checked mock of each of its two ports. The mocked server answers from the
files a case states, as the journey server does: a listing entry per skill, and one content per
read, `text` for a file that is UTF-8 and `blob` for one that is not.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.served_skill_fetch import PLAN_STEP_SKILLS, FetchFailed, fetch_served_skills
from kensai.ports.served_copy import CopyWriter
from kensai.ports.skill_server import SkillServer, SkillServerError

LEAD = "development-plan and ad-hoc-plan were not fetched, so no run was started: "
EXTENSION = "io.modelcontextprotocol/skills"
ROOT = Path("/served/copy")
BINARY = b"\xff\xfe\x00\x01binary"
TEMPLATE = "references/tl_instruction_template.md"
FILES = {
    "development-plan": {
        "SKILL.md": "---\nname: development-plan\n---\nPlan — 計画 ✓\r\n".encode(),
        TEMPLATE: b"# Template\n",
    },
    "ad-hoc-plan": {
        "SKILL.md": b"---\nname: ad-hoc-plan\n---\n",
        "assets/icon.bin": BINARY,
    },
}
WITH_A_THIRD = {"development-design": {"SKILL.md": b"another role's"}, **FILES}


def uri(skill: str, relative: str = "SKILL.md") -> str:
    return f"skill://{skill}/{relative}"


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def resource(skill: str, relative: str, data: bytes) -> dict:
    return {"uri": uri(skill, relative), "digest": digest(data), "size": len(data)}


def entry(skill: str, files: dict) -> dict:
    return {
        "uri": uri(skill),
        "resources": [resource(skill, relative, data) for relative, data in files.items()],
    }


def content(asked: str, data: bytes) -> dict:
    try:
        return {"uri": asked, "text": data.decode("utf-8")}
    except UnicodeDecodeError:
        return {"uri": asked, "blob": base64.b64encode(data).decode("ascii")}


class Served:
    """What the mocked server answers. A case changes one answer and leaves the rest."""

    def __init__(self, files: dict = FILES) -> None:
        self.discovery: dict = {"capabilities": {"extensions": {EXTENSION: {}}}}
        self.listing: dict = {"skills": [entry(name, held) for name, held in files.items()]}
        self.reads: dict = {
            uri(name, relative): {"contents": [content(uri(name, relative), data)]}
            for name, held in files.items()
            for relative, data in held.items()
        }

    def entry_of(self, skill: str) -> dict:
        return next(listed for listed in self.listing["skills"] if listed["uri"] == uri(skill))

    def answer(self, method: str, params: dict) -> dict:
        if method == "server/discover":
            return self.discovery
        if method == "skills/list":
            return self.listing
        return self.reads[params["uri"]]


def server_over(answer: Callable[[str, dict], dict]):
    server = create_autospec(SkillServer, spec_set=True, instance=True)
    server.request.side_effect = answer
    return server


def a_writer():
    writer = create_autospec(CopyWriter, spec_set=True, instance=True)
    writer.new_root.return_value = ROOT
    return writer


def failure(served: Served) -> str:
    """The message of the fetch's failure over `served`, once the writer is shown untouched."""
    writer = a_writer()
    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(served.answer), writer)
    assert writer.mock_calls == []
    return str(failed.value)


def writes(files: dict) -> list:
    return [
        call.write(ROOT, PurePosixPath(name, relative), data)
        for name, held in files.items()
        for relative, data in held.items()
    ]


def test_both_skills_are_written_with_the_exact_bytes_at_their_relative_paths():
    served, writer = Served(), a_writer()
    assert "blob" in served.reads[uri("ad-hoc-plan", "assets/icon.bin")]["contents"][0]
    assert "text" in served.reads[uri("development-plan")]["contents"][0]

    root = fetch_served_skills(server_over(served.answer), writer)

    assert root == ROOT
    assert PLAN_STEP_SKILLS == ("development-plan", "ad-hoc-plan")
    assert writer.mock_calls[1:] == writes(FILES)


def test_a_third_listed_skill_is_never_read_and_never_written():
    server, writer = server_over(Served(WITH_A_THIRD).answer), a_writer()

    fetch_served_skills(server, writer)

    assert [c for c in server.mock_calls if "development-design" in str(c)] == []
    assert writer.mock_calls[1:] == writes(FILES)


def test_the_requests_are_discovery_the_listing_and_the_two_skills_reads_only():
    server = server_over(Served(WITH_A_THIRD).answer)

    fetch_served_skills(server, a_writer())

    assert server.mock_calls == [
        call.request("server/discover", {}),
        call.request("skills/list", {}),
        *[
            call.request("resources/read", {"uri": uri(name, relative)})
            for name, held in FILES.items()
            for relative in held
        ],
    ]


def test_the_writer_is_asked_for_one_root_only_after_every_file_is_checked():
    bad = Served()
    last = uri("ad-hoc-plan", "assets/icon.bin")
    bad.reads[last] = {"contents": [content(last, b"other bytes")]}
    failure(bad)

    server, writer = server_over(Served().answer), a_writer()
    order: list[str] = []
    server.request.side_effect = lambda method, params: (
        order.append(method) or Served().answer(method, params)
    )
    writer.new_root.side_effect = lambda: order.append("new_root") or ROOT

    fetch_served_skills(server, writer)

    assert writer.new_root.call_count == 1
    assert writer.mock_calls[0] == call.new_root()
    assert order.index("new_root") == len(order) - 1


@pytest.mark.parametrize(
    "discovery",
    [
        {},
        {"capabilities": {}},
        {"capabilities": {"extensions": {}}},
        {"capabilities": {"extensions": {"io.modelcontextprotocol/other": {}}}},
        {"capabilities": []},
        {"capabilities": {"extensions": [EXTENSION]}},
    ],
)
def test_a_server_with_no_skills_extension_fails(discovery):
    served = Served()
    served.discovery = discovery

    assert failure(served) == (
        LEAD + "the journey server declares no skills extension, io.modelcontextprotocol/skills"
    )


@pytest.mark.parametrize(
    ("listed", "detail"),
    [
        (["development-plan"], "the journey server does not list ad-hoc-plan"),
        (["ad-hoc-plan"], "the journey server does not list development-plan"),
        ([], "the journey server does not list development-plan"),
        (
            ["development-plan", "ad-hoc-plan", "development-plan"],
            "the journey server lists development-plan more than once",
        ),
        (
            ["development-plan", "ad-hoc-plan", "ad-hoc-plan"],
            "the journey server lists ad-hoc-plan more than once",
        ),
    ],
)
def test_a_skill_missing_from_the_listing_or_listed_twice_fails_naming_it(listed, detail):
    served = Served()
    served.listing = {"skills": [entry(name, FILES[name]) for name in listed]}

    assert failure(served) == LEAD + detail


def test_a_file_whose_digest_or_size_differs_fails_naming_the_skill_and_file():
    changed = Served()
    asked = uri("development-plan", TEMPLATE)
    other = b"# Changed!, and longer"
    changed.reads[asked] = {"contents": [content(asked, other)]}
    listed = digest(FILES["development-plan"][TEMPLATE])

    assert failure(changed) == (
        f"{LEAD}development-plan's file {TEMPLATE} has SHA-256 {digest(other)}, "
        f"and the listing gives {listed}"
    )

    resized = Served()
    resized.entry_of("ad-hoc-plan")["resources"][1]["size"] = len(BINARY) + 1

    assert failure(resized) == (
        f"{LEAD}ad-hoc-plan's file assets/icon.bin is {len(BINARY)} bytes, "
        f"and the listing gives {len(BINARY) + 1}"
    )


ASKED = uri("development-plan")
NOT_ONE_CONTENT = (
    f"the reply to the read of {ASKED} is not one content for that file holding either text or "
    "a blob"
)
BAD_BLOB = f"the read of {ASKED} returned a blob that is not valid base64"
BAD_TEXT = f"the read of {ASKED} returned text that cannot be written as UTF-8"


@pytest.mark.parametrize(
    ("reply", "detail"),
    [
        ({}, NOT_ONE_CONTENT),
        ({"contents": []}, NOT_ONE_CONTENT),
        ({"contents": {"uri": ASKED, "text": "x"}}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED, "text": "x"}] * 2}, NOT_ONE_CONTENT),
        ({"contents": ["x"]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": uri("ad-hoc-plan"), "text": "x"}]}, NOT_ONE_CONTENT),
        ({"contents": [{"text": "x"}]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED}]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED, "text": "x", "blob": "eA=="}]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED, "text": 7}]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED, "blob": None}]}, NOT_ONE_CONTENT),
        ({"contents": [{"uri": ASKED, "blob": "not base64!"}]}, BAD_BLOB),
        ({"contents": [{"uri": ASKED, "blob": "eA"}]}, BAD_BLOB),
        ({"contents": [{"uri": ASKED, "blob": "é==="}]}, BAD_BLOB),
        # Decodes once the stray character is dropped, which only a lenient decoder does.
        ({"contents": [{"uri": ASKED, "blob": "eA!=="}]}, BAD_BLOB),
        ({"contents": [{"uri": ASKED, "text": "lone \ud800 surrogate"}]}, BAD_TEXT),
    ],
)
def test_a_reply_that_is_no_single_decodable_content_fails(reply, detail):
    served = Served()
    served.reads[ASKED] = reply

    assert failure(served) == LEAD + detail


OUTSIDE = "development-plan lists the file {}, which is not under skill://development-plan/"
REFUSED = (
    "development-plan lists the file {}, whose path the runner does not write: a served path is "
    'relative, with no empty, ".", or ".." part, no backslash and no NUL'
)


@pytest.mark.parametrize(
    ("listed", "template"),
    [
        (uri("ad-hoc-plan", "other.md"), OUTSIDE),
        ("file:///etc/passwd", OUTSIDE),
        ("skill://development-plan-more/x.md", OUTSIDE),
        *[
            (uri("development-plan", relative), REFUSED)
            for relative in (
                "",
                "/etc/passwd",
                "../escape.md",
                "references/../../escape.md",
                "..",
                "./SKILL.md",
                "references/.",
                "references//x.md",
                "references/",
                "references\\x.md",
                "x\x00.md",
            )
        ],
    ],
)
def test_a_resource_path_that_could_leave_the_copy_fails_with_nothing_written(listed, template):
    served = Served()
    served.entry_of("development-plan")["resources"].append(
        {"uri": listed, "digest": digest(b"x"), "size": 1}
    )
    served.reads[listed] = {"contents": [content(listed, b"x")]}

    # The message is one line, so a NUL or any whitespace in it is joined as the line is.
    assert failure(served) == " ".join((LEAD + template.format(listed)).split())


def test_a_resource_listed_twice_or_a_skill_without_skill_md_fails():
    twice = Served()
    resources = twice.entry_of("ad-hoc-plan")["resources"]
    resources.append(dict(resources[1]))

    assert failure(twice) == (
        f"{LEAD}the journey server lists {uri('ad-hoc-plan', 'assets/icon.bin')} more than once"
    )

    headless = Served()
    del headless.entry_of("ad-hoc-plan")["resources"][0]

    assert failure(headless) == (
        f"{LEAD}the journey server does not list {uri('ad-hoc-plan')}"
    )


def with_resource(change: Callable[[dict], None]) -> Served:
    served = Served()
    change(served.entry_of("development-plan")["resources"][0])
    return served


NO_DIGEST = f"the listing gives development-plan's file {ASKED} no usable digest"
NO_SIZE = f"the listing gives development-plan's file {ASKED} no usable size"


def listed_as(listing: object) -> Served:
    served = Served()
    served.listing = listing
    return served


def entry_without_resources(value: object) -> Served:
    served = Served()
    served.entry_of("development-plan")["resources"] = value
    return served


@pytest.mark.parametrize(
    ("served", "detail"),
    [
        (listed_as({}), "the journey server does not list development-plan"),
        (listed_as({"skills": "two"}), "the journey server does not list development-plan"),
        (listed_as({"skills": ["x", {}]}), "the journey server does not list development-plan"),
        (entry_without_resources(None), f"the journey server does not list {ASKED}"),
        (entry_without_resources({}), f"the journey server does not list {ASKED}"),
        (entry_without_resources([]), f"the journey server does not list {ASKED}"),
        (entry_without_resources(["x"]), OUTSIDE.format(None)),
        (with_resource(lambda r: r.pop("uri")), OUTSIDE.format(None)),
        (with_resource(lambda r: r.update(uri=7)), OUTSIDE.format(7)),
        (with_resource(lambda r: r.pop("digest")), NO_DIGEST),
        (with_resource(lambda r: r.update(digest=7)), NO_DIGEST),
        (with_resource(lambda r: r.update(digest="md5:abc")), NO_DIGEST),
        (with_resource(lambda r: r.pop("size")), NO_SIZE),
        (with_resource(lambda r: r.update(size="12")), NO_SIZE),
        (with_resource(lambda r: r.update(size=True)), NO_SIZE),
        (with_resource(lambda r: r.update(size=-1)), NO_SIZE),
    ],
)
def test_a_malformed_listing_fails_as_fetch_failed(served, detail):
    assert failure(served) == LEAD + detail


@pytest.mark.parametrize("method", ["server/discover", "skills/list"])
def test_a_server_error_becomes_fetch_failed_carrying_its_message(method):
    def answer(asked: str, params: dict) -> dict:
        if asked == method:
            raise SkillServerError(f"the journey server refused {method}: boom")
        return Served().answer(asked, params)

    writer = a_writer()
    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(answer), writer)

    assert str(failed.value) == f"{LEAD}the journey server refused {method}: boom"
    assert writer.mock_calls == []

    # On a read the port's message says which request, so the line names the skill and the file.
    read = uri("ad-hoc-plan", "assets/icon.bin")

    def refuses_one_read(asked: str, params: dict) -> dict:
        if params.get("uri") == read:
            raise SkillServerError(f"the journey server refused {asked} {read}: boom")
        return Served().answer(asked, params)

    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(refuses_one_read), writer)

    assert str(failed.value) == f"{LEAD}the journey server refused resources/read {read}: boom"
    assert writer.mock_calls == []


def test_a_writer_that_fails_becomes_fetch_failed():
    no_root = a_writer()
    no_root.new_root.side_effect = OSError(28, "No space left on device", "/served")

    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(Served().answer), no_root)

    assert str(failed.value) == f"{LEAD}[Errno 28] No space left on device: '/served'"

    no_write = a_writer()
    no_write.write.side_effect = [None, OSError(28, "No space left on device")]

    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(Served().answer), no_write)

    assert str(failed.value) == (
        f"{LEAD}development-plan/{TEMPLATE}: [Errno 28] No space left on device"
    )


def test_the_failure_message_is_one_line():
    def answer(method: str, params: dict) -> dict:
        raise SkillServerError("first line\nsecond line\r\n\tthird  line\n")

    with pytest.raises(FetchFailed) as failed:
        fetch_served_skills(server_over(answer), a_writer())

    assert str(failed.value) == LEAD + "first line second line third line"
