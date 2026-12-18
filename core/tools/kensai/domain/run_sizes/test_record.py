"""One run's record, and every run's, composed from checked mocks of its three collaborators."""
import json
from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.code_quality.model import Population
from kensai.domain.run_sizes.effects import ClaudeUsage, RecordError, RunFiles
from kensai.domain.run_sizes.model import Access, Cost, CostGap, NotSized
from kensai.domain.run_sizes.record import NotRecorded, Recorder
from kensai.domain.run_sizes.sizing import Roots
from kensai.ports.git import Git, GitError, TreeEntry

LOGS = Path("/inst/system/logs")
CHAIN = LOGS / "chain-change-p.log"
RUN_LOG = LOGS / "claude-x-1.jsonl"
CODEX_LOG = LOGS / "codex-x-2.jsonl"
CONFIG = json.dumps({"language_roots": {"Python": ["."]}, "exclusions": [],
                     "production_patterns": ["*"], "test_patterns": ["tests/**"],
                     "tools_manifest": "t.json"}).encode()


def block(run_id, log_path, provider="claude", key="k"):
    lines = ["Skill:     s", f"Argument:  <key> {key}", "Argument:  <project> p",
             "Product:   /inst/.claude",
             f"          Telemetry:    kensai.run_id={run_id},kensai.provider={provider},"
             "kensai.model=m,kensai.walk_id=w → http://x"]
    if log_path:
        lines.append(json.dumps({"log_path": str(log_path), "provider": provider}))
    return "\n".join(lines)


def read_line(path):
    return json.dumps({"type": "assistant", "written_at": "2026-12-09T10:00:00+00:00",
                       "message": {"content": [{"type": "tool_use", "name": "Read",
                                                "input": {"file_path": path}}]}})


def codex_line(method, params, at):
    return json.dumps({"type": "kensai.codex.notification",
                       "event": {"method": method, "params": params, "emittedAtMs": at}})


def recorder(logs: dict[Path, str], usage=Cost((("m", "input", 5),), 9), main_log=None):
    files = create_autospec(RunFiles, instance=True, spec_set=True)
    files.chain_logs.return_value = tuple(path for path in logs if path.suffix == ".log")
    files.lines.side_effect = lambda path: iter(logs[path].splitlines()) if path in logs else None
    files.write_record.side_effect = lambda folder, record: folder / f"{record.run_id}.json"
    git = create_autospec(Git, instance=True, spec_set=True)
    git.log.return_value = ["c1||2026-12-09T09:00:00+00:00|one"]
    if main_log is not None:
        git.log.side_effect = main_log
    git.tree_listing.return_value = {"code-quality.json": TreeEntry("100644", "cfg"),
                                     "core/a.py": TreeEntry("100644", "src")}
    git.blob_bytes.side_effect = lambda repo, oid: CONFIG if oid == "cfg" else b"x\ny\nz\n"
    claude = create_autospec(ClaudeUsage, instance=True, spec_set=True)
    claude.cost.return_value = usage
    made = Recorder(files=files, git=git, claude_usage=claude,
                    roots=Roots(Path("/inst"), Path("/pins")), records_folder=Path("/rec"))
    return made, files, claude


def test_a_claude_run_is_recorded_with_files_and_cost():
    made, files, claude = recorder({CHAIN: block("r1", RUN_LOG),
                                    RUN_LOG: read_line("/inst/core/a.py")})
    record = made.record_run(RUN_LOG)
    assert (record.run_id, record.walk_id, record.project, record.key, record.provider) == (
        "r1", "w", "p", "k", "claude")
    assert [(f.path, f.access, f.population, f.lines) for f in record.files] == [
        ("core/a.py", Access.READ, Population.PRODUCTION, 3)]
    assert record.cost == Cost((("m", "input", 5),), 9)
    assert record.began == "2026-12-09T10:00:00+00:00"
    claude.cost.assert_called_once_with(RUN_LOG)
    files.write_record.assert_called_once_with(Path("/rec"), record)


def test_a_codex_run_takes_its_cost_from_its_log():
    usage = {"tokenUsage": {"total": {"inputTokens": 7}, "last": {"inputTokens": 7}}}
    logs = {CHAIN: block("r2", CODEX_LOG, provider="codex"),
            CODEX_LOG: codex_line("thread/tokenUsage/updated", usage, 1_793_646_836_900)}
    made, _, claude = recorder(logs)
    record = made.record_run(CODEX_LOG)
    assert record.cost.classes == (("m", "input", 7),) and record.cost.peak_context == 7
    claude.cost.assert_not_called()


def test_a_run_no_chain_log_names_gets_no_record():
    made, files, _ = recorder({CHAIN: block("r1", RUN_LOG), RUN_LOG: ""})
    assert made.record_run(LOGS / "claude-other.jsonl") is None
    files.write_record.assert_not_called()


def test_an_absent_run_log_is_recorded_as_a_gap():
    made, files, claude = recorder({CHAIN: block("r1", RUN_LOG)})
    record = made.record_run(RUN_LOG)
    assert record.files == () and record.cost == Cost((), None, CostGap.NO_RUN_LOG)
    claude.cost.assert_not_called()
    files.write_record.assert_called_once()


def test_record_all_counts_recorded_and_not_recorded_by_reason():
    unwritable = LOGS / "claude-bad.jsonl"
    logs = {CHAIN: "\n".join([block("r1", RUN_LOG), block("r3", None), block("r4", None),
                              block("r5", unwritable), block(None, RUN_LOG).replace(
                                  "kensai.run_id=None,", "")]),
            RUN_LOG: read_line("/inst/core/a.py"), unwritable: ""}
    made, files, _ = recorder(logs)
    files.write_record.side_effect = lambda folder, record: (
        (_ for _ in ()).throw(RecordError(folder / "x.json", "disk full"))
        if record.run_id == "r5" else folder / f"{record.run_id}.json")
    summary = made.record_all(LOGS)
    assert (summary.named, summary.recorded) == (5, 1)
    assert dict(summary.not_recorded) == {NotRecorded.NO_RUN_LOG: 2, NotRecorded.NO_RUN_ID: 1,
                                          NotRecorded.NOT_WRITTEN: 1}


def test_a_record_is_written_again_identically():
    logs = {CHAIN: block("r1", RUN_LOG), RUN_LOG: read_line("/inst/core/a.py")}
    made, files, _ = recorder(logs)
    made.record_all(LOGS)
    made.record_all(LOGS)
    first, second = (call.args[1] for call in files.write_record.call_args_list)
    assert first == second


def test_a_file_in_no_revision_stays_in_the_record_unsized():
    made, files, _ = recorder({CHAIN: block("r1", RUN_LOG), RUN_LOG: read_line("/inst/core/a.py")},
                              main_log=GitError(128, "no main"))
    record = made.record_run(RUN_LOG)
    assert record.files[0].not_sized is NotSized.NO_REVISION
