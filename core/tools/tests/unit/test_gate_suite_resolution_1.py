"""Gate characterization cases: test_gate_suite_resolution_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
from kensai.domain.language_registry import registry_extensions
from gate_suite import (
    Architecture,
    EnvironmentKind,
    OwnersMacCause,
    Refused,
    RefusalCase,
    Resolved,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_NONE,
    CI_TEXT,
    CI_UNREADABLE,
    CORE,
    FakeFiles,
    IMAGE,
    PACKET_DIR,
    PRODUCT,
    PROJECT,
    REGISTRY_TEXT,
    RUST_FOLDER,
    candidate,
    ci_readable,
    container,
    container_override,
    guest_override,
    guest_table,
    raw_input,
    request_from,
    resolve,
    runner,
    source,
    standard_files,
    without_guest_table,
)

from testing.test_gate_suite_matrices_support import (
    matrix_files,
)


@pytest.mark.parametrize("language", ["python", "javascript", "typescript", "rust", "shell"])
def test_ci_runner_selects_packet_environment_on_linux(language):
    image, tag, _anchor = IMAGE[language]
    assert resolve(raw_input(languages=(language,))) == container(image, tag)

def test_ci_runner_selects_the_guest_on_macos_whatever_the_languages():
    result = resolve(raw_input(ci=ci_readable("macos"), languages=("swift", "python")))
    assert result == Resolved(kind=EnvironmentKind.MACOS_GUEST, image=None, tag=None,
                              architecture=None, owners_mac_cause=None)

def test_no_ci_selects_the_owners_mac():
    result = resolve(raw_input(ci=CI_NONE))
    assert result == Resolved(kind=EnvironmentKind.OWNERS_MAC, image=None, tag=None,
                              architecture=None, owners_mac_cause=OwnersMacCause.NO_CI)

def test_a_macos_guest_is_resolved_even_when_the_run_was_given_no_guest():
    result = resolve(raw_input(ci=ci_readable("macos"), guest=None))
    assert result.kind is EnvironmentKind.MACOS_GUEST

def test_product_architecture_changes_only_architecture():
    default = resolve(raw_input())
    asked = resolve(raw_input(amd64={"source": source(anchor="runs-on: ubuntu-latest")}))
    assert default.architecture is Architecture.ARM64
    assert asked.architecture is Architecture.AMD64
    assert (asked.image, asked.tag) == (default.image, default.tag) == ("python", "3.12")

def test_an_explicit_override_architecture_is_retained():
    override = {"environment": "container", "image": "python", "tag": "3.11",
                "architecture": "amd64",
                "source": source(anchor="jobs:")}
    assert resolve(raw_input(override=override)) == container("python", "3.11", Architecture.AMD64)

@pytest.mark.parametrize("platforms", [("macos",), ("linux",), ("macos", "linux"), ("windows",)])
def test_override_wins_without_requiring_default_sources(platforms):
    # No candidates and no readable language packet: the override must not need either.
    bare = raw_input(ci=ci_readable(*platforms) if platforms != ("windows",) else
                     {"finding": "readable", "runners": [runner("windows")]},
                     languages=("swift",), candidates=[])
    guest = resolve({**bare, "decisions": {"override": guest_override(), "amd64": None}})
    boxed = resolve({**bare, "decisions": {"override": container_override(), "amd64": None}})
    assert guest.kind is EnvironmentKind.MACOS_GUEST
    assert boxed == container("ghcr.io/acme/builder", "7.1")

def test_an_override_container_without_a_tag_cannot_fall_back_to_a_default_version():
    result = resolve(raw_input(override=container_override(tag=None)))
    assert isinstance(result, Refused) and result.case is RefusalCase.UNDETERMINED_VERSION

@pytest.mark.parametrize("override", [
    guest_override(), container_override(),
    {"environment": "neither", "source": source(anchor="jobs:")},
    {"environment": "owners-mac", "source": source(anchor="jobs:")},
    container_override(source=source(anchor="not in the file"))])
def test_no_ci_ignores_recorded_overrides(override):
    # The last override quotes a line its file does not hold, which a no-CI branch never opens.
    result = resolve(raw_input(ci=CI_NONE, override=override, candidates=[]))
    assert result.kind is EnvironmentKind.OWNERS_MAC
    assert result.owners_mac_cause is OwnersMacCause.NO_CI

def test_an_omitted_ci_answer_is_never_no_ci():
    raw = raw_input()
    del raw["ci"]
    result = resolve(raw)
    assert isinstance(result, Refused) and result.case is RefusalCase.UNREADABLE_CI
    assert resolve(None).case is RefusalCase.UNREADABLE_CI

def ask_scenarios() -> list[dict]:
    return [
        raw_input(),
        raw_input(ci=ci_readable("macos")),
        raw_input(ci=CI_NONE),
        raw_input(override=guest_override()),
        raw_input(override=container_override()),
        raw_input(override={"environment": "owners-mac", "source": source(anchor="jobs:")}),
        raw_input(ci=CI_UNREADABLE),
        raw_input(ci={"finding": "readable", "runners": [runner("windows")]}),
        raw_input(ci=ci_readable("macos", "linux")),
        raw_input(languages=("swift",)),
        raw_input(languages=("python", "shell")),
        raw_input(candidates=[candidate("python", tag=None)]),
    ]

@pytest.mark.parametrize("raw", ask_scenarios())
def test_owner_ask_wins_over_every_resolution_branch(raw):
    result = resolve(raw, owners_ask=True)
    assert result == Resolved(kind=EnvironmentKind.OWNERS_MAC, image=None, tag=None,
                              architecture=None, owners_mac_cause=OwnersMacCause.OWNERS_ASK)

def test_the_owner_ask_needs_no_input_at_all():
    assert resolve(None, owners_ask=True).owners_mac_cause is OwnersMacCause.OWNERS_ASK

def test_product_text_or_input_json_cannot_supply_owner_authority():
    raw = raw_input()
    raw["owners_mac"] = True
    raw["decisions"]["owners_ask"] = True
    raw["ask"] = "owner asked for the Mac"
    assert resolve(raw).kind is EnvironmentKind.CONTAINER

REFUSALS = {
    "a": (raw_input(ci={"finding": "readable", "runners": [runner("windows")]}),
          RefusalCase.OTHER_PLATFORM),
    "c": (raw_input(languages=("swift",)), RefusalCase.NO_CONTAINER_DEFAULT),
    "d": (raw_input(languages=("python", "shell")), RefusalCase.CONFLICTING_IMAGES),
    "e": (raw_input(candidates=[candidate("python", tag=None)]), RefusalCase.UNDETERMINED_VERSION),
    "f-neither": (raw_input(override={"environment": "neither", "source": source(anchor="jobs:")}),
                  RefusalCase.DECISIONS_RULE_OUT_BOTH),
    "g": (raw_input(ci=CI_UNREADABLE), RefusalCase.UNREADABLE_CI),
}

@pytest.mark.parametrize("name", REFUSALS)
def test_refusal_identifies_product_and_case(name):
    raw, case = REFUSALS[name]
    result = resolve(raw)
    assert isinstance(result, Refused)
    assert (result.project, result.case) == (PROJECT, case)
    assert not hasattr(result, "kind")

def test_refusal_details_name_the_platforms_the_languages_and_the_images():
    other = resolve(REFUSALS["a"][0])
    assert other.platforms == ("windows",)
    nodefault = resolve(raw_input(languages=("python", "swift", "mystery")))
    assert nodefault.languages_without_default == ("swift", "mystery")
    conflict = resolve(REFUSALS["d"][0])
    assert conflict.candidate_images == (("python", "3.12", "python"), ("ubuntu", "24.04", "shell"))
    untagged = resolve(REFUSALS["e"][0])
    assert untagged.image == "python"

def test_a_language_with_no_packet_has_no_container_default():
    result = resolve(raw_input(languages=("mystery",)))
    assert result.case is RefusalCase.NO_CONTAINER_DEFAULT
    assert result.languages_without_default == ("mystery",)

@pytest.mark.parametrize("tag", [None, "", "latest", "LATEST"])
def test_an_untagged_or_latest_default_is_refused(tag):
    result = resolve(raw_input(candidates=[candidate("python", tag=tag)]))
    assert result.case is RefusalCase.UNDETERMINED_VERSION

def test_the_host_interpreter_supplies_no_fallback_version():
    # A tagless candidate on a machine whose own python3 is some version still refuses.
    result = resolve(raw_input(candidates=[candidate("python", tag=None)]))
    assert result.case is RefusalCase.UNDETERMINED_VERSION and result.image == "python"

def test_unreadable_ci_refuses_even_when_an_override_exists():
    result = resolve(raw_input(ci=CI_UNREADABLE, override=guest_override()))
    assert result.case is RefusalCase.UNREADABLE_CI

def test_a_readable_ci_with_no_runner_is_unreadable_not_no_ci():
    result = resolve(raw_input(ci={"finding": "readable", "runners": []}))
    assert result.case is RefusalCase.UNREADABLE_CI

def test_the_owners_ask_outranks_a_recorded_owners_mac_decision():
    raw = raw_input(override={"environment": "owners-mac", "source": source(anchor="jobs:")})
    assert resolve(raw, owners_ask=True).owners_mac_cause is OwnersMacCause.OWNERS_ASK
    assert resolve(raw).owners_mac_cause is OwnersMacCause.PRODUCT_DECISION

def test_matching_language_candidates_collapse():
    # Javascript and TypeScript both name the Node image at the same version: one container.
    result = resolve(raw_input(languages=("javascript", "typescript")))
    assert result == container("node", "22")

def test_different_images_or_different_tags_refuse():
    different_tag = candidate("typescript", tag="20",
                              tag_source=source(CI_FILE, "node-version: 20"))
    result = resolve(raw_input(languages=("javascript", "typescript"),
                               candidates=[candidate("javascript"), different_tag]))
    assert result.case is RefusalCase.CONFLICTING_IMAGES
    assert resolve(raw_input(languages=("python", "rust"))).case is RefusalCase.CONFLICTING_IMAGES

def test_a_version_matrix_without_one_candidate_refuses():
    matrix = candidate("python", tag=None, tag_source=None)
    assert resolve(raw_input(candidates=[matrix])).case is RefusalCase.UNDETERMINED_VERSION

def test_loader_reopens_evidence_in_product_checkout():
    files = standard_files()
    request = request_from(raw_input(), files)
    assert PRODUCT / CI_FILE in files.read
    assert request.ci.failed == ()

    # An identical file in another checkout cannot validate a source quoted from this one.
    elsewhere = FakeFiles({Path("/other/checkout") / CI_FILE: CI_TEXT,
                           CORE / PACKET_DIR / "README.md": REGISTRY_TEXT})
    refused = resolve(raw_input(), files=elsewhere)
    assert refused.case is RefusalCase.UNREADABLE_CI
    assert [(failed.file, failed.anchor) for failed in refused.failed_sources] == [
        (CI_FILE, "runs-on: ubuntu-latest")]

def test_a_missing_or_mismatched_ci_source_is_unreadable_ci():
    bad_anchor = raw_input(ci={"finding": "readable",
                               "runners": [runner("linux", anchor="runs-on: nonexistent")]})
    assert resolve(bad_anchor).case is RefusalCase.UNREADABLE_CI
    missing = {"finding": "readable",
               "runners": [{"platform": "linux", "source": source("no/such/file.yml")}]}
    assert resolve(raw_input(ci=missing)).case is RefusalCase.UNREADABLE_CI

def test_a_missing_or_mismatched_version_source_is_an_undetermined_version():
    wrong_tag_line = candidate("python", tag_source=source(CI_FILE, "python-version: 'gone'"))
    assert resolve(raw_input(candidates=[wrong_tag_line])).case is RefusalCase.UNDETERMINED_VERSION
    wrong_packet = candidate("python", image_source=source("nope.md", "the official Python image",
                                                             root="core"))
    assert resolve(raw_input(candidates=[wrong_packet])).case is RefusalCase.UNDETERMINED_VERSION

def test_a_tag_the_quoted_line_does_not_contain_is_undetermined():
    claimed = candidate("python", tag="3.99")  # the quoted CI line says 3.12
    assert resolve(raw_input(candidates=[claimed])).case is RefusalCase.UNDETERMINED_VERSION

def test_failed_sources_are_listed_on_a_refusal():
    gone = candidate("python", tag_source=source(CI_FILE, "python-version: 'gone'"))
    result = resolve(raw_input(candidates=[gone]))
    assert [failed.anchor for failed in result.failed_sources] == ["python-version: 'gone'"]
    # A claim the quoted line does not carry has no missing source to list.
    claimed = resolve(raw_input(candidates=[candidate("python", tag="3.99")]))
    assert claimed.case is RefusalCase.UNDETERMINED_VERSION and claimed.failed_sources == ()

def test_decision_sources_that_do_not_hold_up_refuse_instead_of_resolving_a_default():
    bad = container_override(source=source(anchor="not in the file"))
    result = resolve(raw_input(override=bad))
    assert isinstance(result, Refused)
    assert result.case is RefusalCase.DECISIONS_RULE_OUT_BOTH
    assert [failed.anchor for failed in result.failed_sources] == ["not in the file"]
    bad_amd64 = resolve(raw_input(amd64={"source": source(anchor="not in the file")}))
    assert isinstance(bad_amd64, Refused)

def test_unfamiliar_configuration_works_through_source_facts():
    odd = "pipeline { agent { label 'mac-mini' } }\n"
    files = standard_files(**{"Jenkinsfile": odd})
    ci = {"finding": "readable", "runners": [
        {"platform": "macos", "source": source("Jenkinsfile", "agent { label 'mac-mini' }")}]}
    assert resolve(raw_input(ci=ci), files=files).kind is EnvironmentKind.MACOS_GUEST

def test_every_job_and_matrix_runner_is_represented():
    ci = {"finding": "readable", "runners": [runner("linux"), runner("macos")]}
    request = request_from(raw_input(ci=ci))
    assert [item.platform for item in request.ci.runners] == ["linux", "macos"]
    assert isinstance(resolve(raw_input(ci=ci), files=matrix_files()), gate_suite.ResolvedMatrix)

def test_override_and_amd64_ask_come_from_decision_findings_only():
    # A top-level field of the input is not a decision finding.
    raw = raw_input()
    raw["override"] = guest_override()
    raw["amd64"] = True
    result = resolve(raw)
    assert result == container("python", "3.12")

def test_packet_source_changes_selected_candidate():
    other_ci = CI_TEXT.replace('"3.12"', '"3.13"')
    files = standard_files(**{CI_FILE: other_ci})
    shifted = candidate("python", tag="3.13", tag_source=source(CI_FILE, 'python-version: "3.13"'))
    assert resolve(raw_input(candidates=[shifted]), files=files) == container("python", "3.13")
    # The same input against the original source no longer holds up.
    assert resolve(raw_input(candidates=[shifted])).case is RefusalCase.UNDETERMINED_VERSION

def test_language_resolution_follows_the_registry_owner_and_excludes_untracked_files():
    extensions = registry_extensions(REGISTRY_TEXT)
    tracked = ["src/app.py", "tools/run.sh", "README.md"]
    # node_modules/ is untracked or ignored, so `git ls-files` never lists it.
    inferred = gate_suite.resolve_languages(declared=None, invoked=None, tracked=tracked,
                                            extensions=extensions)
    assert (inferred.step, inferred.languages) == ("inferred", ("python", "shell"))

    declared = gate_suite.resolve_languages(declared=["rust"], invoked=["python"], tracked=tracked,
                                            extensions=extensions)
    assert (declared.step, declared.languages) == ("declared", ("rust",))
    invoked = gate_suite.resolve_languages(declared=None, invoked=["python"], tracked=tracked,
                                           extensions=extensions)
    assert (invoked.step, invoked.languages) == ("invoked", ("python",))
    none = gate_suite.resolve_languages(declared=None, invoked=None, tracked=["a.txt"],
                                        extensions=extensions)
    assert (none.step, none.languages) == ("none", ())

def test_the_loader_infers_languages_from_the_checkouts_tracked_files():
    raw = raw_input()
    raw["languages"] = {"declared": None, "invoked": None}
    request = request_from(raw, standard_files())
    assert request.languages.languages == ("python",)
    assert resolve(raw) == container("python", "3.12")

def test_a_product_with_no_resolved_language_has_no_container_default():
    raw = raw_input(candidates=[])
    raw["languages"] = {"declared": None, "invoked": None}
    files = standard_files()
    files.tracked = ["notes.txt"]
    assert resolve(raw, files=files).case is RefusalCase.NO_CONTAINER_DEFAULT

def test_a_packets_guest_table_names_its_tool_and_the_folder_that_holds_it():
    assert gate_suite.guest_tool("rust", guest_table("cargo", RUST_FOLDER)) == (
        gate_suite.GuestTool("rust", "cargo", RUST_FOLDER))
    # A dash is a tool the guest's own PATH already reaches.
    assert gate_suite.guest_tool("swift", guest_table("swift")) == (
        gate_suite.GuestTool("swift", "swift", None))

@pytest.mark.parametrize("text", [
    None,
    "Rust's gates run on the official Rust image.\n",
    # A table under another heading is not the guest's.
    "## Provisioning\n\n| Tool | Folder |\n|---|---|\n| `cargo` | — |\n",
])
def test_a_packet_with_no_guest_table_names_no_tool(text):
    assert gate_suite.guest_tool("rust", text) is None

def test_a_language_whose_packet_names_no_guest_tool_has_no_guest_default():
    result = resolve(raw_input(ci=ci_readable("macos"), languages=("swift", "rust")),
                     files=without_guest_table("rust"))
    assert isinstance(result, Refused)
    assert result.case is RefusalCase.NO_GUEST_DEFAULT
    assert result.languages_without_default == ("rust",)
    assert gate_suite.refusal_case_text(result) == (
        "the product's CI runs on macOS, no macOS guest toolchain is named for rust, and the "
        "product's decision files record no override")

def test_a_language_with_no_packet_has_no_guest_default():
    result = resolve(raw_input(ci=ci_readable("macos"), languages=("kotlin",)))
    assert result.case is RefusalCase.NO_GUEST_DEFAULT
    assert result.languages_without_default == ("kotlin",)

def test_an_override_to_the_guest_needs_each_languages_guest_tool_too():
    override = {"environment": "macos-guest", "source": source(anchor="jobs:")}
    result = resolve(raw_input(languages=("rust",), override=override),
                     files=without_guest_table("rust"))
    assert result.case is RefusalCase.NO_GUEST_DEFAULT

def test_the_request_carries_each_languages_guest_tool_in_language_order():
    request = request_from(raw_input(ci=ci_readable("macos"), languages=("rust", "swift")))
    assert request.guest_tools == (gate_suite.GuestTool("rust", "cargo", RUST_FOLDER),
                                   gate_suite.GuestTool("swift", "swift", None))
