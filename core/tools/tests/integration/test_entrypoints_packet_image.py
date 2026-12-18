"""Layer 2 — the packet-image command on real packet files.

`main` is handed the real file reader; the streams are in-memory. The cases that need a registry or
a packet to fail lay out their own `core/` in a temporary folder.
"""

from __future__ import annotations

import json
import re
from io import StringIO
from pathlib import Path

import pytest
from chain import Files

from kensai.domain.language_registry import PACKET_ROOT, REGISTRY_FILE, registry_rows
from kensai.entrypoints.packet_image import main

CORE = Path(__file__).resolve().parents[3]
ROWS = registry_rows((CORE / REGISTRY_FILE).read_text(encoding="utf-8"))
USAGE = "usage: packet_image.py <language> [<language> ...]"
REGISTRY = (
    "## The language registry\n\n| Language | Folder | File extensions |\n|---|---|---|\n"
    "| Python | python | `.py` |\n| Shell | shell | `.sh` |\n"
)


def run(*argv: str, core: Path = CORE) -> tuple[int, str, str]:
    out, err = StringIO(), StringIO()
    code = main(list(argv), core_root=core, files=Files(), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def answers(*argv: str) -> list[dict]:
    code, out, err = run(*argv)
    assert (code, err) == (0, "")
    return json.loads(out)


def provisioning(text: str) -> str:
    return re.search(r"^## Provisioning$(.*?)(?=^## |\Z)", text, re.M | re.S).group(1)


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row.folder)
def test_every_registered_packet_answers_with_a_line_its_file_holds(row) -> None:
    (found,) = answers(row.language)

    text = (CORE / PACKET_ROOT / row.folder / "environment.md").read_text(encoding="utf-8")
    named = set(re.findall(r"`(docker\.io/[^`]+)`", provisioning(text)))
    assert len(named) <= 1
    if found["image"] is None:
        assert not named
        return
    assert {found["image"]} == named
    source = found["image_source"]
    assert source["file"] == f"doctrine/engineering/languages/{row.folder}/environment.md"
    assert source["anchor"] in (CORE / source["file"]).read_text(encoding="utf-8").splitlines()
    assert found["image"] in source["anchor"] and found["image"] in found["stated_in"]


def test_swift_and_an_unregistered_language_give_a_null_image() -> None:
    assert answers("Swift", "Kotlin") == [
        {"language": "swift", "image": None},
        {"language": "kotlin", "image": None},
    ]


def test_shells_sentence_carries_its_ubuntu_condition() -> None:
    (found,) = answers("shell")

    assert found["stated_in"] == (
        "Where CI's distribution is Ubuntu, that image is `docker.io/library/ubuntu`."
    )


def test_the_objects_come_in_call_order_in_the_step_4_source_shape() -> None:
    found = answers("shell", "PYTHON")

    assert [item["language"] for item in found] == ["shell", "python"]
    assert list(found[1]) == ["language", "image", "image_source", "stated_in"]
    assert found[1]["image"] == "docker.io/library/python"
    assert found[1]["image_source"]["root"] == "core"
    assert list(found[1]["image_source"]) == ["root", "file", "anchor"]


def scratch_core(tmp_path: Path, registry: str, packets: dict[str, str]) -> Path:
    root = tmp_path / PACKET_ROOT
    root.mkdir(parents=True)
    (tmp_path / REGISTRY_FILE).write_text(registry, encoding="utf-8")
    for folder, text in packets.items():
        (root / folder).mkdir()
        (root / folder / "environment.md").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("registry", ["# No table\n", None], ids=["no-table", "no-file"])
def test_an_unreadable_registry_exits_1_with_nothing_on_stdout(
    tmp_path: Path, registry: str | None
) -> None:
    core = scratch_core(tmp_path, registry or "", {})
    if registry is None:
        (core / REGISTRY_FILE).unlink()

    assert run("python", core=core) == (
        1,
        "",
        "packet_image: no image is given for any language — cannot read the language registry's "
        f"table in {core / REGISTRY_FILE}\n",
    )


def test_an_unreadable_environment_file_exits_1_with_nothing_on_stdout(tmp_path: Path) -> None:
    core = scratch_core(tmp_path, REGISTRY, {"python": "## Provisioning\n\nNone.\n"})

    assert run("python", "shell", core=core) == (
        1,
        "",
        "packet_image: no image is given for any language — cannot read the Shell packet's gate "
        f"environment at {core / PACKET_ROOT / 'shell' / 'environment.md'}\n",
    )


@pytest.mark.parametrize(
    "argv, line",
    [
        pytest.param((), f"packet_image: <language> is required — {USAGE}", id="none"),
        pytest.param(
            ("python", "--help", "-x"),
            f"packet_image: unexpected argument '--help' — {USAGE}",
            id="flag",
        ),
    ],
)
def test_no_language_and_a_flag_exit_2(argv: tuple[str, ...], line: str) -> None:
    assert run(*argv) == (2, "", line + "\n")
