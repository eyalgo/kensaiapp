"""The real bodies of the security bookkeeping's three ports.

`Files`, `Advisories` and `Clock` each subclass their port and touch the machine: the disk, the
advisory data service and the local calendar. Only the composition root builds them.
"""

from __future__ import annotations

import datetime
import http.client
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from kensai.ports.security_bookkeeping import (
    AdvisoryDataError,
    AdvisoryRecordSource,
    Calendar,
    FileAccessError,
    TextFileStore,
)

__all__ = ["ADVISORY_REQUEST_TIMEOUT_SECONDS", "Advisories", "Clock", "Files"]

ADVISORY_REQUEST_TIMEOUT_SECONDS = 20


class Files(TextFileStore):
    """Reads and writes whole files as UTF-8 text with no newline translation."""

    def read_text(self, path: str) -> str | None:
        """The text at `path`, or None when the path has no file."""
        try:
            with open(path, encoding="utf-8", newline="") as handle:
                return handle.read()
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as error:
            raise FileAccessError(str(error)) from None

    def write_text(self, path: str, text: str) -> None:
        """Replace the file at `path` with `text` atomically, making the parent folder."""
        target = Path(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix=".bookkeeping-")
        except OSError as error:
            raise FileAccessError(str(error)) from None
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            os.replace(temporary, target)
        except OSError as error:
            Path(temporary).unlink(missing_ok=True)
            raise FileAccessError(str(error)) from None
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise


class Advisories(AdvisoryRecordSource):
    """Fetches one advisory's published record from the service at `base_url`."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def fetch(self, advisory_id: str) -> dict:
        """The record the service publishes for `advisory_id`, as its JSON object."""
        url = self._base_url + urllib.parse.quote(advisory_id, safe="")
        try:
            with urllib.request.urlopen(url, timeout=ADVISORY_REQUEST_TIMEOUT_SECONDS) as reply:
                body = reply.read()
            record = json.loads(body)
        except urllib.error.HTTPError as error:
            raise AdvisoryDataError(str(error)) from None
        except urllib.error.URLError as error:
            raise AdvisoryDataError(str(error.reason)) from None
        except (TimeoutError, OSError) as error:
            raise AdvisoryDataError(str(error) or "timed out") from None
        except http.client.HTTPException as error:
            # A reply cut short or malformed is not an OSError, and is still no readable record.
            raise AdvisoryDataError(repr(error)) from None
        except ValueError as error:
            raise AdvisoryDataError(f"the body is not JSON: {error}") from None
        if not isinstance(record, dict):
            raise AdvisoryDataError("the body is not a JSON object")
        return record


class Clock(Calendar):
    """Today's date on the machine's local calendar."""

    def today(self) -> datetime.date:
        return datetime.date.today()
