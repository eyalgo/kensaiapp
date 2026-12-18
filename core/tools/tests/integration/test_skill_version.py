"""`resolve_skill_version` — the `Skill-Version:` trailer value, on the real adapters.

Each case runs on a repository made under `tmp_path`, in place and under a pin.
"""

from __future__ import annotations

import inspect
import os
import re
import subprocess
from pathlib import Path

import pytest

import pin
from kensai.domain.commit_builder import skill_version
from kensai.domain.commit_builder.skill_version import resolve_skill_version
from test_commit_builder_support import _add_skill_fixture, _commit_all, _init_repo
from test_version_resolvers_support import (
    _init_pin_host,
    _pin_of,
    _real_git,
    _real_source_files,
    _record_commit,
)


def test_resolve_skill_version_format_and_full_sha(tmp_path):
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "development-design", version="1.8.0")

    result = resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    )

    # Shape only — name@semver, single space, full-length 40-hex SHA (never
    # abbreviated). Not an exact-version assertion: a fixture skill's version
    # is arbitrary, and this must not couple to a live skill's real version.
    assert result is not None
    assert re.match(r"^development-design@\d+\.\d+\.\d+ [0-9a-f]{40}$", result)


def test_resolve_skill_version_for_a_grouped_skill_with_a_flat_link_carries_the_group_version(
    tmp_path,
):
    # A host that links a grouped skill into its flat `.claude/skills/` must keep the
    # skill's `Skill-Version:` — the flat link answers as the group's directory, so the
    # trailer names the group's version and the group directory's last commit.
    _init_repo(tmp_path)
    group_skills = tmp_path / "skills" / "pm" / ".claude" / "skills"
    skill_dir = group_skills / "seed-pick"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        '---\nname: seed-pick\nmetadata:\n  version: "2.3.4"\n---\n\n# seed-pick\n'
    )
    flat = tmp_path / ".claude" / "skills"
    flat.mkdir(parents=True, exist_ok=True)
    os.symlink("../../skills/pm/.claude/skills/seed-pick", flat / "seed-pick")
    for args in (
        ["add", "skills", ".claude/skills"],
        ["commit", "-q", "-m", "fixture: grouped skill with a flat link"],
    ):
        subprocess.run(
            ["git", "-C", str(tmp_path), *args], check=True, capture_output=True, text=True
        )
    group_sha = subprocess.run(
        ["git", "-C", str(tmp_path), "log", "-1", "--format=%H", "--",
         "skills/pm/.claude/skills/seed-pick"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()

    result = resolve_skill_version(
        str(tmp_path), "seed-pick", git=_real_git(), files=_real_source_files()
    )

    assert result == f"seed-pick@2.3.4 {group_sha}"


def test_resolve_skill_version_no_skill_name_returns_none(tmp_path):
    # Explicit-only: with no skill_name the value is None regardless of what
    # skill sources exist on disk — the skill-less commit path (--role, or a
    # bare --actor with no --skill). A SKILL.md fixture present must NOT resolve
    # without an explicit name (the exact case that returned development-design@…
    # under the retired actor-derivation). Both the omitted-arg default and an
    # explicit None land here.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "development-design", version="1.8.0")
    assert resolve_skill_version(str(tmp_path), git=_real_git(), files=_real_source_files()) is None
    assert resolve_skill_version(
        str(tmp_path), None, git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_unresolvable_returns_none(tmp_path):
    # An explicit skill_name whose source cannot be read — never fabricate a
    # value, never raise. Two sub-cases: SKILL.md absent, and SKILL.md
    # present but carrying no version: line.
    _init_repo(tmp_path)

    # (a) skill source entirely absent
    assert resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    ) is None

    # (b) SKILL.md present, no version: line in its frontmatter
    _add_skill_fixture(tmp_path, "development-design", version=None)
    assert resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_uncommitted_source_returns_none(tmp_path):
    # The third unresolvable sub-case from the intent: an explicit skill whose
    # SKILL.md is present AND carries a version: line, but whose source has no
    # committed revision (nothing in git touches .claude/skills/<name>/). The
    # semver resolves from disk, but there is no source SHA — so the value is
    # None, never fabricated and never raised. This pins the `sha is None`
    # branch that the absent / no-version sub-cases (which stop at semver=None)
    # do not reach.
    _init_repo(tmp_path)
    skill_dir = tmp_path / ".claude" / "skills" / "development-design"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        '---\nname: development-design\nmetadata:\n  version: "1.8.0"\n---\n\n# x\n'
    )
    # Deliberately NOT staged/committed — the SKILL.md is readable from disk
    # (semver resolves) but git log finds no revision for the skill path.
    assert resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_signature_drops_actor():
    # The intent retires the actor parameter: the signature is
    # resolve_skill_version(skill_repo, skill_name=None, *, git, files) — the two
    # ports it reaches git and the disk through, and no `actor`. Pinning
    # the parameter list guards against the derivation being reintroduced
    # through the signature (a companion to the ACTOR_SKILL-deletion assertion).
    import inspect

    params = list(inspect.signature(resolve_skill_version).parameters)
    assert params == ["skill_repo", "skill_name", "git", "files"]
    assert "actor" not in params


def _add_grouped_skill_fixture(
    path: Path, group: str, name: str, version: str | None = "1.8.0"
) -> None:
    """Create and commit a `skills/<group>/.claude/skills/<name>/SKILL.md` fixture — the
    grouped mirror of `_add_skill_fixture`, with no flat branch at all."""
    skill_dir = path / "skills" / group / ".claude" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    version_line = f'  version: "{version}"\n' if version is not None else ""
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        "description: fixture skill for resolve_skill_version tests\n"
        "metadata:\n"
        f"{version_line}"
        "---\n\n"
        f"# {name}\n\nFixture only.\n"
    )
    subprocess.run(
        ["git", "-C", str(path), "add", str(skill_dir.relative_to(path))],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "commit", "-q", "-m", f"fixture: add grouped {name} skill"],
        check=True, capture_output=True, text=True,
    )


def test_resolve_skill_version_resolves_a_grouped_skill(tmp_path):
    _init_repo(tmp_path)
    _add_grouped_skill_fixture(tmp_path, "g", "d", version="2.1.0")
    assert not (tmp_path / ".claude" / "skills").exists()

    result = resolve_skill_version(str(tmp_path), "d", git=_real_git(), files=_real_source_files())

    assert result is not None
    assert re.match(r"^d@2\.1\.0 [0-9a-f]{40}$", result)


def test_resolve_skill_version_grouped_sha_is_the_adding_commit_not_head(tmp_path):
    _init_repo(tmp_path)
    _add_grouped_skill_fixture(tmp_path, "g", "d", version="2.1.0")
    adding_sha = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()

    (tmp_path / "unrelated.txt").write_text("unrelated\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "unrelated.txt"],
                    check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "unrelated"],
                    check=True, capture_output=True, text=True)

    result = resolve_skill_version(str(tmp_path), "d", git=_real_git(), files=_real_source_files())

    assert result == f"d@2.1.0 {adding_sha}"


def test_resolve_skill_version_flat_still_resolves_unchanged(tmp_path):
    # test_resolve_skill_version_format_and_full_sha and its three neighbours already pin this;
    # one more inline check that flat resolution was not disturbed by the grouped adoption.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "development-design", version="1.8.0")

    result = resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is not None
    assert re.match(r"^development-design@1\.8\.0 [0-9a-f]{40}$", result)


def test_resolve_skill_version_two_grouped_copies_is_ambiguous_returns_none(tmp_path):
    _init_repo(tmp_path)
    _add_grouped_skill_fixture(tmp_path, "a", "d", version="1.0.0")
    _add_grouped_skill_fixture(tmp_path, "b", "d", version="1.0.0")

    assert resolve_skill_version(
        str(tmp_path), "d", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_grouped_uncommitted_source_returns_none(tmp_path):
    _init_repo(tmp_path)
    skill_dir = tmp_path / "skills" / "g" / ".claude" / "skills" / "d"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        '---\nname: d\nmetadata:\n  version: "1.0.0"\n---\n\n# d\n'
    )
    # Deliberately not staged/committed.

    assert resolve_skill_version(
        str(tmp_path), "d", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_grouped_no_version_line_returns_none(tmp_path):
    _init_repo(tmp_path)
    _add_grouped_skill_fixture(tmp_path, "g", "d", version=None)

    assert resolve_skill_version(
        str(tmp_path), "d", git=_real_git(), files=_real_source_files()
    ) is None


def test_no_docstring_claims_the_skill_source_always_lives_at_flat():
    source = inspect.getsource(skill_version)
    assert "always lives at" not in source


def test_resolve_skill_version_under_a_pin_resolves_against_source_head(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version="1.8.0")
    adding_sha = subprocess.run(
        ["git", "-C", str(host), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)

    result = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result == f"development-design@1.8.0 {adding_sha}"


def test_resolve_skill_version_under_a_pin_ignores_a_later_host_commit(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version="1.8.0")
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    before = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    # A commit that touches the very skill directory, landed on the host AFTER the pin was
    # made — must not change what the still-running pinned session resolves.
    (host / ".claude" / "skills" / "development-design" / "SKILL.md").write_text(
        '---\nname: development-design\nmetadata:\n  version: "1.8.0"\n---\n\n# changed\n'
    )
    subprocess.run(
        ["git", "-C", str(host), "add", ".claude/skills/development-design/SKILL.md"],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(host), "commit", "-q", "-m", "post-pin edit"],
        check=True, capture_output=True, text=True,
    )

    after = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert after == before


def _add_skill_fixture_no_git(path: Path, name: str, version: str = "1.8.0") -> None:
    """The non-git twin of `_add_skill_fixture` — writes the SKILL.md fixture with no repo at
    all, for the "host was never a git work tree" pin case."""
    skill_dir = path / ".claude" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        "metadata:\n"
        f'  version: "{version}"\n'
        "---\n\n"
        f"# {name}\n\nFixture only.\n"
    )


def test_resolve_skill_version_under_a_pin_with_no_source_head_returns_none(tmp_path):
    # A pin made from a host that is not a git work tree carries no `source_head` at all — there
    # is nowhere for `pinned_last_commit` to resolve a revision from, and it must not guess.
    host = tmp_path / "host"
    _add_skill_fixture_no_git(host, "development-design", version="1.8.0")
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    assert made.source_head is None

    assert resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    ) is None


# ── every producing skill NAME resolves when passed explicitly ──────────────
# The producing skills the pipeline records provenance for (the six change-pipeline
# stages + the two executive-tier skills product-prd, product-srs).
# This replaces the retired actor->skill derivation coverage: there is no
# ACTOR_SKILL map to mistype now, so what remains worth pinning is that each
# producing skill NAME resolves to a well-formed value when named explicitly.
# The list is hard-coded from the spec (deliberately not read off any module
# map) so it stays a real, independent assertion of the resolver's shape.
PRODUCING_SKILLS = [
    "product-prd",
    "product-srs",
    "development-specs",
    "development-design",
    "development-plan",
    "development-implementation",
    "development-code-integrity",
    "development-audit",
]


@pytest.mark.parametrize("skill_name", PRODUCING_SKILLS)
def test_each_producing_skill_name_resolves(tmp_path, skill_name):
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, skill_name, version="1.0.0")
    result = resolve_skill_version(
        str(tmp_path), skill_name, git=_real_git(), files=_real_source_files()
    )
    assert result is not None, (
        f"producing skill {skill_name!r} did not resolve to a value"
    )
    assert result.startswith(f"{skill_name}@")


def test_resolve_skill_version_resolves_named_skill_not_another(tmp_path):
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "product-srs", version="2.0.0")
    _add_skill_fixture(tmp_path, "product-sdd-write", version="1.0.0")
    result = resolve_skill_version(
        str(tmp_path), "product-sdd-write", git=_real_git(), files=_real_source_files()
    )
    assert result is not None
    assert result.startswith("product-sdd-write@")
    assert re.match(r"^product-sdd-write@\d+\.\d+\.\d+ [0-9a-f]{40}$", result)


def test_resolve_skill_version_named_skill_unresolvable_returns_none(tmp_path):
    # A named skill whose source can't be read is None — never a fabrication,
    # and never a fall-back to some other skill that happens to exist on disk.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "product-srs", version="2.0.0")  # a different skill, present
    assert resolve_skill_version(
        str(tmp_path), "product-sdd-write", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_skill_version_sha_tracks_skill_source_not_head(tmp_path):
    # The SHA must identify the SKILL's source revision, not the repo HEAD.
    # The intent's drift signal ("version didn't bump but SHA changed") only
    # works if the SHA moves with the skill's own source and stays put on
    # unrelated commits — a repo-HEAD SHA would change on every commit and
    # carry no signal. Commit the skill fixture (capture its commit), then make
    # an UNRELATED commit that moves HEAD without touching the skill source;
    # the resolved SHA must still be the skill's commit, never the new HEAD.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "development-design", version="1.8.0")

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    skill_sha = git("rev-parse", "HEAD")
    (tmp_path / "unrelated.txt").write_text("unrelated\n")
    git("add", "unrelated.txt")
    git("commit", "-q", "-m", "unrelated: move HEAD without touching the skill")
    head_sha = git("rev-parse", "HEAD")
    assert skill_sha != head_sha  # sanity: HEAD really moved past the skill commit

    result = resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    )
    assert result == f"development-design@1.8.0 {skill_sha}"
    assert not result.endswith(head_sha)


def test_resolve_skill_version_reads_a_skill_written_with_windows_line_endings(tmp_path):
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "crlf", version="4.5.6")
    skill_md = tmp_path / ".claude" / "skills" / "crlf" / "SKILL.md"
    skill_md.write_bytes(skill_md.read_bytes().replace(b"\n", b"\r\n"))
    sha = _commit_all(tmp_path, "fixture: windows line endings")

    result = resolve_skill_version(
        str(tmp_path), "crlf", git=_real_git(), files=_real_source_files()
    )

    assert result == f"crlf@4.5.6 {sha}"


def test_resolve_skill_version_gives_none_when_the_pinned_host_folder_is_gone(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version="1.8.0")
    made = _pin_of(host, tmp_path)
    host.rename(tmp_path / "moved-away")

    result = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_skill_version_gives_none_when_the_pins_recorded_commit_is_not_in_the_host(
    tmp_path,
):
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version="1.8.0")
    made = _pin_of(host, tmp_path)
    _record_commit(made, "0" * 40)

    result = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_skill_version_gives_none_when_the_pins_recorded_commit_starts_with_a_dash(
    tmp_path,
):
    # The git port refuses such a revision before git starts, and that refusal is no value too:
    # provenance never blocks a commit.
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version="1.8.0")
    made = _pin_of(host, tmp_path)
    _record_commit(made, "-not-a-commit")

    result = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_skill_version_reads_the_version_before_it_asks_for_the_pin(tmp_path):
    # A manifest that cannot be read raises where a value was on its way, and only there: with no
    # version to carry, the pin is never asked.
    host = _init_pin_host(tmp_path)
    _add_skill_fixture(host, "development-design", version=None)
    made = _pin_of(host, tmp_path)
    (made.root / "pin.json").write_text("not a manifest")

    result = resolve_skill_version(
        str(made.root), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_skill_version_is_none_for_an_uncommitted_folder_where_a_file_was_committed(
    tmp_path,
):
    # Git is asked about the folder, `/` at its end: the commit of a file that once had the
    # folder's name is no commit of the skill.
    _init_repo(tmp_path)
    skills = tmp_path / ".claude" / "skills"
    skills.mkdir(parents=True)
    (skills / "development-design").write_text("a file\n")
    _commit_all(tmp_path, "fixture: a file with the skill's name")
    (skills / "development-design").unlink()
    _add_skill_fixture_no_git(tmp_path, "development-design")

    result = resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_skill_version_gives_none_for_a_root_in_no_repository(tmp_path):
    _add_skill_fixture_no_git(tmp_path, "development-design", version="1.8.0")

    result = resolve_skill_version(
        str(tmp_path), "development-design", git=_real_git(), files=_real_source_files()
    )

    assert result is None
