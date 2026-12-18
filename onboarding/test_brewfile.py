"""The Brewfile beside onboarding/doctor.sh, paired with the doctor's inventory, and the doctor's
code-quality analyzers paired with the pins of core/templates/code-quality/tools.json."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_doctor_support import DOCTOR, inventory, quality_installs, quality_pins


# --- the paired Homebrew inventory (CP-913, CP-915, CP-925, CP-926) ------------------------------

BREWFILE = Path(__file__).resolve().parent / "Brewfile"
HOMEBREW_NAME_OF = {"claude": "claude-code"}
DECLARATION = re.compile(r'^(?P<kind>[a-z_]+) "(?P<name>[^"\s]+)"$')
INSTALL_KINDS = ("brew", "cask")
INTENDED_MANIFEST = """\
tap "cirruslabs/cli"
brew "uv"
brew "git"
brew "podman"
brew "cirruslabs/cli/tart"
cask "claude-code"
"""


def doctor_pairs() -> list[tuple[str, str]]:
    """The doctor's `(label, group)` pairs, sourced from the doctor and never copied here."""
    return [(label, group) for group, label, _ in inventory()]


def doctor_brewed() -> set[str]:
    """The code-quality analyzers whose stated install is `brew install <label>`."""
    return {label for label, command in quality_installs().items()
            if command == f"brew install {label}"}


def inventory_problems(
    brewfile: str, pairs: list[tuple[str, str]], brewed: set[str] = frozenset()
) -> list[str]:
    """Every way the Brewfile and the doctor's inventory fail to pair; empty means paired.

    Parses only the literal grammar the Brewfile uses: blank lines, `#` comments, and
    `tap|brew|cask "name"`. Anything else is reported by its line rather than ignored. Every install
    pairs with a required or product label by its last `/` component, `claude` as `claude-code`, or
    with a code-quality label in `brewed`; every such label but `codex` and `chromium` is installed
    exactly once; no optional label is, and no code-quality label outside `brewed`.
    """
    problems: list[str] = []
    taps: list[str] = []
    installs: list[tuple[str, str]] = []
    for raw in brewfile.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = DECLARATION.match(line)
        if match is None or match["kind"] not in (*INSTALL_KINDS, "tap"):
            problems.append(f"unsupported declaration: {line}")
        elif match["kind"] == "tap":
            taps.append(match["name"])
        else:
            installs.append((match["kind"], match["name"]))

    labels = [label for label, _ in pairs]
    for label in sorted({label for label in labels if labels.count(label) > 1}):
        problems.append(f"{label}: repeated in the doctor's inventory")
    installable = {
        HOMEBREW_NAME_OF.get(label, label): label
        for label, group in pairs
        if group in ("required", "product") or (group == "quality" and label in brewed)
    }
    optional = {label for label, group in pairs if group == "optional"}
    seen: dict[str, int] = {}
    for _, name in installs:
        final = name.rsplit("/", 1)[-1]
        seen[final] = seen.get(final, 0) + 1
        if final in optional:
            problems.append(f"{name}: installed, but {final} is an optional tool")
        elif final not in installable:
            problems.append(f"{name}: in the Brewfile, but no doctor tool pairs with it")
    for final, count in seen.items():
        if count > 1:
            problems.append(f"{final}: installed {count} times in the Brewfile")
    for final, label in installable.items():
        if label not in ("codex", "chromium") and final not in seen:
            problems.append(f"{label}: in the doctor's inventory, but {final} is not installed")

    needed = {name.rsplit("/", 1)[0] for _, name in installs if name.count("/") == 2}
    for tap in taps:
        if tap not in needed:
            problems.append(f"tap {tap}: no install entry names it")
    for tap in sorted(needed - set(taps)):
        problems.append(f"tap {tap}: an install entry names it, but it is not declared")
    return problems


def test_gh_is_named_nowhere_in_the_doctor_or_the_install_list() -> None:
    for path in (DOCTOR, BREWFILE):
        assert re.search(r"\bgh\b", path.read_text(), re.IGNORECASE) is None, path.name


def test_brewfile_beside_the_doctor_matches_real_doctor_inventory() -> None:
    assert BREWFILE.is_file(), f"{BREWFILE} does not exist"

    assert inventory_problems(BREWFILE.read_text(), doctor_pairs(), doctor_brewed()) == []


@pytest.mark.parametrize(
    ("manifest", "without", "also", "named"),
    [
        (INTENDED_MANIFEST + 'brew "semgrep"\n', None, None, "semgrep"),
        (INTENDED_MANIFEST + 'brew "gh"\n', None, None, "gh"),
        (INTENDED_MANIFEST.replace('brew "podman"\n', ""), None, None, "podman"),
        (INTENDED_MANIFEST + 'brew "git"\n', None, None, "git"),
        (INTENDED_MANIFEST + 'tap "homebrew/core"\n', None, None, "homebrew/core"),
        (INTENDED_MANIFEST.replace('tap "cirruslabs/cli"\n', ""), None, None, "cirruslabs/cli"),
        (INTENDED_MANIFEST + 'mas "Xcode", id: 497799835\n', None, None,
         'mas "Xcode", id: 497799835'),
        (INTENDED_MANIFEST + 'vscode "ms-python.python"\n', None, None,
         'vscode "ms-python.python"'),
        (INTENDED_MANIFEST + 'cask_args appdir: "~/Applications"\n', None, None,
         'cask_args appdir: "~/Applications"'),
        (INTENDED_MANIFEST, "tart", None, "tart"),
        (INTENDED_MANIFEST, None, ("gh", "product"), "gh"),
    ],
    ids=[
        "an-optional-tool-installed", "gh-installed", "missing-install", "repeated-install",
        "unrelated-tap", "missing-required-tap", "mas-line", "vscode-line", "cask-args-line",
        "doctor-lacks-tart", "doctor-lists-gh",
    ],
)
def test_inventory_check_rejects_unpaired_or_repeated_entries(
    manifest: str, without: str | None, also: tuple[str, str] | None, named: str
) -> None:
    pairs = [pair for pair in doctor_pairs() if pair[0] != without]
    if also:
        pairs.append(also)

    problems = inventory_problems(manifest, pairs)

    assert problems != []
    assert any(named in problem for problem in problems), problems


def test_a_brewed_analyzer_must_be_installed_and_no_other_analyzer_may_be() -> None:
    assert doctor_brewed() == {"scc", "shellcheck"}
    brewed = doctor_brewed()
    with_both = INTENDED_MANIFEST + 'brew "scc"\nbrew "shellcheck"\n'
    assert inventory_problems(with_both, doctor_pairs(), brewed) == []
    without = inventory_problems(INTENDED_MANIFEST + 'brew "scc"\n', doctor_pairs(), brewed)
    assert any("shellcheck" in problem for problem in without), without
    stray = inventory_problems(with_both + 'brew "lizard"\n', doctor_pairs(), brewed)
    assert any("lizard" in problem for problem in stray), stray


def test_inventory_check_accepts_required_tap_and_claude_pairing() -> None:
    assert inventory_problems(INTENDED_MANIFEST, doctor_pairs()) == []
    commented = "# the tools\n\n" + INTENDED_MANIFEST
    assert inventory_problems(commented, doctor_pairs()) == []


# --- the code-quality analyzers -----------------------------------------------------------------

TOOLS_MANIFEST = Path(__file__).resolve().parents[1] / "core/templates/code-quality/tools.json"


def test_each_analyzer_pin_is_the_code_quality_manifests_own() -> None:
    """The doctor's analyzers are the step's: each pinned tool's command at its pinned version, and
    each stated install names that version, or is the Brewfile's."""
    tools = json.loads(TOOLS_MANIFEST.read_text())["tools"]
    pinned = {tool["command"][0]: tool["version"] for name, tool in tools.items()
              if name != "shellmetrics"}
    assert quality_pins() == pinned
    installs = quality_installs()
    assert list(installs) == list(quality_pins())
    for label, command in installs.items():
        assert command == f"brew install {label}" or pinned[label] in command, command
