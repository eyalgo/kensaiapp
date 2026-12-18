"""Gateway regression contracts, separated by test layer."""
from __future__ import annotations
import ast
import importlib.abc
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec
import pytest
import telemetry_gateway as gateway
from testing.telemetry_gateway_support import (
    PACKAGE, TOOLS_DIR, CONTEXT_LINE, FakeBackend, block_package, SUBPROCESS_BLOCKER,
    package_run, package_spend, REPO, HOOK, GATEWAY_PATH, SIX_OLD_MODULES, CALLERS,
    HarnessError, Outcome, start, Blocked, run_blocked, make_venv,
    write_usage_transcript, OWN_PREFIX, HOOK_STDIN,
)

@pytest.fixture
def backend():
    return FakeBackend()

@pytest.fixture
def telemetry(backend):
    return gateway.build_telemetry(backend)

def test_gateway_preserves_listing_and_spend_values(backend, telemetry):
    backend.parsed_runs = SimpleNamespace(
        runs=(
            package_run("s-b", name="second", cwd="/w/b", state="done", started_at=20),
            package_run("s-a"),
        ),
        interactive_excluded=3,
        dropped_no_session=2,
        total_seen=7,
        listed=2,
    )
    listing = telemetry.parse_runs("[]")
    assert [run.session_id for run in listing.runs] == ["s-b", "s-a"]
    assert (listing.runs[0].name, listing.runs[0].cwd) == ("second", "/w/b")
    assert (listing.runs[0].state, listing.runs[0].started_at) == ("done", 20)
    assert (listing.runs[1].name, listing.runs[1].cwd) == (None, None)
    assert (listing.runs[1].state, listing.runs[1].started_at) == (None, None)
    assert (listing.interactive_excluded, listing.dropped_no_session) == (3, 2)
    assert listing.total_seen == 7

    backend.parsed_runs = SimpleNamespace(
        runs=(), interactive_excluded=0, dropped_no_session=0, total_seen=0, listed=0
    )
    assert telemetry.parse_runs("[]").runs == ()

    backend.spend = {
        "model-z": package_spend(1, 2, 3, 4, 5, thinking=6),
        "model-a": package_spend(thinking=None),
        "model-m": package_spend(thinking=0),
    }
    spent = telemetry.spend_by_model(iter([]))
    assert list(spent) == ["model-z", "model-a", "model-m"]
    assert (spent["model-z"].input, spent["model-z"].output) == (1, 2)
    assert (spent["model-z"].cache_read, spent["model-z"].cache_write_1h) == (3, 4)
    assert (spent["model-z"].cache_write_5m, spent["model-z"].thinking) == (5, 6)
    assert spent["model-a"].thinking is None
    assert spent["model-m"].thinking == 0


def test_gateway_delegates_each_operation_with_its_arguments(backend, telemetry):
    projects_root = Path("/projects")
    path = Path("/projects/p/s.jsonl")
    backend.parsed_runs = SimpleNamespace(
        runs=(), interactive_excluded=0, dropped_no_session=0, total_seen=0, listed=0
    )

    telemetry.parse_runs("[{}]")
    assert telemetry.find_transcript("s-1", projects_root, telemetry.files) is None
    backend.transcript = path
    assert telemetry.find_transcript("s-1", projects_root, telemetry.files) == path
    assert telemetry.files.read_lines(path) is None  # an absent file stays absent
    assert telemetry.current_context(path, telemetry.files) is None
    backend.context = 5000
    assert telemetry.current_context(path, telemetry.files) == 5000
    backend.span = 12.5
    assert telemetry.span_seconds(iter([("u", "m", "t")])) == 12.5
    backend.spend = {}
    telemetry.spend_by_model(iter([("u", "m", "t")]))
    list(telemetry.read_usage(path, telemetry.files))

    assert backend.calls == [
        ("Files",),
        ("Processes",),
        ("runs_from", "[{}]"),
        ("transcript_for", "s-1", projects_root, backend.file_port),
        ("transcript_for", "s-1", projects_root, backend.file_port),
        ("current_context", path, backend.file_port),
        ("current_context", path, backend.file_port),
        ("span_seconds", [("u", "m", "t")]),
        ("spend_by_model", [("u", "m", "t")]),
        ("usage_records", path, backend.file_port),
    ]

    empty = telemetry.parse_logs([])
    assert (empty.records, empty.skipped) == ((), 0)
    backend.parsed_logs = SimpleNamespace(records=("a", "b"), skipped=4)
    read = telemetry.parse_logs(["x", "y"])
    assert (read.records, read.skipped) == (("a", "b"), 4)
    assert ("read_log_lines", ["x", "y"]) in backend.calls


def test_usage_iteration_does_not_drop_or_replay_records(backend, telemetry):
    backend.records = [({"input_tokens": n}, "m", f"t{n}") for n in range(4)]
    path = Path("/projects/p/s.jsonl")
    stream = telemetry.read_usage(path, telemetry.files)
    first = next(stream)
    rest = list(stream)
    assert [first, *rest] == backend.records
    assert list(stream) == []  # exhausted: nothing replayed

    stream = telemetry.read_usage(path, telemetry.files)
    backend.spend = {"m": package_spend(input=4)}
    spent = telemetry.spend_by_model(stream)
    assert backend.calls[-1] == ("spend_by_model", backend.records)
    assert list(stream) == []  # the one pass was the gateway's hand-over
    assert type(spent["m"]).__module__ == gateway.__name__  # no package class leaks out


def test_peak_context_is_the_largest_response(backend, telemetry):
    def response(total_input, cache_read, cache_creation, output):
        return ({"input_tokens": total_input, "cache_read_input_tokens": cache_read,
                 "cache_creation_input_tokens": cache_creation, "output_tokens": output},
                "model", "2026-12-09T10:00:00Z")

    backend.records = [response(10, 100, 5, 999), response(20, 300, 7, 1), response(1, 50, None, 1)]
    peak = telemetry.peak_context(Path("/run.jsonl"), "files")
    assert peak == 327
    assert ("usage_records", Path("/run.jsonl"), "files") in backend.calls


def test_peak_context_is_none_without_usage(backend, telemetry):
    backend.records = []
    assert telemetry.peak_context(Path("/run.jsonl"), "files") is None


def test_attribute_lookup_prefers_record_then_resource(backend, telemetry):
    record = object()
    backend.attribute = "from-record"
    assert telemetry.attribute_value(record, "kensai.model") == "from-record"
    backend.attribute = "from-resource"
    assert telemetry.attribute_value(record, "kensai.model") == "from-resource"
    backend.attribute = None
    assert telemetry.attribute_value(record, "kensai.absent") is None
    lookups = [call for call in backend.calls if call[0] == "_attr"]
    assert lookups == [
        ("_attr", record, "kensai.model"),
        ("_attr", record, "kensai.model"),
        ("_attr", record, "kensai.absent"),
    ]
    assert all(call[1] is record for call in lookups)  # the record stays opaque


@pytest.mark.parametrize("reader", list(gateway.ReaderName))
def test_dependency_messages_are_exact_for_every_reader(reader):
    message = gateway.dependency_message(reader)
    assert message == (
        f"{reader.value}: needs the ka_telemetry package, which this Python cannot import"
    )
    assert not message.endswith("\n")
    assert gateway.CONTEXT_UNAVAILABLE == CONTEXT_LINE
    assert [member.value for member in gateway.ReaderName] == [
        "chain_usage", "run_provenance", "measure",
    ]


"""Codex measurements cross the facade without reinterpretation."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
import telemetry_gateway as gateway


def codex_reader(size):
    gauge = create_autospec(gateway._Gauge, spec_set=True, instance=True)
    gauge.read_context.return_value = SimpleNamespace(context_size=size)
    files = object()
    telemetry = gateway.Telemetry(
        backend=gateway.Backend(runs=None, gauge=gauge, logs=None),
        files=files, processes=object(),
    )
    return telemetry, gauge, files


def test_codex_context_uses_explicit_format_once():
    telemetry, gauge, files = codex_reader(1001)
    path = Path("/transcript.jsonl")
    assert telemetry.codex_context(path, files) == 1001
    gauge.read_context.assert_called_once_with(path, files, transcript_format="codex")
    gauge.current_context.assert_not_called()


@pytest.mark.parametrize("size", [1001, 999, 0, None])
def test_codex_context_preserves_measurement(size):
    telemetry, gauge, files = codex_reader(size)
    assert telemetry.codex_context(Path("/transcript.jsonl"), files) == size


def test_codex_context_propagates_read_failure():
    telemetry, gauge, files = codex_reader(None)
    error = OSError("read failed")
    gauge.read_context.side_effect = error
    with pytest.raises(OSError) as raised:
        telemetry.codex_context(Path("/transcript.jsonl"), files)
    assert raised.value is error
