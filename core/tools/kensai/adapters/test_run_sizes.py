"""The run-size adapters: the local run files against a fake that holds the same contract."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

import telemetry_gateway
from kensai.adapters.run_sizes import GatewayClaudeUsage, LocalRunFiles
from kensai.domain.run_sizes.effects import RecordError, RunFiles
from kensai.domain.run_sizes.model import Cost, CostGap, RunRecord


def a_record(run_id="r1", project="p"):
    return RunRecord(run_id, None, project, None, "s", "claude", None, None, None, (), 0, 0,
                     Cost((), None))


class FakeRunFiles(RunFiles):
    """Holds logs and records in memory, with the behaviour `LocalRunFiles` has."""

    def __init__(self):
        self.logs: dict[Path, str] = {}
        self.stored: dict[Path, RunRecord] = {}

    def chain_logs(self, folder):
        return tuple(sorted(path for path in self.logs if path.parent == folder
                            and path.suffix == ".log"))

    def lines(self, path):
        return iter(self.logs[path].splitlines()) if path in self.logs else None

    def write_record(self, folder, record):
        path = folder / f"{record.run_id}.json"
        self.stored[path] = record
        return path

    def records(self, folder):
        return tuple(record for path, record in sorted(self.stored.items())
                     if path.parent == folder)


class RunFilesContract:
    """Not collected: each subclass says how to make the files and how to put a log in them."""

    def make(self, tmp_path) -> RunFiles:
        raise NotImplementedError

    def put_log(self, files, path: Path, text: str) -> None:
        raise NotImplementedError

    def test_a_written_record_reads_back(self, tmp_path):
        files = self.make(tmp_path)
        files.write_record(tmp_path / "records", a_record())
        assert files.records(tmp_path / "records") == (a_record(),)

    def test_writing_again_replaces(self, tmp_path):
        files = self.make(tmp_path)
        files.write_record(tmp_path / "records", a_record(project="old"))
        files.write_record(tmp_path / "records", a_record(project="new"))
        assert files.records(tmp_path / "records") == (a_record(project="new"),)

    def test_chain_logs_are_every_log_in_order(self, tmp_path):
        files = self.make(tmp_path)
        for name in ("b.log", "a.log", "notes.txt"):
            self.put_log(files, tmp_path / name, "x\n")
        assert files.chain_logs(tmp_path) == (tmp_path / "a.log", tmp_path / "b.log")

    def test_an_absent_log_has_no_lines(self, tmp_path):
        files = self.make(tmp_path)
        assert files.lines(tmp_path / "missing.jsonl") is None
        self.put_log(files, tmp_path / "x.log", "one\ntwo\n")
        assert list(files.lines(tmp_path / "x.log")) == ["one", "two"]


class TestLocalRunFiles(RunFilesContract):
    def make(self, tmp_path):
        return LocalRunFiles()

    def put_log(self, files, path, text):
        path.write_text(text)

    def test_an_unwritable_folder_is_a_record_error(self, tmp_path):
        blocker = tmp_path / "blocker"
        blocker.write_text("a file, not a folder")
        with pytest.raises(RecordError) as caught:
            LocalRunFiles().write_record(blocker / "records", a_record())
        assert caught.value.path.name == "r1.json"

    def test_an_unreadable_record_is_a_record_error(self, tmp_path):
        (tmp_path / "bad.json").write_text("{not json")
        with pytest.raises(RecordError) as caught:
            LocalRunFiles().records(tmp_path)
        assert caught.value.path == tmp_path / "bad.json"


class TestFakeRunFiles(RunFilesContract):
    def make(self, tmp_path):
        return FakeRunFiles()

    def put_log(self, files, path, text):
        files.logs[path] = text


def usage_gateway(spend, peak):
    telemetry = create_autospec(telemetry_gateway.Telemetry, spec_set=True, instance=True)
    telemetry.read_usage.return_value = iter(["a response"] if spend else [])
    telemetry.spend_by_model.return_value = spend
    telemetry.peak_context.return_value = peak
    return telemetry


def test_gateway_usage_gives_classes_and_peak():
    spend = {"claude-m": telemetry_gateway.Spend(10, 20, 30, 40, 50, 6)}
    telemetry = usage_gateway(spend, 99)
    cost = GatewayClaudeUsage(telemetry, "files").cost(Path("/run.jsonl"))
    assert cost.classes == (("claude-m", "input", 10), ("claude-m", "output", 20),
                            ("claude-m", "thinking", 6), ("claude-m", "cache_read", 30),
                            ("claude-m", "cache_write_1h", 40), ("claude-m", "cache_write_5m", 50))
    assert (cost.peak_context, cost.gap) == (99, None)
    telemetry.read_usage.assert_called_once_with(Path("/run.jsonl"), "files")
    telemetry.peak_context.assert_called_once_with(Path("/run.jsonl"), "files")


def test_thinking_is_left_out_when_no_record_said_anything_about_it():
    spend = {"m": telemetry_gateway.Spend(1, 2, 3, 4, 5, None)}
    cost = GatewayClaudeUsage(usage_gateway(spend, 7), "files").cost(Path("/r"))
    assert [name for _, name, _ in cost.classes] == [
        "input", "output", "cache_read", "cache_write_1h", "cache_write_5m"]


def test_no_gateway_is_the_package_gap():
    cost = GatewayClaudeUsage(None, None).cost(Path("/run.jsonl"))
    assert cost == Cost((), None, CostGap.NO_PACKAGE)


def test_no_usage_is_the_usage_gap():
    cost = GatewayClaudeUsage(usage_gateway({}, None), "files").cost(Path("/run.jsonl"))
    assert cost == Cost((), None, CostGap.NO_USAGE)
