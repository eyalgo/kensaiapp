"""Gate fixtures: test_gate_suite_findings_support."""

from __future__ import annotations

import copy
from pathlib import Path
import gate_suite
from gate_suite import Architecture, EnvironmentKind, Resolved


PRODUCT = Path("/work/product")

CORE = Path("/work/core")

PROJECT = "demo"

CI_FILE = ".github/workflows/ci.yml"

PACKET_DIR = "doctrine/engineering/languages"

CI_TEXT = (
    "jobs:\n"
    "  test:\n"
    "    runs-on: ubuntu-latest\n"
    "  build:\n"
    "    runs-on: macos-latest\n"
    "    steps:\n"
    '      - python-version: "3.12"\n'
    "      - node-version: 22\n"
    "      - node-version: 20\n"
    "      - toolchain: 1.85.0\n"
    "      - distribution: ubuntu-24.04\n"
)

def guest_table(tool: str, folder: str = "—") -> str:
    """A packet's `## In the macOS guest` section: the tool its gates run with, and the folder
    that holds it when the guest's own PATH does not."""
    return ("\n## In the macOS guest\n\n| Tool | Folder |\n|---|---|\n"
            f"| `{tool}` | {folder if folder == '—' else f'`{folder}`'} |\n\n"
            "**Guest install:** none\n\n## Next\n")

PROVISIONING = "\n## Provisioning\n\n**Container install:** none\n"

RUST_FOLDER = "/Users/admin/.cargo/bin"

PACKET_TEXT = {
    "python": "Python's gates run in a Linux container on the official Python image.\n"
              + PROVISIONING + guest_table("python3"),
    "javascript": ("JavaScript's gates run on the official Node image.\n" + PROVISIONING
                   + guest_table("node")),
    "typescript": ("TypeScript's gates run on the official Node image.\n" + PROVISIONING
                   + guest_table("node")),
    "rust": ("Rust's gates run on the official Rust image.\n" + PROVISIONING
             + guest_table("cargo", RUST_FOLDER)),
    "shell": ("Shell's gates run on the official Ubuntu image.\n" + PROVISIONING
              + guest_table("bash")),
    "swift": "Swift has no container default.\n" + PROVISIONING + guest_table("swift"),
}

PACKET_ANCHOR = {
    "python": "the official Python image",
    "javascript": "the official Node image",
    "typescript": "the official Node image",
    "rust": "the official Rust image",
    "shell": "the official Ubuntu image",
}

IMAGE = {
    "python": ("python", "3.12", 'python-version: "3.12"'),
    "javascript": ("node", "22", "node-version: 22"),
    "typescript": ("node", "22", "node-version: 22"),
    "rust": ("rust", "1.85.0", "toolchain: 1.85.0"),
    "shell": ("ubuntu", "24.04", "distribution: ubuntu-24.04"),
}

REGISTRY_TEXT = (
    "## The language registry\n\n"
    "| Language | Folder | File extensions |\n"
    "|---|---|---|\n"
    "| JavaScript | javascript | `.js`, `.mjs`, `.cjs` |\n"
    "| Python | python | `.py` |\n"
    "| Rust | rust | `.rs` |\n"
    "| Shell | shell | `.sh` |\n"
    "| Swift | swift | `.swift` |\n"
    "| TypeScript | typescript | `.ts`, `.tsx`, `.mts`, `.cts` |\n\n"
    "## The seven concerns\n\n"
    "| Concern | File |\n|---|---|\n| Toolchain | `toolchain.md` |\n"
)

class FakeFiles:
    """The file collaborator: a dictionary of absolute path to text, and a tracked-file list."""

    def __init__(self, files: dict[Path, str], tracked: list[str] | None = None) -> None:
        self.files = dict(files)
        self.tracked = tracked or []
        self.linked: tuple[Path, Path] | None = None
        self.read: list[Path] = []

    def read_text(self, path: Path) -> str | None:
        self.read.append(path)
        return self.files.get(path)

    def tracked_files(self, root: Path) -> list[str]:
        return list(self.tracked)

    def linked_git_dirs(self, root: Path) -> tuple[Path, Path] | None:
        return self.linked

def standard_files(**extra: str) -> FakeFiles:
    files = {PRODUCT / CI_FILE: CI_TEXT, CORE / PACKET_DIR / "README.md": REGISTRY_TEXT}
    for language, text in PACKET_TEXT.items():
        files[CORE / PACKET_DIR / language / "environment.md"] = text
    for relative, text in extra.items():
        files[PRODUCT / relative] = text
    return FakeFiles(files, tracked=["src/app.py"])

def source(file: str = CI_FILE, anchor: str = "runs-on: ubuntu-latest", root: str = "product"):
    return {"root": root, "file": file, "anchor": anchor}

def runner(platform: str, anchor: str | None = None) -> dict:
    anchors = {"linux": "runs-on: ubuntu-latest", "macos": "runs-on: macos-latest"}
    return {"platform": platform, "source": source(anchor=anchor or anchors.get(platform, "jobs:"))}

def candidate(language: str, **override) -> dict:
    image, tag, tag_anchor = IMAGE[language]
    found = {
        "language": language,
        "image": image,
        "tag": tag,
        "image_source": source(f"{PACKET_DIR}/{language}/environment.md", PACKET_ANCHOR[language],
                               root="core"),
        "tag_source": source(CI_FILE, tag_anchor),
    }
    found.update(override)
    return found

def ci_readable(*platforms: str) -> dict:
    return {"finding": "readable", "runners": [runner(platform) for platform in platforms]}

CI_NONE = {"finding": "none", "inventory": "ls -d .github .gitlab-ci.yml .circleci: no such file"}

CI_UNREADABLE = {"finding": "unreadable", "reason": "an unfamiliar service file"}

PRODUCTS_SHARE = {"host": "/work/products", "guest": "/Volumes/My Shared Files/products"}

INSTANCE_SHARE = {"host": "/work/instance", "guest": "/Volumes/My Shared Files/instance"}

GUEST = {"name": "swift-guest", "shares": [PRODUCTS_SHARE, INSTANCE_SHARE]}

def guest_of(raw: dict | None) -> "gate_suite.Guest | None":
    """The guest a login job of this name and shares starts, as `GuestJob` would read it."""
    if not raw:
        return None
    return gate_suite.Guest(raw["name"], tuple(gate_suite.Share(share["host"], share["guest"])
                                               for share in raw.get("shares", ())))

class FakeGuestJob:
    """The host's login job, standing in for `GuestJob`: `value` is the guest it starts."""

    def __init__(self, guest: "gate_suite.Guest | None" = None) -> None:
        self.value = guest

    def guest(self) -> "gate_suite.Guest | None":
        return self.value

HOST_GUEST = guest_of(GUEST)

def raw_input(ci=None, languages=("python",), override=None, amd64=None, candidates=None,
              guest=None, declared=None) -> dict:
    wanted = list(languages)
    return {
        "languages": {"declared": declared if declared is not None else wanted, "invoked": None},
        "ci": ci if ci is not None else ci_readable("linux"),
        "decisions": {"override": override, "amd64": amd64},
        "candidates": (candidates if candidates is not None
                       else [candidate(name) for name in wanted if name in IMAGE]),
        "guest": guest,
    }

def request_from(raw: dict | None, files: FakeFiles | None = None,
                 guest: "gate_suite.Guest | None" = HOST_GUEST):
    return gate_suite.parse_request(
        copy.deepcopy(raw), files=files or standard_files(), product_checkout=PRODUCT,
        language_root=PRODUCT, core_root=CORE, project=PROJECT, guest_job=FakeGuestJob(guest))

def resolve(raw: dict | None, owners_ask: bool = False, files: FakeFiles | None = None):
    return gate_suite.resolve_environment(request_from(raw, files), owners_ask=owners_ask)

def container(image: str, tag: str, arch: Architecture = Architecture.ARM64) -> Resolved:
    return Resolved(kind=EnvironmentKind.CONTAINER, image=image, tag=tag, architecture=arch,
                    owners_mac_cause=None)

def guest_override() -> dict:
    return {"environment": "macos-guest", "source": source(anchor="jobs:")}

def container_override(**fields) -> dict:
    found = {"environment": "container", "image": "ghcr.io/acme/builder", "tag": "7.1",
             "source": source(anchor="jobs:")}
    found.update(fields)
    return found

def without_guest_table(language: str) -> FakeFiles:
    files = standard_files()
    files.files[CORE / PACKET_DIR / language / "environment.md"] = PACKET_TEXT[language].split(
        "\n## In the macOS guest")[0]
    return files
