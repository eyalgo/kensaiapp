"""`resolve_prompt_version` — the `Prompt-Version:` trailer value, on the real adapters.

Each case runs on a repository made under `tmp_path`, in place and under a pin.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

import pin
from kensai.domain.commit_builder.prompt_version import resolve_prompt_version
from test_commit_builder_support import _add_prompt_fixture, _commit_all, _init_repo
from test_version_resolvers_support import (
    _init_pin_host,
    _pin_of,
    _real_git,
    _real_source_files,
    _record_commit,
)


def test_resolve_prompt_version_under_a_pin_resolves_against_source_head(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version="3.5.0")
    adding_sha = subprocess.run(
        ["git", "-C", str(host), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)

    result = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result == f"cto_create_srs@3.5.0 {adding_sha}"


def test_resolve_prompt_version_under_a_pin_ignores_a_later_host_commit(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version="3.5.0")
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    before = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    (host / "core" / "prompts" / "cto_create_srs.md").write_text(
        '---\nversion: "3.5.0"\n---\n\n# changed\n'
    )
    subprocess.run(
        ["git", "-C", str(host), "add", "core/prompts/cto_create_srs.md"],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(host), "commit", "-q", "-m", "post-pin edit"],
        check=True, capture_output=True, text=True,
    )

    after = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert after == before


def test_resolve_prompt_version_under_a_pin_with_no_source_head_returns_none(tmp_path):
    host = tmp_path / "host"
    prompts_dir = host / "core" / "prompts"
    prompts_dir.mkdir(parents=True)
    (prompts_dir / "cto_create_srs.md").write_text('---\nversion: "3.5.0"\n---\n\n# x\n')
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    assert made.source_head is None

    assert resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_format_and_full_sha(tmp_path):
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_srs", version="3.5.0")

    result = resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    # Shape only — name@semver, single space, full-length 40-hex SHA (never
    # abbreviated). Not an exact-version assertion: a fixture prompt's version
    # is arbitrary, and this must not couple to a live prompt's real version.
    assert result is not None
    assert re.match(r"^cto_create_srs@\d+\.\d+\.\d+ [0-9a-f]{40}$", result)


def test_resolve_prompt_version_no_prompt_name_returns_none(tmp_path):
    # Explicit-only, born with the property Skill-Version: had to be corrected
    # into: with no prompt_name the value is None regardless of what prompt
    # sources exist on disk. Nothing is ever inferred from the actor.
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_srs", version="3.5.0")
    assert resolve_prompt_version(
        str(tmp_path), git=_real_git(), files=_real_source_files()
    ) is None
    assert resolve_prompt_version(
        str(tmp_path), None, git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_unresolvable_returns_none(tmp_path):
    # An explicit prompt_name whose source cannot be read — never fabricate a
    # value, never raise. Two sub-cases: the file absent, and the file present
    # but carrying no version: line.
    _init_repo(tmp_path)

    # (a) prompt source entirely absent
    assert resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    ) is None

    # (b) prompt present, no version: line in its frontmatter
    _add_prompt_fixture(tmp_path, "cto_create_srs", version=None)
    assert resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_uncommitted_source_returns_none(tmp_path):
    # The third unresolvable sub-case: the prompt is present AND carries a
    # version: line, but has no committed revision. The semver resolves from
    # disk, but there is no source SHA — so the value is None. Pins the
    # `sha is None` branch the other two sub-cases stop short of.
    _init_repo(tmp_path)
    prompts_dir = tmp_path / "core" / "prompts"
    prompts_dir.mkdir(parents=True)
    (prompts_dir / "cto_create_srs.md").write_text('---\nversion: "3.5.0"\n---\n\n# x\n')
    # Deliberately NOT staged/committed.
    assert resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_names_the_prompt_not_another(tmp_path):
    # Two prompts on disk, so a wrong resolution would still find *a* prompt —
    # the assertion pins the NAME, catching resolution of the wrong one.
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_srs", version="3.5.0")
    _add_prompt_fixture(tmp_path, "declare_loader_domain", version="1.0.0")

    result = resolve_prompt_version(
        str(tmp_path), "declare_loader_domain", git=_real_git(), files=_real_source_files()
    )

    assert result is not None
    assert result.startswith("declare_loader_domain@"), result


def test_resolve_prompt_version_sha_tracks_the_prompt_not_head(tmp_path):
    # The SHA is the prompt file's last-modifying commit, never repo HEAD —
    # HEAD moves on every commit and would carry no drift signal. Commit
    # something unrelated afterwards and the value must not move.
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_srs", version="3.5.0")
    before = resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    (tmp_path / "unrelated.txt").write_text("unrelated\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "unrelated.txt"],
                   check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "unrelated"],
                   check=True, capture_output=True, text=True)

    after = resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )
    head = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    assert after == before
    assert after is not None and not after.endswith(head)


def _add_skill_prompt_fixture(path: Path, skill: str, prompt: str, version: str = "1.0.0") -> str:
    skill_dir = path / ".claude" / "skills" / skill
    (skill_dir / "prompts").mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f'---\nname: {skill}\nmetadata:\n  version: "2.0.0"\n---\n\n# {skill}\n'
    )
    (skill_dir / "prompts" / f"{prompt}.md").write_text(
        f'---\nversion: "{version}"\n---\n\nFixture only.\n'
    )
    return _commit_all(path, f"fixture: add {skill}/{prompt}")


def test_resolve_prompt_version_skill_folder_prompt(tmp_path):
    _init_repo(tmp_path)
    sha = _add_skill_prompt_fixture(tmp_path, "nemo", "thin", version="1.0.0")

    assert resolve_prompt_version(
        str(tmp_path), "nemo/thin", git=_real_git(), files=_real_source_files()
    ) == f"nemo/thin@1.0.0 {sha}"


def test_resolve_prompt_version_skill_folder_sha_tracks_the_prompt_not_the_skill(tmp_path):
    _init_repo(tmp_path)
    sha = _add_skill_prompt_fixture(tmp_path, "nemo", "thin")
    (tmp_path / ".claude" / "skills" / "nemo" / "SKILL.md").write_text(
        "---\nname: nemo\n---\nchanged\n"
    )
    _commit_all(tmp_path, "edit the skill, not the prompt")

    assert resolve_prompt_version(
        str(tmp_path), "nemo/thin", git=_real_git(), files=_real_source_files()
    ) == f"nemo/thin@1.0.0 {sha}"


def test_resolve_prompt_version_bare_name_never_reaches_a_skill_folder(tmp_path):
    _init_repo(tmp_path)
    _add_skill_prompt_fixture(tmp_path, "nemo", "thin")

    assert resolve_prompt_version(
        str(tmp_path), "thin", git=_real_git(), files=_real_source_files()
    ) is None


@pytest.mark.parametrize("name", ["ghost/thin", "nemo/absent", "nemo/", "/thin", "nemo/thin/extra"])
def test_resolve_prompt_version_skill_folder_unresolvable_returns_none(tmp_path, name):
    _init_repo(tmp_path)
    _add_skill_prompt_fixture(tmp_path, "nemo", "thin")

    assert resolve_prompt_version(
        str(tmp_path), name, git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_gives_none_for_a_nested_prompt_that_is_there(tmp_path):
    # A name is `<prompt>` or `<skill>/<prompt>` and goes no deeper, even where the file exists.
    _init_repo(tmp_path)
    _add_skill_prompt_fixture(tmp_path, "nemo", "thin")
    nested = tmp_path / ".claude" / "skills" / "nemo" / "prompts" / "thin" / "extra.md"
    nested.parent.mkdir()
    nested.write_text('---\nversion: "1.0.0"\n---\n\nFixture only.\n')
    _commit_all(tmp_path, "fixture: a prompt one folder deeper")

    assert resolve_prompt_version(
        str(tmp_path), "nemo/thin/extra", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_prompt_version_reads_a_prompt_written_with_windows_line_endings(tmp_path):
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "crlf", version="4.5.6")
    prompt_md = tmp_path / "core" / "prompts" / "crlf.md"
    prompt_md.write_bytes(prompt_md.read_bytes().replace(b"\n", b"\r\n"))
    sha = _commit_all(tmp_path, "fixture: windows line endings")

    result = resolve_prompt_version(
        str(tmp_path), "crlf", git=_real_git(), files=_real_source_files()
    )

    assert result == f"crlf@4.5.6 {sha}"


def test_resolve_prompt_version_gives_none_when_the_pinned_host_folder_is_gone(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version="3.5.0")
    made = _pin_of(host, tmp_path)
    host.rename(tmp_path / "moved-away")

    result = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_prompt_version_gives_none_when_the_pins_recorded_commit_is_not_in_the_host(
    tmp_path,
):
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version="3.5.0")
    made = _pin_of(host, tmp_path)
    _record_commit(made, "0" * 40)

    result = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_prompt_version_gives_none_when_the_pins_recorded_commit_starts_with_a_dash(
    tmp_path,
):
    # The git port refuses such a revision before git starts, and that refusal is no value too:
    # provenance never blocks a commit.
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version="3.5.0")
    made = _pin_of(host, tmp_path)
    _record_commit(made, "-not-a-commit")

    result = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_prompt_version_reads_the_version_before_it_asks_for_the_pin(tmp_path):
    # A manifest that cannot be read raises where a value was on its way, and only there: with no
    # version to carry, the pin is never asked.
    host = _init_pin_host(tmp_path)
    _add_prompt_fixture(host, "cto_create_srs", version=None)
    made = _pin_of(host, tmp_path)
    (made.root / "pin.json").write_text("not a manifest")

    result = resolve_prompt_version(
        str(made.root), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_prompt_version_gives_none_for_a_root_in_no_repository(tmp_path):
    prompts = tmp_path / "core" / "prompts"
    prompts.mkdir(parents=True)
    (prompts / "cto_create_srs.md").write_text('---\nversion: "3.5.0"\n---\n\n# prompt\n')

    result = resolve_prompt_version(
        str(tmp_path), "cto_create_srs", git=_real_git(), files=_real_source_files()
    )

    assert result is None
