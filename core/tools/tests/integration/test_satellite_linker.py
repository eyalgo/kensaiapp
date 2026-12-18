"""`LinkSatelliteLinker` against the real linker, on a host and satellite built on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

import link_satellite
from kensai.adapters.satellite_linker import LinkSatelliteLinker


@pytest.fixture
def host(tmp_path: Path) -> Path:
    """A host holding a `.claude/` layer and one journey seat's agent file."""
    root = tmp_path / "host"
    (root / ".claude" / "hooks").mkdir(parents=True)
    (root / ".claude" / "settings.json").write_text("{}\n")
    agents = root / "skills" / "pm" / ".claude" / "agents"
    agents.mkdir(parents=True)
    (agents / "pm.md").write_text("pm\n")
    return root


def _snapshot(root: Path) -> list[tuple[str, bytes | None]]:
    return sorted(
        (str(path.relative_to(root)), path.read_bytes() if path.is_file() else None)
        for path in root.rglob("*")
    )


def test_check_returns_the_linkers_check_report_and_writes_nothing(host, tmp_path):
    satellite = tmp_path / "satellite"
    satellite.mkdir()

    report = LinkSatelliteLinker().check(satellite, host, "consumer")

    assert report == link_satellite.link_satellite(
        satellite, host, skills_mode="consumer", check=True
    )
    assert report.created
    assert _snapshot(satellite) == []


def test_seat_links_returns_what_the_linker_reads_off_the_host(host):
    links = LinkSatelliteLinker().seat_links(host)

    assert links == link_satellite.seat_links(host)
    assert [link.name for link in links] == ["pm.md"]


def test_a_refusal_the_linker_raises_goes_out_unchanged(tmp_path):
    with pytest.raises(SystemExit) as refused:
        LinkSatelliteLinker().check(tmp_path / "satellite", tmp_path / "no-host", "consumer")

    assert str(refused.value).startswith("error: host has no .claude/ layer")
