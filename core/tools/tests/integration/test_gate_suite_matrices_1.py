"""Gate characterization cases: test_gate_suite_matrices_1."""

from __future__ import annotations

import itertools
from pathlib import Path
import pytest
import gate_suite
from gate_suite import (
    Architecture,
    EnvironmentKind,
    OwnersMacCause,
    Refused,
    RefusalCase,
    Resolved,
)

from testing.test_gate_suite_checks_support import (
    AMD64_FILE,
    AMD64_QUOTE,
    CONTAINER_ENTRY,
    CheckHarness,
    DOES_NOT,
    NO_OVERRIDE_TAIL,
    OWES,
    OWNERS_MAC_ENTRY,
    RESOLVES,
    _parse,
    answer_line,
    failed_amd64_text,
    mac_decision,
    nfdr,
    no_language_input,
    record_of,
)

from testing.test_gate_suite_execution_support import (
    DASH,
    Harness,
    PRODUCT_WORKTREE,
    WORKTREE,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_NONE,
    CI_TEXT,
    CI_UNREADABLE,
    CORE,
    PACKET_DIR,
    PACKET_TEXT,
    candidate,
    ci_readable,
    container,
    container_override,
    guest_override,
    raw_input,
    resolve,
    runner,
    source,
    standard_files,
    without_guest_table,
)

from testing.test_gate_suite_matrices_support import (
    MATRIX_CI_TEXT,
    matrix_files,
    mixed_raw,
    node_version,
    python_version,
)

from testing.test_gate_suite_checks_support import no_processes


@pytest.mark.parametrize("finding", [{"finding": "none"}, {"finding": "none", "inventory": "  "}])
def test_a_no_ci_finding_without_its_inventory_is_unreadable_not_no_ci(finding):
    # CP-620: `none` is a finding, never the absence of an answer, and design § 3 A makes it
    # require a reviewed repository inventory. A bare `none` is no evidence of absence.
    result = resolve(raw_input(ci=finding))
    assert isinstance(result, Refused) and result.case is RefusalCase.UNREADABLE_CI

THREE_VERSIONS = ("3.11", "3.12", "3.13")

def targets_of(result) -> list[tuple[str, str]]:
    return [(target.image, target.tag) for target in result.targets]

@pytest.mark.parametrize("order", list(itertools.permutations(THREE_VERSIONS)))
def test_linux_matrix_resolves_every_sourced_version(order):
    # CP-767, CP-768, design T1: one target per distinct version, each with its own source line,
    # in the order each version first appears among the candidates.
    result = resolve(raw_input(candidates=[python_version(version) for version in order]),
                     files=matrix_files())
    assert isinstance(result, gate_suite.ResolvedMatrix)
    assert targets_of(result) == [("python", version) for version in order]
    assert list(result.targets) == [container("python", version) for version in order]
    assert [target.sources for target in result.targets] == [
        (gate_suite.Source("product", CI_FILE, f'python-version: "{version}"'),)
        for version in order]

def test_matrix_membership_is_independent_of_candidate_order_and_unresolved_languages():
    forward = resolve(raw_input(candidates=[python_version(v) for v in THREE_VERSIONS]),
                      files=matrix_files())
    backward = resolve(raw_input(candidates=[python_version(v) for v in reversed(THREE_VERSIONS)]),
                       files=matrix_files())
    assert sorted(targets_of(forward)) == sorted(targets_of(backward))

    # A candidate for a language the request did not resolve names no cell.
    outside = resolve(raw_input(candidates=[python_version("3.12"), candidate("rust"),
                                            python_version("3.13")]), files=matrix_files())
    assert targets_of(outside) == [("python", "3.12"), ("python", "3.13")]

def test_interleaved_languages_that_share_an_image_project_in_first_occurrence_order():
    candidates = [node_version("javascript", "22"), node_version("typescript", "20"),
                  node_version("javascript", "20"), node_version("typescript", "22")]
    result = resolve(raw_input(languages=("javascript", "typescript"), candidates=candidates),
                     files=matrix_files())
    assert targets_of(result) == [("node", "22"), ("node", "20")]

def test_duplicate_cells_retain_all_valid_sources():
    first, second = python_version("3.12"), python_version("3.12", anchor="python-pin: 3.12")
    matrix = resolve(raw_input(candidates=[first, second, python_version("3.13")]),
                     files=matrix_files())
    assert targets_of(matrix) == [("python", "3.12"), ("python", "3.13")]
    assert matrix.targets[0].sources == (
        gate_suite.Source("product", CI_FILE, 'python-version: "3.12"'),
        gate_suite.Source("product", CI_FILE, "python-pin: 3.12"))

    # Two sources for one version are one cell: the singleton, and its value is the prior value.
    single = resolve(raw_input(candidates=[first, second]), files=matrix_files())
    assert single == container("python", "3.12") and not hasattr(single, "targets")
    assert len(single.sources) == 2

def test_equal_node_version_sets_resolve_despite_candidate_order():
    candidates = [node_version("javascript", "22"), node_version("javascript", "20"),
                  node_version("typescript", "20"), node_version("typescript", "22")]
    result = resolve(raw_input(languages=("javascript", "typescript"), candidates=candidates),
                     files=matrix_files())
    assert targets_of(result) == [("node", "22"), ("node", "20")]

UNSOURCED = [
    ("a-source-line-the-checkout-lacks",
     [python_version("3.11"), python_version("3.12", anchor='python-version: "3.99"')]),
    ("a-source-line-that-does-not-hold-the-tag",
     [python_version("3.11"), python_version("3.12", anchor="node-version: 22")]),
    ("an-absent-tag", [python_version("3.11"), candidate("python", tag=None, tag_source=None)]),
    ("the-latest-tag", [python_version("3.11"), python_version("latest",
                                                               anchor='python-version: "3.12"')]),
    ("a-duplicate-with-one-invalid-source",
     [python_version("3.11"), python_version("3.12"),
      python_version("3.12", anchor='python-version: "9.9"')]),
]

@pytest.mark.parametrize("candidates", [case[1] for case in UNSOURCED],
                         ids=[case[0] for case in UNSOURCED])
def test_invalid_version_evidence_refuses_the_whole_matrix(candidates):
    result = resolve(raw_input(candidates=candidates), files=matrix_files())
    assert isinstance(result, Refused) and result.case is RefusalCase.UNDETERMINED_VERSION
    assert gate_suite.refusal_case_text(result) == (
        "the version to tag python with cannot be determined")

def test_matrix_languages_require_one_image_and_equal_version_sets():
    def refused(languages, candidates):
        result = resolve(raw_input(languages=languages, candidates=candidates),
                         files=matrix_files())
        assert isinstance(result, Refused) and result.case is RefusalCase.CONFLICTING_IMAGES
        return result

    javascript = [node_version("javascript", "22"), node_version("javascript", "20")]
    # Unequal sets, and sets that only partly overlap.
    refused(("javascript", "typescript"), [*javascript, node_version("typescript", "22")])
    refused(("javascript", "typescript"), [*javascript, node_version("typescript", "20"),
                                           node_version("typescript", "18")])
    # Different images, each language at several versions.
    refused(("python", "rust"), [python_version("3.11"), python_version("3.12"),
                                 candidate("rust")])
    # One language that names two images is not one container per version.
    refused(("python",), [python_version("3.11"),
                          candidate("python", image="pypy", tag="3.12",
                                    tag_source=source(CI_FILE, 'python-version: "3.12"'))])
    text = gate_suite.refusal_case_text(refused(
        ("javascript", "typescript"), [*javascript, node_version("typescript", "22")]))
    assert text == ("the product's CI runs on Linux, its languages call for more than one "
                    "container image, and the product's decision files record no override")

def _several_versions() -> dict:
    return raw_input(candidates=[python_version(v) for v in THREE_VERSIONS])

def test_matrix_keeps_resolution_precedence():
    def outcome(raw=None, *, owners_ask=False, record=None):
        request = _parse(raw or _several_versions(), record, matrix_files())
        return gate_suite.resolve_environment(request, owners_ask=owners_ask)

    assert outcome(owners_ask=True).owners_mac_cause is OwnersMacCause.OWNERS_ASK
    no_ci = {**_several_versions(), "ci": CI_NONE}
    assert outcome(no_ci).owners_mac_cause is OwnersMacCause.NO_CI

    recorded = {**_several_versions(), "decisions": {"override": container_override(
        image="python", tag="3.13"), "amd64": None}}
    assert outcome(recorded) == container("python", "3.13")
    assert outcome(record=record_of(nfdr(CONTAINER_ENTRY))) == container(
        "docker.io/library/python", "3.13")
    assert outcome(record=record_of(nfdr(OWNERS_MAC_ENTRY, CONTAINER_ENTRY))).case is (
        RefusalCase.CONFLICTING_DECISIONS)

    macos_only = {**_several_versions(), "ci": ci_readable("macos")}
    assert outcome(macos_only).kind is EnvironmentKind.MACOS_GUEST
    cases = {
        RefusalCase.OTHER_PLATFORM: {**_several_versions(), "ci": {
            "finding": "readable", "runners": [runner("windows")]}},
        RefusalCase.UNREADABLE_CI: {**_several_versions(), "ci": CI_UNREADABLE},
        RefusalCase.NO_CONTAINER_DEFAULT: raw_input(languages=("swift",), candidates=[]),
    }
    for case, raw in cases.items():
        assert outcome(raw).case is case, case
    failed_amd64 = {**_several_versions(), "decisions": {"override": None, "amd64": {
        "source": source(anchor="not in the file")}}}
    assert outcome(failed_amd64).case is RefusalCase.FAILED_AMD64_SOURCE
    amd64 = {**_several_versions(), "decisions": {"override": None, "amd64": {
        "source": source(anchor="runs-on: ubuntu-latest")}}}
    assert [target.architecture for target in outcome(amd64).targets] == [Architecture.AMD64] * 3

def test_matrix_check_resolves_without_side_effects(no_processes):
    harness = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    status = harness.call({**raw_input(candidates=[python_version(v) for v in THREE_VERSIONS]),
                           "guest": None})
    assert (status, harness.err.getvalue()) == (0, "")
    assert harness.out.getvalue() == answer_line(
        RESOLVES, "container: the product's gates run in 3 containers, one for each version "
        "its CI states: python:3.11, arm64; python:3.12, arm64; python:3.13, arm64")

def test_one_container_check_answer_is_byte_for_byte_today_s(no_processes):
    harness = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    duplicated = [python_version("3.12"), python_version("3.12", anchor="python-pin: 3.12")]
    assert harness.call({**raw_input(candidates=duplicated), "guest": None}) == 0
    assert harness.out.getvalue() == answer_line(
        RESOLVES, "container: the product's gates run in python:3.12, arm64")

def test_one_language_named_twice_at_one_version_collapses():
    result = resolve(raw_input(candidates=[candidate("python"), candidate("python")]))
    assert result == container("python", "3.12")

def guest_cell(version: str) -> Resolved:
    return Resolved(kind=EnvironmentKind.MACOS_GUEST, image=None, tag=None, architecture=None,
                    owners_mac_cause=None, ci_version=version)

def cell_labels(result) -> list[tuple[EnvironmentKind, str]]:
    return [(cell.kind, cell.tag or cell.ci_version) for cell in result.targets]

def test_mixed_ci_resolves_every_container_version_and_one_guest_at_the_newest_with_sources():
    result = resolve(mixed_raw(), files=matrix_files())

    assert isinstance(result, gate_suite.ResolvedMatrix)
    assert list(result.targets) == [container("python", "3.11"), container("python", "3.12"),
                                    guest_cell("3.12")]
    lines = {version: (gate_suite.Source("product", CI_FILE, f'python-version: "{version}"'),)
             for version in ("3.11", "3.12")}
    assert [cell.sources for cell in result.targets] == [
        lines["3.11"], lines["3.12"], lines["3.12"]]
    guest = result.targets[2]
    assert (guest.image, guest.tag, guest.architecture) == (None, None, None)

def test_the_guest_takes_the_newest_version_by_number_not_by_order_or_by_string():
    # "3.9" sorts above "3.14" as a string and "3.12" comes last in the order; neither may pick it.
    ci_text = (CI_TEXT + '      - python-version: "3.14"\n' + '      - python-version: "3.9"\n'
               + '      - python-version: "3.12"\n')
    result = resolve(mixed_raw(versions=("3.14", "3.9", "3.12")),
                     files=standard_files(**{CI_FILE: ci_text}))

    assert cell_labels(result) == [
        (EnvironmentKind.CONTAINER, "3.14"), (EnvironmentKind.CONTAINER, "3.9"),
        (EnvironmentKind.CONTAINER, "3.12"), (EnvironmentKind.MACOS_GUEST, "3.14")]
    assert result.targets[3].sources == (
        gate_suite.Source("product", CI_FILE, 'python-version: "3.14"'),)

@pytest.mark.parametrize("platforms", [("linux", "macos"), ("macos", "linux"),
                                       ("linux", "macos", "linux"), ("macos", "linux", "macos")])
@pytest.mark.parametrize("versions", list(itertools.permutations(THREE_VERSIONS)))
def test_mixed_cells_follow_first_runner_and_candidate_occurrences(platforms, versions):
    result = resolve(mixed_raw(*platforms, versions=versions), files=matrix_files())

    expected = []
    for platform in dict.fromkeys(platforms):
        if platform == "linux":
            expected += [(EnvironmentKind.CONTAINER, version) for version in versions]
        else:
            expected.append((EnvironmentKind.MACOS_GUEST, max(versions)))
    assert cell_labels(result) == expected

def test_mixed_cells_keep_every_distinct_source_on_the_guest_too_and_one_version_gives_two():
    first, second = python_version("3.12"), python_version("3.12", anchor="python-pin: 3.12")
    result = resolve(raw_input(ci=ci_readable("linux", "macos"),
                               candidates=[first, second, python_version("3.13")]),
                     files=matrix_files())
    both = (gate_suite.Source("product", CI_FILE, 'python-version: "3.12"'),
            gate_suite.Source("product", CI_FILE, "python-pin: 3.12"))
    assert cell_labels(result) == [
        (EnvironmentKind.CONTAINER, "3.12"), (EnvironmentKind.CONTAINER, "3.13"),
        (EnvironmentKind.MACOS_GUEST, "3.13")]
    assert result.targets[0].sources == both
    assert result.targets[2].sources == (
        gate_suite.Source("product", CI_FILE, 'python-version: "3.13"'),)

    # the newest version itself is the one with two lines: the guest carries both
    newest = resolve(raw_input(ci=ci_readable("linux", "macos"),
                               candidates=[python_version("3.11"), first, second]),
                     files=matrix_files())
    assert cell_labels(newest)[-1] == (EnvironmentKind.MACOS_GUEST, "3.12")
    assert newest.targets[-1].sources == both

    single = resolve(mixed_raw(versions=("3.12",)), files=matrix_files())
    assert cell_labels(single) == [(EnvironmentKind.CONTAINER, "3.12"),
                                   (EnvironmentKind.MACOS_GUEST, "3.12")]

def _linux_before_guest_cases() -> dict:
    return {
        "no container default": mixed_raw(languages=("swift",), candidates=[]),
        "conflicting images": mixed_raw(languages=("python", "shell"), candidates=None),
        "unequal version sets": mixed_raw(languages=("javascript", "typescript")),
        "an unversioned candidate": raw_input(
            ci=ci_readable("linux", "macos"), candidates=[candidate("python", tag=None)]),
        "the latest tag": raw_input(
            ci=ci_readable("linux", "macos"),
            candidates=[python_version("latest", anchor='python-version: "3.12"')]),
        "a source line the checkout lacks": raw_input(
            ci=ci_readable("linux", "macos"),
            candidates=[python_version("3.12", anchor='python-version: "3.99"')]),
        "failed amd64 evidence": mixed_raw(
            versions=("3.12",), amd64={"source": source(anchor="not in the file")}),
    }

@pytest.mark.parametrize("name", list(_linux_before_guest_cases()))
def test_mixed_resolution_preserves_linux_before_guest_refusals(name):
    mixed = _linux_before_guest_cases()[name]
    linux_only = {**mixed, "ci": ci_readable("linux")}

    result = resolve(mixed, files=matrix_files())

    assert isinstance(result, Refused)
    assert result == resolve(linux_only, files=matrix_files())
    assert gate_suite.refusal_case_text(result) == gate_suite.refusal_case_text(
        resolve(linux_only, files=matrix_files()))

def test_mixed_resolution_refuses_the_linux_fault_before_a_guest_fault():
    files = without_guest_table("python")
    both_faulty = mixed_raw(languages=("python",), versions=("3.12",))
    both_faulty["candidates"] = [candidate("python", tag=None)]
    assert resolve(both_faulty, files=files).case is RefusalCase.UNDETERMINED_VERSION

    with_linux_fine = resolve(mixed_raw(versions=("3.12",)), files=files)
    assert with_linux_fine.case is RefusalCase.NO_GUEST_DEFAULT
    assert with_linux_fine.languages_without_default == ("python",)
    assert with_linux_fine == resolve(
        {**mixed_raw(versions=("3.12",)), "ci": ci_readable("macos")}, files=files)

def test_mixed_resolution_with_no_resolved_language_refuses_as_linux_does():
    files = matrix_files()
    files.tracked = ["notes.txt"]
    result = resolve({**no_language_input(), "ci": ci_readable("linux", "macos")}, files=files)
    assert result.case is RefusalCase.NO_CONTAINER_DEFAULT
    assert result.languages_without_default == ()

def test_amd64_evidence_changes_the_linux_architecture_only():
    result = resolve(mixed_raw(amd64={"source": source(anchor="runs-on: ubuntu-latest")}),
                     files=matrix_files())
    assert [cell.architecture for cell in result.targets] == [
        Architecture.AMD64, Architecture.AMD64, None]

def test_mixed_resolution_retains_override_and_runner_precedence():
    mixed = mixed_raw()

    def outcome(raw, *, record=None, owners_ask=False):
        return gate_suite.resolve_environment(
            _parse(raw, record, matrix_files()), owners_ask=owners_ask)

    assert outcome(mixed, owners_ask=True).owners_mac_cause is OwnersMacCause.OWNERS_ASK
    assert outcome({**mixed, "ci": CI_NONE}).owners_mac_cause is OwnersMacCause.NO_CI
    assert outcome({**mixed, "ci": CI_UNREADABLE}).case is RefusalCase.UNREADABLE_CI
    assert outcome({**mixed, "ci": {"finding": "readable", "runners": []}}).case is (
        RefusalCase.UNREADABLE_CI)

    def decided_by(override):
        return outcome({**mixed, "decisions": {"override": override, "amd64": None}})

    assert decided_by(container_override(image="python", tag="3.13")) == container("python", "3.13")
    assert decided_by(guest_override()).kind is EnvironmentKind.MACOS_GUEST
    assert decided_by(guest_override()).ci_version is None
    assert decided_by(mac_decision()).owners_mac_cause is OwnersMacCause.PRODUCT_DECISION
    assert decided_by({"environment": "neither", "source": source(anchor="jobs:")}).case is (
        RefusalCase.DECISIONS_RULE_OUT_BOTH)

    assert outcome(mixed, record=record_of(nfdr(CONTAINER_ENTRY))) == container(
        "docker.io/library/python", "3.13")
    assert outcome(mixed, record=record_of(nfdr(OWNERS_MAC_ENTRY))).owners_mac_cause is (
        OwnersMacCause.PRODUCT_DECISION)
    assert outcome(mixed, record=record_of(nfdr(OWNERS_MAC_ENTRY, CONTAINER_ENTRY))).case is (
        RefusalCase.CONFLICTING_DECISIONS)

    windows = {"finding": "readable", "runners": [runner("linux"), runner("macos"),
                                                  runner("windows")]}
    assert outcome({**mixed, "ci": windows}).case is RefusalCase.OTHER_PLATFORM

def test_macos_only_and_linux_only_matrices_keep_their_shape():
    versions = [python_version(version) for version in THREE_VERSIONS]
    guest = resolve(raw_input(ci=ci_readable("macos"), candidates=versions), files=matrix_files())
    assert guest.kind is EnvironmentKind.MACOS_GUEST and guest.ci_version is None

    linux = resolve(raw_input(candidates=versions), files=matrix_files())
    assert cell_labels(linux) == [(EnvironmentKind.CONTAINER, version)
                                  for version in THREE_VERSIONS]
    assert all(cell.ci_version is None for cell in linux.targets)

MIXED_DETAIL = ("the product's gates run in a container for each version its CI states and in "
                "the macOS guest at the newest: python:3.11, arm64; python:3.12, arm64; the macOS guest, "
                "toolchain 3.12")

GUEST_FIRST_DETAIL = ("the product's gates run in the macOS guest at the newest version its CI "
                      "states and in a container for each: the macOS guest, toolchain 3.12; "
                      "python:3.11, arm64; python:3.12, arm64")

def test_mixed_check_names_every_cell_without_execution(no_processes):
    linux_first = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    status = linux_first.call({**mixed_raw(), "guest": None})
    assert (status, linux_first.err.getvalue()) == (0, "")
    assert linux_first.out.getvalue() == answer_line(RESOLVES, f"container and macos-guest: "
                                                     f"{MIXED_DETAIL}")

    guest_first = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    assert guest_first.call({**mixed_raw("macos", "linux"), "guest": None}) == 0
    assert guest_first.out.getvalue() == answer_line(RESOLVES, f"macos-guest and container: "
                                                     f"{GUEST_FIRST_DETAIL}")

def test_mixed_check_owes_a_decision_with_todays_detail_and_keeps_failed_amd64(no_processes):
    owed = {
        "swift": (mixed_raw(languages=("swift",), candidates=[]),
                  f"the product's CI runs on Linux, no container default exists for swift, "
                  f"{NO_OVERRIDE_TAIL}"),
        "python and shell": (
            mixed_raw(languages=("python", "shell"), candidates=None),
            "the product's CI runs on Linux, the languages python, shell call for more than one "
            f"container image, {NO_OVERRIDE_TAIL}"),
        "unversioned": (
            raw_input(ci=ci_readable("linux", "macos"),
                      candidates=[candidate("python", tag=None)]),
            "the product's CI runs on Linux, the container version cannot be determined for "
            f"python, {NO_OVERRIDE_TAIL}"),
    }
    for name, (raw, detail) in owed.items():
        harness = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
        status = harness.call({**raw, "guest": None})
        assert harness.out.getvalue() == answer_line(OWES, detail), name
        assert (status, harness.err.getvalue()) == (1, ""), name

    no_guest = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    no_guest.files.files[CORE / PACKET_DIR / "python" / "environment.md"] = PACKET_TEXT[
        "python"].split("\n## In the macOS guest")[0]
    assert no_guest.call({**mixed_raw(versions=("3.12",)), "guest": None}) == 1
    assert no_guest.out.getvalue() == answer_line(
        OWES, "the product's CI runs on macOS, no macOS guest toolchain is named for python, "
        f"{NO_OVERRIDE_TAIL}")

    failed = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    raw = mixed_raw(versions=("3.12",), amd64={"source": source(AMD64_FILE, AMD64_QUOTE)})
    assert failed.call({**raw, "guest": None}) == 1
    assert failed.out.getvalue() == answer_line(DOES_NOT, failed_amd64_text(AMD64_FILE))

def test_versioned_guest_declaration_names_its_toolchain():
    named = gate_suite.Guest("swift-guest", ())
    assert gate_suite.environment_line(guest_cell("3.11"), named) == (
        f"Environment: macos-guest {DASH} swift-guest, toolchain 3.11")
    assert gate_suite.environment_line(guest_cell("3.12"), named) == (
        f"Environment: macos-guest {DASH} swift-guest, toolchain 3.12")
    assert gate_suite.environment_line(guest_cell("3.11"), None) == (
        f"Environment: macos-guest {DASH} {gate_suite.NO_GUEST}, toolchain 3.11")
    assert len({gate_suite.environment_line(cell, named)
                for cell in resolve(mixed_raw(), files=matrix_files()).targets}) == 3

    ordinary = Resolved(EnvironmentKind.MACOS_GUEST, None, None, None, None)
    assert gate_suite.environment_line(ordinary, named) == (
        f"Environment: macos-guest {DASH} swift-guest")
    assert gate_suite.environment_line(ordinary, None) == (
        f"Environment: macos-guest {DASH} {gate_suite.NO_GUEST}")
    assert gate_suite.environment_line(container("python", "3.12"), named) == (
        f"Environment: container {DASH} python:3.12, arm64")

@pytest.mark.parametrize("kind, product_path, product_repo, expected_root", [
    ("relative", ".claude", "/work/instance", f"{WORKTREE}/.claude"),
    ("relative", "/work/instance/products/demo", "/work/instance", f"{WORKTREE}/products/demo"),
    ("fixed", "/work/product-repo", "/work/product-repo", PRODUCT_WORKTREE),
    ("fixed", "/work/product-repo/app", "/work/product-repo", f"{PRODUCT_WORKTREE}/app"),
])
def test_language_inference_reads_the_products_own_tree_not_the_whole_repository(
        kind, product_path, product_repo, expected_root):
    # CP-620: the product's languages are the ones the resolution chain resolves *for the
    # product* — step 3 infers from the tracked files under the product's own tree, not from
    # every file of the repository that holds it (an in-repo product shares it with the instance).
    harness = Harness(kind=kind)
    harness.contract.update(product_path=product_path, product_repo=product_repo)
    asked: list[Path] = []

    def tracked(root: Path) -> list[str]:
        asked.append(Path(root))
        if Path(root) == Path(expected_root):
            return ["hooks/hook.js"]
        return ["core/tools/run.py", "core/launchers/run.sh", "hooks/hook.js"]

    harness.files.tracked_files = tracked
    raw = raw_input(languages=("javascript",))
    raw["languages"] = {"declared": None, "invoked": None}

    harness.run(raw=raw)

    assert asked == [Path(expected_root)]
    assert harness.first_line == f"Environment: container {DASH} node:22, arm64"
