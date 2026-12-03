"""Tests that the agent runner's skills client writes the Tech Lead's two skills and nothing else,
when the journey server's own code lists it a skill of a second role too.

The server is the server's own `StdioServer`, `SkillCatalogue` and `DiskSkillFiles`, served on a
thread over a pair of real pipes and reading this repository's skill folders. The client is the
runner's own line client, fetch and copy writer. They sit here, with the server's tests, because
the marks check refuses an import of the server's package under `core/tools/kensai/`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from kensai.adapters.served_copy import TemporaryCopyWriter
from kensai.adapters.skill_server import REQUEST_LIMIT_SECONDS, LineSkillServer
from kensai.domain.served_skill_fetch import fetch_served_skills
from kensai_mcp.adapters.journey import DiskSkillFiles
from kensai_mcp.domain.journey.mcp_stdio import StdioServer
from kensai_mcp.domain.journey.skill_serving import ServedSkill, SkillCatalogue
from kensai_mcp.entrypoints.kensaiapp.server import SERVED_NAMES, served_skills
from server_test_support import REPO_ROOT, skill_folder_paths

TECH_LEAD_SKILLS = REPO_ROOT / "skills" / "tech-lead" / ".claude" / "skills"
SECOND_ROLE_SKILL = (
    REPO_ROOT / "skills" / "architect" / ".claude" / "skills" / "development-design"
)


def test_the_runner_writes_the_tech_leads_two_skills_and_nothing_of_a_third_listed_one(tmp_path):
    files = DiskSkillFiles()
    skills = (
        *served_skills("tech-lead", REPO_ROOT, files, served_names=SERVED_NAMES),
        ServedSkill(SECOND_ROLE_SKILL.name, SECOND_ROLE_SKILL),
    )
    sent: list[str] = []

    with _client_of(SkillCatalogue(files, skills), sent) as client:
        root = fetch_served_skills(client, TemporaryCopyWriter(tmp_path))

    (listing,) = [
        reply["result"]["skills"]
        for reply in map(json.loads, sent)
        if "skills" in reply.get("result", {})
    ]
    assert sorted(entry["uri"] for entry in listing) == [
        "skill://ad-hoc-plan/SKILL.md",
        "skill://development-design/SKILL.md",
        "skill://development-plan/SKILL.md",
    ]
    assert sorted(folder.name for folder in root.iterdir()) == ["ad-hoc-plan", "development-plan"]
    for name in ("ad-hoc-plan", "development-plan"):
        held = _fingerprints(TECH_LEAD_SKILLS / name)
        assert "SKILL.md" in held
        assert _fingerprints(root / name) == held
    assert [path for path in tmp_path.rglob("*") if SECOND_ROLE_SKILL.name in path.parts] == []


def test_the_runner_copy_holds_the_plan_prompt_and_the_template(tmp_path):
    root = _fetched_copy(tmp_path)

    assert (root / "development-plan" / "prompts" / "plan.md").is_file()
    assert (root / "development-plan" / "references" / "tl_instruction_template.md").is_file()


# Each row: the served file, the path text it names, and the folder that path is read from (the
# file's own folder for a `../` path, the skill's folder for `prompts/…` and `references/…`).
NAMED_PATHS = (
    (
        "development-plan/prompts/plan.md",
        "references/tl_instruction_template.md",
        "development-plan",
    ),
    ("development-plan/SKILL.md", "prompts/plan.md", "development-plan"),
    ("ad-hoc-plan/SKILL.md", "../development-plan/prompts/plan.md", "ad-hoc-plan"),
    ("ad-hoc-plan/README.md", "../development-plan/prompts/plan.md", "ad-hoc-plan"),
    (
        "ad-hoc-plan/README.md",
        "../development-plan/references/tl_instruction_template.md",
        "ad-hoc-plan",
    ),
)


def test_every_path_the_plan_skills_name_resolves_inside_the_copy(tmp_path):
    root = _fetched_copy(tmp_path)

    for served_file, named, base in NAMED_PATHS:
        written = root / served_file
        assert written.is_file(), served_file
        assert named in written.read_text(encoding="utf-8"), (served_file, named)
        resolved = (root / base / named).resolve()
        assert resolved.is_file(), (served_file, named)
        assert root.resolve() in resolved.parents, (served_file, named)


def test_no_file_written_for_either_skill_names_a_skill_folder_path(tmp_path):
    root = _fetched_copy(tmp_path)

    named = {
        path.relative_to(root).as_posix(): found
        for skill in ("ad-hoc-plan", "development-plan")
        for path in sorted((root / skill).rglob("*"))
        if path.is_file()
        if (found := skill_folder_paths(path.read_text(encoding="utf-8")))
    }

    assert named == {}


def _fetched_copy(tmp_path: Path) -> Path:
    """The runner's copy of the Tech Lead's two skills, fetched from the server's own loop."""
    files = DiskSkillFiles()
    skills = served_skills("tech-lead", REPO_ROOT, files, served_names=SERVED_NAMES)
    with _client_of(SkillCatalogue(files, skills), []) as client:
        return fetch_served_skills(client, TemporaryCopyWriter(tmp_path))


@contextmanager
def _client_of(catalogue: SkillCatalogue, sent: list[str]) -> Iterator[LineSkillServer]:
    """The runner's line client on the server's own stdio loop serving `catalogue`. Every line the
    server sends is added to `sent` on its way to the client, so nothing asks the server twice.
    """
    server_reads, client_writes = _pipe()
    tee_reads, server_writes = _pipe()
    client_reads, tee_writes = _pipe()
    server = StdioServer(
        incoming=server_reads,
        outgoing=server_writes,
        diagnostics=io.StringIO(),
        tools=[],
        server_name="kensaiapp",
        server_version="0.0.0",
        instructions="",
        skills=catalogue,
    )

    def serve() -> None:
        # Closing the server's output is what ends the tee, and through it the client's reader.
        with server_writes:
            server.serve()

    def tee() -> None:
        with tee_writes:
            for line in tee_reads:
                sent.append(line)
                tee_writes.write(line)
                tee_writes.flush()

    threads = [threading.Thread(target=target, daemon=True) for target in (serve, tee)]
    for thread in threads:
        thread.start()
    client = LineSkillServer(client_reads, client_writes, REQUEST_LIMIT_SECONDS)
    try:
        yield client
    finally:
        client.close()
        for thread in threads:
            thread.join()
        # Every writing end is closed by now, so each of these has reached its end.
        for stream in (server_reads, tee_reads, client_reads):
            stream.close()


def _pipe() -> tuple[TextIO, TextIO]:
    """A real pipe, as its reading and writing text streams."""
    reading, writing = os.pipe()
    return open(reading, encoding="utf-8"), open(writing, "w", encoding="utf-8")


def _fingerprints(folder: Path) -> dict[str, tuple[str, int]]:
    """Each file below `folder`, outside a bytecode cache, as its SHA-256 and size."""
    return {
        path.relative_to(folder).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_size,
        )
        for path in folder.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
