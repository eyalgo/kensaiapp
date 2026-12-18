"""Gate characterization cases: test_gate_environment_decision."""

from __future__ import annotations

import pytest

from kensai.domain.gate_environment_decision import (
    RecordConflict,
    RecordDecision,
    read_current_decision,
)
from kensai.domain.gate_environment_types import Architecture, OverrideKind
from testing.test_gate_suite_checks_support import (
    CONTAINER_ENTRY,
    OWNERS_MAC_ENTRY,
    nfdr,
)


def decided(text: str | None):
    return read_current_decision(text)

@pytest.mark.parametrize("heading", [
    "## 8", "## 8.", "## 8. Operational constraints", "# 8 Operational constraints",
    "### 8 Operational constraints"])
def test_nfdr_section_eight_accepts_the_numbered_headings(heading):
    found = decided(nfdr(OWNERS_MAC_ENTRY, heading=heading))
    assert found == RecordDecision(
        OverrideKind.OWNERS_MAC, None, None, None, OWNERS_MAC_ENTRY)

@pytest.mark.parametrize("name,text", [
    ("an entry in section 7 only", "# P\n\n## 7. Quality\n\n" + OWNERS_MAC_ENTRY + "\n"),
    ("section 80", nfdr(OWNERS_MAC_ENTRY, heading="## 80. Other")),
    ("a heading that only starts with 8", nfdr(OWNERS_MAC_ENTRY, heading="## 8b. Other")),
    ("a later peer section", nfdr("- **QC-3:** nothing", "", "## 9. Later", "", OWNERS_MAC_ENTRY)),
    ("ordinary prose, not a list item", nfdr(
        "The gates run on the owner's Mac, `environment: owners-mac`.")),
    ("a field outside inline code", nfdr("- **QC-1:** environment: owners-mac")),
    ("a heading naming an environment", nfdr(
        "### `environment: owners-mac`", "", "- **QC-1:** nothing")),
    ("a fenced sample entry", nfdr("```markdown", OWNERS_MAC_ENTRY, "```")),
    ("a tilde-fenced sample entry", nfdr("~~~", OWNERS_MAC_ENTRY, "~~~")),
    ("an unknown environment", nfdr("- **QC-1:** `environment: lambda`")),
    ("no section at all", "# Product\n\nNothing here.\n"),
    ("an empty file", ""),
    ("a section with no entries", nfdr("- **QC-1:** nothing recorded")),
])
def test_nfdr_section_eight_rejects_what_declares_no_decision(name, text):
    assert decided(text) is None, name

def test_nfdr_section_eight_keeps_subsections_and_stops_at_the_next_peer():
    inside = nfdr("### 8.1 Sub", "", OWNERS_MAC_ENTRY, "", "#### 8.1.1 Deeper", "", "- **QC-4:** x")
    assert decided(inside).quote == OWNERS_MAC_ENTRY
    after_peer = nfdr("- **QC-3:** nothing", "", "## 9. Later", "", OWNERS_MAC_ENTRY)
    assert decided(after_peer) is None
    # A heading of a higher level ends the section just as a peer does.
    higher = nfdr("- **QC-3:** nothing", "", "# Appendix", "", OWNERS_MAC_ENTRY)
    assert decided(higher) is None

def test_nfdr_entries_read_every_environment_architecture_and_wrapped_field():
    wrapped = ("- **QC-5:** The gates run in a container, per the runner pool —\n"
               "  `environment: container`, with the image\n"
               "  `image: docker.io/library/python` and `tag: 3.13`,\n"
               "  `architecture: amd64`. Traces to: CI.\n"
               "  Verified by: the check answers `resolves`.")
    found = decided(nfdr(wrapped, "", "- **QC-6:** unrelated"))
    assert (found.environment, found.image, found.tag, found.architecture) == (
        OverrideKind.CONTAINER, "docker.io/library/python", "3.13", Architecture.AMD64)
    assert found.quote == wrapped

    # A blank line inside an indented item keeps the item whole; an unindented line ends it.
    loose = "- **QC-7:** a loose item\n\n  `environment: owners-mac` on a second paragraph"
    assert decided(nfdr(loose)).quote == loose
    flush = "- **QC-7:** a loose item\n\nflush prose `environment: owners-mac`"
    assert decided(nfdr(flush)) is None

@pytest.mark.parametrize("name,entries", [
    ("environments", [OWNERS_MAC_ENTRY, CONTAINER_ENTRY]),
    ("images", ["- a `environment: container` `image: i` `tag: 1`",
                "- b `environment: container` `image: j` `tag: 1`"]),
    ("tags", ["- a `environment: container` `image: i` `tag: 1`",
              "- b `environment: container` `image: i` `tag: 2`"]),
    ("architectures", ["- a `environment: container` `image: i` `tag: 1` `architecture: arm64`",
                       "- b `environment: container` `image: i` `tag: 1` `architecture: amd64`"]),
    ("one entry leaving a field out", [
        "- a `environment: container` `image: i` `tag: 1` `architecture: arm64`",
        "- b `environment: container` `image: i` `tag: 1`"]),
    ("fields inside one entry", ["- a `environment: owners-mac` `environment: neither`"]),
    ("an image given twice in one entry", [
        "- a `environment: container` `image: i` `image: j` `tag: 1`"]),
])
def test_current_decisions_compare_supplied_values_before_defaults(name, entries):
    assert isinstance(decided(nfdr(*entries)), RecordConflict), name

def test_identical_decisions_collapse_whatever_their_wording_or_order():
    one = "- first wording `environment: container` `image: i` `tag: 1` `architecture: arm64`"
    two = "- second `architecture: arm64` words `tag: 1`, `image: i`, `environment: container`"
    for entries in ([one, two], [two, one], [one, one]):
        found = decided(nfdr(*entries))
        assert isinstance(found, RecordDecision), entries
        assert (found.image, found.tag, found.architecture) == ("i", "1", Architecture.ARM64)
    # The quote is the first entry's own text, whichever tuple-equal entry follows.
    assert decided(nfdr(one, two)).quote == one
    # A field repeated with the same value is one value.
    assert isinstance(decided(nfdr("- `environment: owners-mac` and `environment: owners-mac`")),
                      RecordDecision)
