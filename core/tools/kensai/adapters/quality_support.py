"""Build a reproducible allowlisted zipapp, retaining every production source byte.

Python zip execution: https://docs.python.org/3/library/zipapp.html
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import zipfile

from kensai.ports.code_quality import PORTABLE_MODULES
from kensai.ports.quality_support import QualitySource, QualityTarget, SupportCollision


class LocalQualitySource(QualitySource):
    def __init__(self, *, core: Path) -> None:
        self._core = core

    def _bundle(self) -> bytes:
        contents = {name: (self._core / "tools" / name).read_bytes() for name in PORTABLE_MODULES}
        contents["__main__.py"] = (
            b"from kensai.entrypoints.code_quality import main\nraise SystemExit(main())\n")
        contents["bundle.json"] = json.dumps({"version": "1.0.0", "modules": {
            name: sha256(content).hexdigest() for name, content in contents.items()}}).encode()
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in sorted(contents.items()):
                entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(entry, content)
        return output.getvalue()

    def render(
        self, roots: tuple[tuple[str, tuple[str, ...]], ...]
    ) -> tuple[tuple[str, bytes], ...]:
        templates = self._core / "templates/code-quality"
        manifest = json.loads((templates / "tools.json").read_text())
        # The default that ships with core is the product's configuration, less its languages and
        # with the manifest the product receives beside it.
        configuration = {
            **json.loads((templates / "code-quality.json").read_text()),
            "language_roots": dict(roots),
            "tools_manifest": "code-quality-tools.json",
        }
        shellmetrics = manifest["tools"]["shellmetrics"]
        installation = self._installation(templates, manifest)
        mac_installation = self._mac_installation(templates, manifest)
        prerequisites = "\n".join(f"| {name} | {tool['version']} | {name} |"
            for name, tool in sorted({**manifest["tools"], **manifest["runtimes"]}.items()))
        instructions = (templates / "instructions.md").read_text().format(
            prerequisites=prerequisites, environment="Linux x86_64", installation=installation,
            mac_installation=mac_installation)
        instructions = instructions.replace("| shellmetrics | 0.5.0 | shellmetrics |",
            "| shellmetrics | 0.5.0 with a local quoted-data correction | "
            "function size and cyclomatic complexity, bundled in tools/code_quality.pyz |")
        instructions = instructions.replace(
            "Install prerequisites for", self._provenance(shellmetrics) + "Install prerequisites for",
            1)
        workflow = (
            (templates / "workflow.yml")
            .read_text()
            .replace(
                "INSTALLATION", "\n".join("          " + line for line in installation.splitlines())
            )
            .replace("CI_IMAGE", manifest["ci_image"])
        )
        return tuple(sorted({"tools/code_quality.pyz": self._bundle(),
            "code-quality.json": (json.dumps(configuration, indent=2) + "\n").encode(),
            "code-quality-tools.json": (json.dumps(manifest, indent=2) + "\n").encode(),
            "docs/code-quality.md": instructions.encode(),
            ".github/workflows/code-quality.yml": workflow.encode()}.items()))


    def _installation(self, templates: Path, manifest: dict) -> str:
        installation = (templates / "prerequisites.sh").read_text()
        tokens = {}
        for prefix, name in (("SCC", "scc"), ("RCA", "rust-code-analysis"),
                             ("SC", "shellcheck")):
            tool = manifest["tools"][name]
            archive = tool["archives"]["Linux_x86_64"]
            tokens.update({prefix + "_URL": archive["url"], prefix + "_HASH": archive["sha256"],
                           prefix + "_VERSION": tool["version"]})
        tokens.update({"PYTHON_URL": manifest["runtimes"]["python"]["archive"]["url"],
            "PYTHON_HASH": manifest["runtimes"]["python"]["archive"]["sha256"],
            "NODE_URL": manifest["runtimes"]["node"]["archive"]["url"],
            "NODE_HASH": manifest["runtimes"]["node"]["archive"]["sha256"],
            "LIZARD_VERSION": manifest["tools"]["lizard"]["version"],
            "JSCPD_VERSION": manifest["tools"]["jscpd"]["version"],
            "JSCPD_INTEGRITY": manifest["tools"]["jscpd"]["npm_integrity"],
            "JSCPD_PLATFORM_INTEGRITY": manifest["tools"]["jscpd"]["platform_packages"][
                "linux-x64-gnu"]["npm_integrity"]})
        for token, value in tokens.items():
            installation = installation.replace(token, value)
        return installation

    @staticmethod
    def _mac_installation(templates: Path, manifest: dict) -> str:
        """The macOS on Apple silicon commands: the pinned archives where the analyzer publishes
        one, and the pinned package or crate where it does not."""
        installation = (templates / "prerequisites-macos.sh").read_text()
        tools = manifest["tools"]
        tokens = {"RCA_VERSION": tools["rust-code-analysis"]["version"],
            "LIZARD_VERSION": tools["lizard"]["version"],
            "JSCPD_VERSION": tools["jscpd"]["version"],
            "JSCPD_INTEGRITY": tools["jscpd"]["npm_integrity"],
            "JSCPD_PLATFORM_INTEGRITY": tools["jscpd"]["platform_packages"][
                "darwin-arm64"]["npm_integrity"]}
        for prefix, name in (("SCC", "scc"), ("SC", "shellcheck")):
            archive = tools[name]["archives"]["Darwin_arm64"]
            tokens.update({prefix + "_URL": archive["url"], prefix + "_HASH": archive["sha256"],
                           prefix + "_VERSION": tools[name]["version"]})
        for token, value in tokens.items():
            installation = installation.replace(token, value)
        return installation

    @staticmethod
    def _provenance(shellmetrics: dict) -> str:
        return (
            "ShellMetrics ships inside tools/code_quality.pyz as pinned upstream source with a "
            "local correction for quoted data, so it is not installed. Running ShellMetrics "
            "unmodified means passing the hash-verified bundled script to Bash unchanged during "
            "analysis.\n\n"
            f"Source revision: {shellmetrics['source_revision']}\n\n"
            f"Upstream source: {shellmetrics['source']}, "
            f"SHA-256 {shellmetrics['upstream_sha256']}\n\n"
            f"Local correction: Git blob {shellmetrics['patch_source_revision'].split(':')[1]}, "
            f"SHA-256 {shellmetrics['patch_sha256']}\n\n"
            f"Bundled script: SHA-256 {shellmetrics['sha256']}\n\n")


class LocalQualityTarget(QualityTarget):
    def __init__(self, *, root: Path) -> None:
        self._root = root

    def _destination(self, path: str) -> Path:
        destination = (self._root / path).resolve()
        if not destination.is_relative_to(self._root.resolve()):
            raise SupportCollision(f"Cannot install code-quality support: outside product: {path}")
        return destination

    def read(self, path: str) -> bytes | None:
        destination = self._destination(path)
        return destination.read_bytes() if destination.exists() else None

    def write(self, path: str, content: bytes) -> None:
        destination = self._destination(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(content)
