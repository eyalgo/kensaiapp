"""Tests that every real skill of every group in this instance can be served by the journey server
under its own name, read from the repository's own skill folders, and that the Tech Lead's two
planning skills are served with the files they name.
"""

from __future__ import annotations

import hashlib

from kensai_mcp.adapters.journey import DiskSkillFiles
from kensai_mcp.domain.journey.skill_serving import ServedSkill, SkillCatalogue
from kensai_mcp.entrypoints.kensaiapp.server import SERVED_NAMES, served_skills
from server_test_support import REPO_ROOT

TECH_LEAD_SKILLS = REPO_ROOT / "skills" / "tech-lead" / ".claude" / "skills"
PLAN_PROMPT_URI = "skill://development-plan/prompts/plan.md"
INTELLIGENCE = ("claude.md", "codex.md", "gemini.md", "hf.md", "ollama.md")
DEVELOPMENT_PLAN_FILES = [
    "SKILL.md",
    *(f"intelligence/{name}" for name in INTELLIGENCE),
    "launcher.md",
    "prompts/plan.md",
    "references/tl_instruction_template.md",
]
AD_HOC_PLAN_FILES = [
    "README.md",
    "SKILL.md",
    *(f"intelligence/{name}" for name in INTELLIGENCE),
    "launcher.md",
    "templates/brief.md",
    "templates/report.md",
]


def test_every_real_skill_of_every_group_can_be_served_under_its_own_name():
    # Groups join SERVED_ROLES one at a time; none should find a skill it cannot serve.
    skills = tuple(
        ServedSkill(path.parent.name, path.parent)
        for path in sorted(REPO_ROOT.glob("skills/*/.claude/skills/*/SKILL.md"))
    )
    catalogue = SkillCatalogue(DiskSkillFiles(), skills)

    assert catalogue.left_out == ()
    assert len(catalogue.entries()) == len(skills) > 0


def test_the_server_lists_nine_files_for_development_plan_and_ten_for_ad_hoc_plan():
    listed = {
        entry["frontmatter"]["name"]: [
            resource["uri"].removeprefix(f"skill://{entry['frontmatter']['name']}/")
            for resource in entry["resources"]
        ]
        for entry in _tech_lead_catalogue().entries()
    }

    assert sorted(listed["development-plan"]) == sorted(DEVELOPMENT_PLAN_FILES)
    assert len(listed["development-plan"]) == 9
    assert sorted(listed["ad-hoc-plan"]) == sorted(AD_HOC_PLAN_FILES)
    assert len(listed["ad-hoc-plan"]) == 10
    assert [name for name in listed["ad-hoc-plan"] if name.startswith("prompts/")] == []


def test_reading_the_plan_prompt_returns_the_disk_bytes_and_its_listed_digest_and_size_match():
    catalogue = _tech_lead_catalogue()
    on_disk = (TECH_LEAD_SKILLS / "development-plan" / "prompts" / "plan.md").read_bytes()
    (listed,) = [
        resource
        for entry in catalogue.entries()
        for resource in entry["resources"]
        if resource["uri"] == PLAN_PROMPT_URI
    ]

    assert catalogue.read(PLAN_PROMPT_URI)["text"].encode("utf-8") == on_disk
    assert listed["digest"] == "sha256:" + hashlib.sha256(on_disk).hexdigest()
    assert listed["size"] == len(on_disk)


def _tech_lead_catalogue() -> SkillCatalogue:
    files = DiskSkillFiles()
    skills = served_skills("tech-lead", REPO_ROOT, files, served_names=SERVED_NAMES)
    return SkillCatalogue(files, skills)
