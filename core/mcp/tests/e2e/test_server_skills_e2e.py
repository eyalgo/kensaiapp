"""Tests of the real journey server serving the real groups over stdio, started as its own process,
each listing equal to the file it serves.
"""

from __future__ import annotations

import hashlib
import sys

import pytest
import seat
import yaml
from server_test_support import (
    REPO_ROOT,
    START_FILE,
    _ChildServer,
    _suite_environment_without_the_stamp,
)

# ---- the real server over stdio, serving the real groups ----------------------------------------


def _child(*options: str, env: dict[str, str] | None = None) -> _ChildServer:
    return _ChildServer([sys.executable, "-B", str(START_FILE), *options], cwd=REPO_ROOT, env=env)


@pytest.mark.parametrize("options", [(), ("--role", "tech-lead")])
def test_the_server_serves_the_tech_leads_skills_each_listing_equal_to_what_it_serves(options):
    child = _child(*options)
    try:
        discovered = child.ask("server/discover", {})["result"]
        skills = child.ask("skills/list", {})["result"]["skills"]
        reads = {
            resource["uri"]: child.ask("resources/read", {"uri": resource["uri"]})["result"]
            for skill in skills
            for resource in skill["resources"]
        }
        fetched = [
            child.ask("skills/get", {"uri": skill["uri"]})["result"]["skill"] for skill in skills
        ]
    finally:
        child.close()

    group = REPO_ROOT / "skills" / "tech-lead" / ".claude" / "skills"
    assert "io.modelcontextprotocol/skills" in discovered["capabilities"]["extensions"]
    assert sorted(skill["frontmatter"]["name"] for skill in skills) == sorted(
        path.parent.name for path in group.glob("*/SKILL.md")
    )
    assert fetched == skills
    for skill in skills:
        served_skill_md = reads[skill["uri"]]["contents"][0]["text"]
        assert skill["frontmatter"] == yaml.safe_load(served_skill_md.split("\n---", 1)[0][4:])
        for resource in skill["resources"]:
            [content] = reads[resource["uri"]]["contents"]
            served = content["text"].encode("utf-8")
            assert resource["digest"] == "sha256:" + hashlib.sha256(served).hexdigest()
            assert resource["size"] == len(served)


def test_a_role_not_yet_served_declares_no_skills_extension_and_answers_no_skill_method():
    child = _child("--role", "pm")
    try:
        capabilities = child.ask("server/discover", {})["result"]["capabilities"]
        refused = child.ask("skills/list", {})
    finally:
        child.close()

    assert "extensions" not in capabilities and "resources" not in capabilities
    assert refused["error"]["code"] == -32601


def test_a_start_under_a_seat_stamp_serves_no_skill_and_declares_no_extension():
    env = {**_suite_environment_without_the_stamp(), seat.SEAT_VARIABLE: "developer"}
    child = _child(env=env)
    try:
        capabilities = child.ask("server/discover", {})["result"]["capabilities"]
        refused = child.ask("skills/list", {})
    finally:
        child.close()

    assert "extensions" not in capabilities and "resources" not in capabilities
    assert refused["error"]["code"] == -32601
