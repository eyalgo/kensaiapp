"""Layer 2: the bookkeeping tool's real ports.

Each port has one contract suite, a plain base class that pytest does not collect, and two
`Test...` subclasses that run it, one on the fake and one on the real port. The tests after
the suites hand the tool a real port over files in `tmp_path`.
"""

from __future__ import annotations

import datetime
import http.server
import io
import json
import threading
import tomllib
from pathlib import Path

import pytest

import security_bookkeeping as sb
import security_bookkeeping_test_support as support
from security_bookkeeping_test_support import TODAY

# ---------------------------------------------------------------------------------------------
# The ports and their contract suites (layer 2)
# ---------------------------------------------------------------------------------------------


class FilesContract:
    """What every `Files` does, real or fake. `make` returns a `(files, root)` pair."""

    def make(self, tmp_path: Path):
        raise NotImplementedError

    def test_files_a_missing_path_reads_none(self, tmp_path):
        files, root = self.make(tmp_path)
        assert files.read_text(str(root / "nothing.txt")) is None

    def test_files_written_text_reads_back_exactly_crlf_included(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "a.txt")
        files.write_text(path, "one\r\ntwo\nthree — ünï\r\n")
        assert files.read_text(path) == "one\r\ntwo\nthree — ünï\r\n"

    def test_files_a_write_replaces_the_whole_file(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "a.txt")
        files.write_text(path, "first text that is long")
        files.write_text(path, "second")
        assert files.read_text(path) == "second"

    def test_files_a_write_makes_a_missing_parent_folder(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "deep" / "er" / "a.txt")
        files.write_text(path, "x")
        assert files.read_text(path) == "x"

    def make_unreadable(self, files, path: str) -> None:
        """Leave `path` holding something the port cannot read as UTF-8 text."""
        raise NotImplementedError

    def make_unwritable(self, files, path: str) -> None:
        """Leave `path` somewhere the port cannot write."""
        raise NotImplementedError

    def test_files_an_unreadable_path_raises_the_port_error(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "unreadable.txt")
        self.make_unreadable(files, path)
        with pytest.raises(sb.FileAccessError):
            files.read_text(path)

    def test_files_a_write_that_cannot_land_raises_the_port_error(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "blocked" / "a.txt")
        self.make_unwritable(files, path)
        with pytest.raises(sb.FileAccessError):
            files.write_text(path, "x")


class TestFakeFiles(FilesContract):
    def make(self, tmp_path):
        return support.FakeFiles(), tmp_path

    def make_unreadable(self, files, path):
        files.fail_read(path, "'utf-8' codec can't decode byte 0xff in position 0")

    def make_unwritable(self, files, path):
        files.fail_write(path, "[Errno 20] Not a directory")


class TestRealFiles(FilesContract):
    def make(self, tmp_path):
        return sb.Files(), tmp_path

    def make_unreadable(self, files, path):
        Path(path).write_bytes(b"\xff\xfe not UTF-8")

    def make_unwritable(self, files, path):
        # A regular file where the parent folder should be: no folder can be made there.
        Path(path).parent.write_text("in the way", encoding="utf-8")

    def test_files_the_real_write_leaves_no_temporary_file_behind(self, tmp_path):
        files, root = self.make(tmp_path)
        files.write_text(str(root / "only.txt"), "x")
        assert [p.name for p in root.iterdir()] == ["only.txt"]

    def test_files_a_folder_read_as_a_file_raises_the_port_error(self, tmp_path):
        files, root = self.make(tmp_path)
        (root / "a-folder").mkdir()
        with pytest.raises(sb.FileAccessError):
            files.read_text(str(root / "a-folder"))

    def test_files_a_failed_real_write_leaves_what_was_in_the_way_unchanged(self, tmp_path):
        files, root = self.make(tmp_path)
        path = str(root / "blocked" / "a.txt")
        self.make_unwritable(files, path)
        with pytest.raises(sb.FileAccessError):
            files.write_text(path, "x")
        assert (root / "blocked").read_text(encoding="utf-8") == "in the way"
        assert sorted(p.name for p in root.iterdir()) == ["blocked"]


class AdvisoriesContract:
    """What every `Advisories` does. `make` returns `(advisories, serve)`; `serve(id, body)`
    seeds what the service holds for an id, `body` being the raw text it would send."""

    def make(self):
        raise NotImplementedError

    def test_advisories_a_served_record_comes_back_as_its_object(self):
        advisories, serve, stop = self.make()
        try:
            serve("GHSA-aaaa", json.dumps({"published": "2026-01-02T03:04:05Z", "id": "x"}))
            assert advisories.fetch("GHSA-aaaa") == {
                "published": "2026-01-02T03:04:05Z",
                "id": "x",
            }
        finally:
            stop()

    def test_advisories_a_404_a_non_json_body_and_a_json_array_each_raise_the_port_error(self):
        advisories, serve, stop = self.make()
        try:
            serve("NOT-JSON", "this is not json")
            serve("AN-ARRAY", "[1, 2]")
            for advisory_id in ("MISSING", "NOT-JSON", "AN-ARRAY"):
                with pytest.raises(sb.AdvisoryDataError):
                    advisories.fetch(advisory_id)
        finally:
            stop()


class TestFakeAdvisories(AdvisoriesContract):
    def make(self):
        fake = support.FakeAdvisories()
        return fake, fake.serve, lambda: None


class TestRealAdvisories(AdvisoriesContract):
    def make(self):
        held: dict[str, str] = {}
        # Ids whose reply promises more bytes than it sends, then closes.
        self.cut_short: set[str] = set()
        cut_short = self.cut_short

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                advisory_id = self.path.rsplit("/", 1)[-1]
                if advisory_id not in held:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = held[advisory_id].encode()
                promised = len(body) + 50 if advisory_id in cut_short else len(body)
                self.send_response(200)
                self.send_header("Content-Length", str(promised))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join()

        base = f"http://127.0.0.1:{server.server_address[1]}/v1/vulns/"
        return sb.Advisories(base), held.__setitem__, stop

    def test_advisories_a_reply_cut_short_raises_the_port_error(self):
        advisories, serve, stop = self.make()
        try:
            serve("CUT-SHORT", json.dumps({"published": "2026-01-02T03:04:05Z"}))
            self.cut_short.add("CUT-SHORT")
            with pytest.raises(sb.AdvisoryDataError):
                advisories.fetch("CUT-SHORT")
        finally:
            stop()


class ClockContract:
    def make(self):
        raise NotImplementedError

    def test_clock_today_is_a_date_and_not_a_datetime(self):
        today = self.make().today()
        assert type(today) is datetime.date


class TestFakeClock(ClockContract):
    def make(self):
        return support.FakeClock(datetime.date(2026, 11, 10))


class TestRealClock(ClockContract):
    def make(self):
        return sb.Clock()


# ---------------------------------------------------------------------------------------------
# The tool over a real port
# ---------------------------------------------------------------------------------------------


def test_entry_then_renewal_into_a_record_on_disk_keep_the_measured_shape(tmp_path):
    record = str(tmp_path / "checks" / "deps" / "advisory_exceptions.toml")
    bookkeeping = sb.Bookkeeping(
        files=sb.Files(), advisories=support.FakeAdvisories(), clock=support.FakeClock(TODAY)
    )

    def call(*argv):
        out, err = io.StringIO(), io.StringIO()
        assert sb.run(argv, bookkeeping=bookkeeping, stdout=out, stderr=err) == 0, err.getvalue()
        return out.getvalue()

    call("write-record", "entry", "--record", record, "--advisory", "GHSA-1", "--distribution",
         "jinja2", "--published", "2026-10-01", "--reason", "not reached")
    call("write-record", "renewal", "--record", record, "--advisory", "GHSA-1", "--on",
         "2026-10-20", "--reason", "still not reached")
    with open(record, "rb") as handle:
        document = tomllib.load(handle)
    (entry,) = document["exception"]
    assert sorted(entry) == ["advisory", "distribution", "published", "reason", "renewal"]
    (renewal,) = entry["renewal"]
    assert sorted(renewal) == ["on", "reason"]
    assert not [line for line in Path(record).read_text().splitlines() if line.startswith("window")]


def test_a_record_on_disk_that_is_not_utf8_is_refused(tmp_path):
    # CP-1152: a file that is not valid TOML is refused; TOML is UTF-8, and a refusal is a
    # message on standard error, never a traceback (CP-1142).
    record = tmp_path / "advisory_exceptions.toml"
    record.write_bytes(b"\xff\xfe[[exception]]\n")
    bookkeeping = sb.Bookkeeping(
        files=sb.Files(), advisories=support.FakeAdvisories(), clock=support.FakeClock(TODAY)
    )
    out, err = io.StringIO(), io.StringIO()
    code = sb.run(["read-record", "--record", str(record)], bookkeeping=bookkeeping, stdout=out,
                  stderr=err)
    assert (code, out.getvalue()) == (1, "")
    assert err.getvalue().startswith(f"security_bookkeeping: cannot read {record}: ")
    assert err.getvalue().count("\n") == 1


def test_main_runs_a_job_through_the_real_ports(tmp_path, capsys):
    report = tmp_path / "report.md"
    report.write_text("# Security report\n\nRepair: merged\n\nThe rest.\n", encoding="utf-8")
    assert sb.main(["check-verdict", "--report", str(report)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Repair: merged\n"
    assert captured.err == ""


def test_main_turns_a_refusal_into_status_1_on_the_real_streams(tmp_path, capsys):
    missing = tmp_path / "nothing.md"
    assert sb.main(["check-verdict", "--report", str(missing)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"security_bookkeeping: there is no file at {missing}.\n"
