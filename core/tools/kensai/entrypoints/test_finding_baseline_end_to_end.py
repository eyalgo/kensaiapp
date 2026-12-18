"""Layer 2 — the finding-baseline command on real files: statuses, lines, and nothing written.

`main` is reached with the real `DiskFileSystem`, over files in the test's `tmp_path`, each given
by absolute path. The streams are captured with `capsys`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kensai.domain.finding_baseline import identity_of
from kensai.entrypoints.finding_baseline import main

COMMIT = "c" * 40
SOURCE = "core/tools/a.py"
COVERED = "abc"


def lay_out(root: Path) -> list[str]:
    """Write a scan of one finding and a baseline that holds it; return the shared options."""
    tree = root / "clone"
    (tree / "core" / "tools").mkdir(parents=True)
    (tree / SOURCE).write_text("abcdef\n", encoding="utf-8")
    (root / "semgrep.json").write_text(
        json.dumps(
            {
                "results": [
                    {
                        "check_id": "s.rule",
                        "path": SOURCE,
                        "start": {"line": 1, "offset": 0},
                        "end": {"offset": len(COVERED)},
                    }
                ],
                "errors": [],
            }
        ),
        encoding="utf-8",
    )
    (root / "gitleaks.json").write_text("[]", encoding="utf-8")
    (root / "baseline.toml").write_text(
        f'commit = "{COMMIT}"\nsemgrep_version = "1.182.0"\ngitleaks_version = "8.30.1"\n\n'
        "[[finding]]\n"
        f'scanner = "semgrep"\nrule = "s.rule"\npath = "{SOURCE}"\n'
        f'identity = "{identity_of(COVERED.encode())}"\noutcome = "not-a-weakness"\n'
        'reason = "a reason of its own"\n',
        encoding="utf-8",
    )
    return [
        "--semgrep", str(root / "semgrep.json"),
        "--gitleaks", str(root / "gitleaks.json"),
        "--tree", str(tree),
    ]  # fmt: skip


def test_main_split_and_check_return_the_spec_statuses_on_real_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = lay_out(tmp_path)
    baseline = ["--baseline", str(tmp_path / "baseline.toml")]

    split_status = main(["split", *baseline, *scan])
    split_out = capsys.readouterr()
    check_status = main(["check", *baseline, "--commit", COMMIT, *scan])
    check_out = capsys.readouterr()

    assert (split_status, split_out.out, split_out.err) == (
        0,
        f"held: 1\nsemgrep s.rule {SOURCE}:1\nnew: 0\n",
        "",
    )
    assert (check_status, check_out.out, check_out.err) == (
        0,
        f"complete: 1 findings at {COMMIT}, each with an outcome\n",
        "",
    )


def test_main_returns_one_for_a_new_finding_and_two_for_a_refused_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = lay_out(tmp_path)
    (tmp_path / "empty.toml").write_text(
        f'commit = "{COMMIT}"\nsemgrep_version = "1"\ngitleaks_version = "2"\n', encoding="utf-8"
    )

    new_status = main(["split", "--baseline", str(tmp_path / "empty.toml"), *scan])
    capsys.readouterr()
    refused_status = main(["split", "--baseline", str(tmp_path / "missing.toml"), *scan])
    refused = capsys.readouterr()

    assert (new_status, refused_status, refused.out) == (1, 2, "")
    assert refused.err.startswith(f"refused: {tmp_path / 'missing.toml'}: the baseline could not")


def test_identify_digests_the_covered_bytes_of_a_real_file_kept_as_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Semgrep CE's offsets count the file's bytes. A two-byte character and CR LF line endings
    # before the span move a character count, or a read that turned CR LF into LF, off the span.
    tree = tmp_path / "clone"
    (tree / "core" / "tools").mkdir(parents=True)
    (tree / SOURCE).write_bytes("é\r\nkey = value\r\n".encode())
    start = len("é\r\n".encode())
    (tmp_path / "semgrep.json").write_text(
        json.dumps(
            {
                "results": [
                    {
                        "check_id": "s.rule",
                        "path": SOURCE,
                        "start": {"line": 2, "offset": start},
                        "end": {"offset": start + len("key = value")},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "gitleaks.json").write_text("[]", encoding="utf-8")

    status = main(
        [
            "identify",
            "--semgrep", str(tmp_path / "semgrep.json"),
            "--gitleaks", str(tmp_path / "gitleaks.json"),
            "--tree", str(tree),
        ]
    )  # fmt: skip

    assert (status, capsys.readouterr().out) == (
        0,
        f"semgrep s.rule {SOURCE}:2 {identity_of(b'key = value')}\n",
    )


def test_split_and_check_leave_every_file_as_they_found_it(tmp_path: Path) -> None:
    scan = lay_out(tmp_path)
    baseline = ["--baseline", str(tmp_path / "baseline.toml")]

    def snapshot() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}

    before = snapshot()
    main(["split", *baseline, *scan])
    main(["check", *baseline, "--commit", COMMIT, *scan])
    main(["identify", *scan])

    assert snapshot() == before
