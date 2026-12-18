"""Runs each bookkeeping job over the ports it is handed.

`Bookkeeping` holds the seven jobs, one method each. It reaches the machine only through the
three ports it is given, and it builds none of them.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Sequence

from kensai.domain.advisory_rank import published_date_of_record, rank_of_record
from kensai.domain.bookkeeping_shared import (
    MESSAGE_PREFIX,
    BookkeepingRefusal,
    Outcome,
    Reader,
    calendar_date,
    json_text,
    line_ending,
)
from kensai.domain.cargo_audit_reading import parse_cargo_audit
from kensai.domain.exception_record import RecordEntry, parse_record
from kensai.domain.exception_record_text import (
    append_table,
    insert_renewal,
    render_entry,
    render_renewal,
    require_entry_tables,
)
from kensai.domain.exception_window import Window, compute_lapse, read_listed_advisory
from kensai.domain.osv_scan_reading import parse_osv_scan
from kensai.domain.upkeep_register_text import (
    UPKEEP_HEADER_ROW,
    UPKEEP_REGISTER_INTRO,
    UPKEEP_SEPARATOR_ROW,
    place_upkeep_row,
    upkeep_cell,
)
from kensai.domain.uv_audit_reading import parse_audit
from kensai.ports.security_bookkeeping import (
    AdvisoryDataError,
    AdvisoryRecordSource,
    Calendar,
    FileAccessError,
    TextFileStore,
)

__all__ = ["VERDICT_VALUES", "Bookkeeping", "adverse_status_note"]

VERDICT_VALUES = {
    "Security": ("clean", "fixed", "reported", "stopped"),
    "Repair": ("unmerged", "stopped", "merged"),
}
_BARE_VERDICT_LINE = re.compile(r"^(Security|Repair): ([a-z]+)$")


def _require_filled(**options: str) -> None:
    for option, value in options.items():
        if not value.strip():
            raise BookkeepingRefusal(f"--{option} is empty.")


def _require_date(option: str, value: str) -> datetime.date:
    parsed = calendar_date(value)
    if parsed is None:
        raise BookkeepingRefusal(
            f"--{option} {value} is not a real calendar date written YYYY-MM-DD."
        )
    return parsed


def adverse_status_note(count: int) -> str:
    if count == 0:
        return ""
    if count == 1:
        return (
            f"{MESSAGE_PREFIX}the audit reported 1 adverse project status. It is not an "
            "advisory and is not in the list.\n"
        )
    return (
        f"{MESSAGE_PREFIX}the audit reported {count} adverse project statuses. They are not "
        "advisories and are not in the list.\n"
    )


class Bookkeeping:
    """The seven jobs, one method each, over the three ports it is handed."""

    def __init__(
        self, *, files: TextFileStore, advisories: AdvisoryRecordSource, clock: Calendar
    ) -> None:
        self._files = files
        self._advisories = advisories
        self._clock = clock

    def _read_text(self, path: str) -> str | None:
        try:
            return self._files.read_text(path)
        except FileAccessError as error:
            raise BookkeepingRefusal(f"cannot read {path}: {error}") from None

    def _write_text(self, path: str, text: str) -> None:
        try:
            self._files.write_text(path, text)
        except FileAccessError as error:
            raise BookkeepingRefusal(f"cannot write {path}: {error}") from None

    def _read_required(self, path: str) -> str:
        text = self._read_text(path)
        if text is None:
            raise BookkeepingRefusal(f"there is no file at {path}.")
        return text

    def _read_record(self, path: str) -> list[RecordEntry]:
        """The record's entries, shape-checked; a path with no file holds none."""
        text = self._read_text(path)
        return [] if text is None else parse_record(path, text)

    def _fetch_advisory_record(self, advisory: str) -> dict:
        try:
            return self._advisories.fetch(advisory)
        except AdvisoryDataError as error:
            raise BookkeepingRefusal(
                f"cannot read the published data for {advisory}: {error}"
            ) from None

    def normalise(self, stdout_path: str, stderr_path: str, reader: Reader) -> Outcome:
        stdout_text = self._read_required(stdout_path)
        stderr_text = self._read_required(stderr_path)
        if reader is Reader.UV_AUDIT:
            reading = parse_audit(stdout_text, stderr_text)
        elif reader is Reader.OSV_SCANNER:
            reading = parse_osv_scan(stdout_text)
        elif reader is Reader.CARGO_AUDIT:
            reading = parse_cargo_audit(stdout_text)
        else:
            raise ValueError(f"no reader is named {reader!r}")
        records: dict[str, dict] = {}
        listed = []
        for printed in reading.advisories:
            if printed.advisory not in records:
                records[printed.advisory] = self._fetch_advisory_record(printed.advisory)
            record = records[printed.advisory]
            listed.append(
                {
                    "advisory": printed.advisory,
                    "package": printed.package,
                    "version": printed.version,
                    "severity": rank_of_record(printed.advisory, record),
                    "fixed": printed.fixed,
                    "published": published_date_of_record(printed.advisory, record).isoformat(),
                }
            )
        return Outcome(json_text(listed), adverse_status_note(reading.adverse_statuses))

    def read_record(self, record_path: str) -> Outcome:
        entries = self._read_record(record_path)
        return Outcome(json_text([entry.as_json_object() for entry in entries]))

    def lapse_date(
        self, entry_text: str, record_path: str | None, window_values: Sequence[str] | None
    ) -> Outcome:
        try:
            obj = json.loads(entry_text)
        except ValueError:
            raise BookkeepingRefusal("--entry is not a JSON object.") from None
        listed = read_listed_advisory(obj)
        window = Window.parse(window_values)
        entries = [] if record_path is None else self._read_record(record_path)
        renewals = next(
            (entry.renewals for entry in entries if entry.advisory == listed.advisory), ()
        )
        return Outcome(json_text(compute_lapse(listed, renewals, window).as_json_object()))

    def write_entry(
        self, record_path: str, advisory: str, distribution: str, published: str, reason: str
    ) -> Outcome:
        _require_filled(
            record=record_path, advisory=advisory, distribution=distribution,
            published=published, reason=reason,
        )
        published_on = _require_date("published", published)
        old = self._read_text(record_path)
        entries = [] if old is None else parse_record(record_path, old)
        if any(entry.advisory == advisory for entry in entries):
            raise BookkeepingRefusal(f"{record_path} already holds an entry for {advisory}.")
        require_entry_tables(record_path, old or "", entries)
        newline = line_ending(old or "")
        table = render_entry(newline, advisory, distribution, published_on.isoformat(), reason)
        self._write_text(record_path, append_table(old or "", table, newline))
        created = f"record created: {record_path}\n" if old is None else ""
        return Outcome(f"{created}entry written: {advisory}\n")

    def write_renewal(self, record_path: str, advisory: str, on: str, reason: str) -> Outcome:
        _require_filled(record=record_path, advisory=advisory, on=on, reason=reason)
        renewed_on = _require_date("on", on)
        old = self._read_text(record_path)
        if old is None:
            raise BookkeepingRefusal(
                f"there is no record at {record_path}, so it holds no entry for {advisory}."
            )
        entries = parse_record(record_path, old)
        if not any(entry.advisory == advisory for entry in entries):
            raise BookkeepingRefusal(f"{record_path} holds no entry for {advisory}.")
        newline = line_ending(old)
        table = render_renewal(newline, renewed_on.isoformat(), reason)
        self._write_text(
            record_path, insert_renewal(record_path, old, entries, advisory, table, newline)
        )
        return Outcome(f"renewal written: {advisory} on {renewed_on.isoformat()}\n")

    def _read_advisory_list(self, list_path: str) -> list[dict]:
        """`normalise`'s saved output, checked to be a list of objects naming an advisory."""
        text = self._read_required(list_path)
        refusal = BookkeepingRefusal(
            f"{list_path} does not hold a JSON list in the shape normalise prints."
        )
        try:
            listing = json.loads(text)
        except ValueError:
            raise refusal from None
        if not isinstance(listing, list) or not all(
            isinstance(item, dict) and "advisory" in item for item in listing
        ):
            raise refusal
        return listing

    def find_lapsed(
        self,
        record_path: str,
        list_path: str,
        window_values: Sequence[str] | None,
        date_text: str | None,
    ) -> Outcome:
        window = Window.parse(window_values)
        deciding_date = (
            self._clock.today() if date_text is None else _require_date("date", date_text)
        )
        listing = self._read_advisory_list(list_path)
        entries = self._read_record(record_path)
        # Objects sharing an id carry the same severity and date, so the first one answers.
        first_with_id: dict[str, dict] = {}
        for obj in listing:
            first_with_id.setdefault(str(obj["advisory"]), obj)
        groups: dict[str, list[dict]] = {"lapsed": [], "holding": [], "unreported": []}
        for entry in entries:
            obj = first_with_id.get(entry.advisory)
            item = {"advisory": entry.advisory, "distribution": entry.distribution}
            if obj is None:
                groups["unreported"].append(item)
                continue
            lapse = compute_lapse(read_listed_advisory(obj), entry.renewals, window)
            item["lapses"] = lapse.lapses.isoformat()
            groups["lapsed" if lapse.lapses <= deciding_date else "holding"].append(item)
        return Outcome(json_text(groups))

    def write_upkeep(
        self, register_path: str, cells: dict[str, str]
    ) -> Outcome:
        for option, value in cells.items():
            if not value.strip():
                raise BookkeepingRefusal(f"--{option} is empty.")
            if "\n" in value or "\r" in value:
                raise BookkeepingRefusal(
                    f"--{option} holds a line break, and a cell of the register must sit on one "
                    "line."
                )
        _require_filled(register=register_path)
        rule = cells["rule"]
        row = "| " + " | ".join(upkeep_cell(value) for value in cells.values()) + " |"
        old = self._read_text(register_path)
        if old is None:
            text = UPKEEP_REGISTER_INTRO + f"{UPKEEP_HEADER_ROW}\n{UPKEEP_SEPARATOR_ROW}\n{row}\n"
            self._write_text(register_path, text)
            return Outcome(f"register created: {register_path}\nrow written: {rule}\n")
        text, word = place_upkeep_row(register_path, old, row, upkeep_cell(rule).strip())
        self._write_text(register_path, text)
        return Outcome(f"row {word}: {rule}\n")

    def check_verdict(self, report_path: str) -> Outcome:
        lines = self._read_required(report_path).splitlines()
        if not lines or not lines[0].startswith("# "):
            raise BookkeepingRefusal(
                f'{report_path} has no title: its first line does not begin "# ".'
            )
        verdict = next((line for line in lines[1:] if line.strip()), None)
        if verdict is None:
            raise BookkeepingRefusal(
                f"{report_path} has no verdict line: nothing but blank lines follows the title."
            )
        match = _BARE_VERDICT_LINE.match(verdict)
        if match is None:
            raise BookkeepingRefusal(
                f'{report_path}: the verdict line "{verdict}" is not bare. A verdict line reads '
                'exactly "Security: <value>" or "Repair: <value>", with nothing before or after it.'
            )
        kind, value = match.groups()
        allowed = VERDICT_VALUES[kind]
        if value not in allowed:
            names = ", ".join(allowed[:-1]) + " or " + allowed[-1]
            raise BookkeepingRefusal(
                f'{report_path}: "{value}" is not a {kind} verdict. A {kind} verdict is {names}.'
            )
        return Outcome(verdict + "\n")
