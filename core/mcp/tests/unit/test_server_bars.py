"""The journey server's licence bar, a function over files and text handed to it, checked on trees
written in `tmp_path`.

The dead-reference bar's own cases are in `unit/test_server_path_check_support.py`. The walk over
the server's real files, from its start file, and the reads of git are in
`integration/test_server_bars_integration.py`.
"""

from __future__ import annotations

from pathlib import Path

from server_test_support import (
    ENTRY,
    LAYERED,
    header,
    licence_problems,
    server_files,
)

STANDARD_LIBRARY_ENTRY = "    standard library: Python Software Foundation License (PSF-2.0)"


def _core_folder(root: Path, files: dict[str, str]) -> Path:
    core = root / "core"
    for name, source in files.items():
        (core / name).parent.mkdir(parents=True, exist_ok=True)
        (core / name).write_text(source, encoding="utf-8")
    return core


def _header(*entries: str) -> str:
    return "Prose.\n\nLicences:\n\nProse.\n\n" + "\n".join(entries) + "\n"


def _licence_problems_of(root: Path, files: dict[str, str], header: str) -> list[str]:
    core = _core_folder(root, files)
    return licence_problems(server_files(core / ENTRY), header)


def test_an_import_of_a_package_the_header_does_not_name_fails_naming_the_file_and_the_import(
    tmp_path,
):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert any(
        "kensaiapp_server.py" in problem
        and "requests" in problem
        and "neither the standard library nor a package the header names" in problem
        for problem in problems
    )


def test_a_named_package_under_gpl_3_0_fails_naming_it_and_the_licence(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY, "    requests: GNU General Public License (GPL-3.0)"),
    )

    assert any("requests" in problem and "GPL-3.0" in problem for problem in problems)
    assert any(
        problem.startswith("kensaiapp_server.py:")
        and "requests" in problem
        and "GPL-3.0" in problem
        for problem in problems
    ), "the import itself is reported, and not only the entry"


def test_a_header_with_no_licences_section_fails(tmp_path):
    problems = _licence_problems_of(
        tmp_path, {ENTRY: "import json\n"}, "Prose, and no licence passage.\n"
    )

    assert any("no Licences: section" in problem for problem in problems)


def test_a_standard_library_entry_under_gpl_3_0_fails_naming_the_standard_library_and_the_licence(
    tmp_path,
):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import json\n"},
        _header("    standard library: GNU General Public License (GPL-3.0)"),
    )

    assert any("standard library" in problem and "GPL-3.0" in problem for problem in problems)


def test_a_header_naming_another_package_but_not_the_standard_library_fails(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import json\nimport requests\n"},
        _header("    requests: Apache Licence 2.0 (Apache-2.0)"),
    )

    assert any("standard library" in problem and "no entry" in problem for problem in problems)
    assert not any("requests" in problem for problem in problems)


def test_an_import_inside_a_function_body_is_listed(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "def serve():\n    import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert any("requests" in problem for problem in problems)


def test_an_import_of_a_server_file_passes_without_an_entry(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {
            ENTRY: "from kensai_mcp.domain.journey.mcp_stdio import StdioServer\n",
            f"mcp/{LAYERED}/domain/journey/mcp_stdio.py": "import json\n",
        },
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert problems == []
