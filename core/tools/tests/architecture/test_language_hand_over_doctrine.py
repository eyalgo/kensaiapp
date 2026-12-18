"""Layer 6 — the doctrine and prompts that describe the language hand-over agree with the program.

A developer run is handed its language rules by the program, so the text around it must send the
run to the program and not back to a packet file. These cases hold that text. Every case reads the
committed files.
"""

from __future__ import annotations

from pathlib import Path

CORE_DIR = Path(__file__).resolve().parents[3]
GATE_SUITE = CORE_DIR / "prompts" / "gate_suite.md"


def flat(text: str) -> str:
    return " ".join(text.split())


def section(path: Path, heading: str) -> str:
    """The text of one `##` section, whitespace collapsed."""
    text = path.read_text(encoding="utf-8")
    return flat(text.split(f"\n## {heading}", 1)[1].split("\n## ", 1)[0])


def test_gate_suite_step_3_sends_a_developer_run_to_the_command() -> None:
    step = section(GATE_SUITE, "Step 3 — ")

    assert "A `development-implementation` run takes the image and its source from" in step
    assert (
        '`"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/packet_image.py" '
        "<language>…`"
    ) in step
    assert "and opens no `environment.md`" in step
    assert "Every other reader reads the packet's `environment.md`" in step


README = CORE_DIR / "doctrine" / "engineering" / "languages" / "README.md"
STRUCTURE_MAP = CORE_DIR / "doctrine" / "setup" / "kensaiapp_structure.md"
NEW_MODULES = (
    "domain/language_registry.py",
    "domain/declared_packets.py",
    "domain/review_hand_over.py",
    "domain/packet_image.py",
    "entrypoints/packet_image.py",
)


def map_entry(module: str) -> str:
    """The structure map's one entry for a `kensai` module, whitespace collapsed."""
    text = STRUCTURE_MAP.read_text(encoding="utf-8")
    opening = f"\n- `core/tools/kensai/{module}` — `[create]` — "
    assert text.count(opening) == 1, module
    return flat(text.split(opening, 1)[1].split("\n- ", 1)[0].split("\n\n", 1)[0])


def test_the_chain_section_names_the_hand_over() -> None:
    chain = section(README, "The resolution chain")

    assert "It gets that answer by walking these four steps" not in chain
    assert (
        "A developer run on a card with a `Languages:` line is handed step 1's answer by "
        "`phase_prompt.py review` and walks no step."
    ) in chain
    assert "A developer run on a card with no such line walks the later steps." in chain
    assert (
        "A developer run that finds a counting saved review result takes that result's lines and "
        "opens no packet."
    ) in chain


def test_the_structure_map_has_an_entry_for_each_new_module() -> None:
    for module in NEW_MODULES:
        assert map_entry(module)
    assert "the language lines" in map_entry("entrypoints/phase_prompt.py")
    assert "the saved language block" in map_entry("domain/review_result.py")
