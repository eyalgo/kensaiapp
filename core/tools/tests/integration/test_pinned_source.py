"""`ManifestPinnedSources` against real pins made by `pin.make` under `tmp_path`."""

from __future__ import annotations

import subprocess

from kensai.adapters.pinned_source import ManifestPinnedSources
from kensai.ports.pinned_source import PinnedSource
from test_commit_builder_support import _init_repo
from test_version_resolvers_support import _pin_of


def test_a_pins_host_and_commit_are_answered(tmp_path):
    host = tmp_path / "host"
    host.mkdir()
    _init_repo(host)
    head = subprocess.run(
        ["git", "-C", str(host), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    made = _pin_of(host, tmp_path)

    answer = ManifestPinnedSources().of_core(made.core)

    assert answer == PinnedSource(host_root=host.resolve(), head=head)


def test_a_pin_with_no_recorded_commit_answers_no_head(tmp_path):
    host = tmp_path / "host"
    (host / "core").mkdir(parents=True)
    (host / "core" / "marker.txt").write_text("core\n")
    made = _pin_of(host, tmp_path)

    answer = ManifestPinnedSources().of_core(made.core)

    assert answer == PinnedSource(host_root=host.resolve(), head=None)


def test_a_core_in_no_pin_answers_none(tmp_path):
    core = tmp_path / "live" / "core"
    core.mkdir(parents=True)

    assert ManifestPinnedSources().of_core(core) is None
