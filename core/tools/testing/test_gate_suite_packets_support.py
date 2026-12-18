"""Gate fixtures: test_gate_suite_packets_support."""

from __future__ import annotations

from pathlib import Path

from testing.test_gate_suite_findings_support import (
    PACKET_DIR,
)


_SHIPPED_PACKETS = Path(__file__).resolve().parents[2] / PACKET_DIR
