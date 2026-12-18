"""Every member of the environment decision's value sets is written by its own token."""

from __future__ import annotations

from kensai.domain.gate_environment_decision import read_current_decision
from kensai.domain.gate_environment_types import Architecture, OverrideKind

from testing.test_gate_suite_checks_support import nfdr


def test_every_environment_and_architecture_token_reads_as_its_member():
    for token, kind in (("macos-guest", OverrideKind.MACOS_GUEST),
                        ("container", OverrideKind.CONTAINER),
                        ("owners-mac", OverrideKind.OWNERS_MAC),
                        ("neither", OverrideKind.NEITHER)):
        entry = nfdr(f"- **QC-1:** x `environment: {token}`.")
        assert read_current_decision(entry).environment is kind
    for token, arch in (("arm64", Architecture.ARM64), ("amd64", Architecture.AMD64)):
        entry = nfdr(f"- **QC-1:** `environment: container`, `image: i`, `tag: 1`, "
                     f"`architecture: {token}`")
        assert read_current_decision(entry).architecture is arch
