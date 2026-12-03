"""Layer 6 — no file of the kensaiapp server is below `core/tools/kensai/` in this checkout.

The check the commit hooks run is run here against the index of the checkout this test sits in, so
the tools suite fails while a piece of the server is back, however it was committed. The proofs make
the same call on disposable clones of that checkout.

The check judges this file too, so no line of it begins as an import of the server's package.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kensai.entrypoints.check_server_marks import main

REPO_ROOT = Path(__file__).resolve().parents[3]
PLANTED = "core/tools/kensai/domain/journey/x.py"
UNTRACKED_BYTECODE = (
    "core/tools/kensai/entrypoints/kensaiapp/__pycache__/server.cpython-314.pyc",
    "core/tools/kensai/domain/journey/__pycache__/mcp_stdio.cpython-314.pyc",
)
IDENTITY = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")


def assert_no_server_file(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Fail, with the check's own refusal as the message, when it refuses the index of `root`."""
    if main(["--staged", "--repo", str(root)]) != 0:
        pytest.fail(capsys.readouterr().err, pytrace=False)


def git(folder: Path, *arguments: str) -> None:
    result = subprocess.run(["git", *arguments], cwd=folder, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def write(root: Path, path: str, content: bytes) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A clone of this checkout that copies no object and checks out no file.

    Its index is filled from its last commit, so the check judges a whole tree.
    """
    root = tmp_path / "clone"
    git(tmp_path, "clone", "--quiet", "--shared", "--no-checkout", str(REPO_ROOT), str(root))
    git(root, "read-tree", "HEAD")
    return root


def test_no_server_file_is_below_core_tools_kensai(capsys):
    assert_no_server_file(REPO_ROOT, capsys)


def test_the_check_fails_on_a_clone_holding_a_planted_file(clone, capsys):
    write(clone, PLANTED, b"NEW = 1\n")
    git(clone, "add", PLANTED)
    git(clone, *IDENTITY, "commit", "--quiet", "--no-verify", "-m", "plant a server file")

    with pytest.raises(pytest.fail.Exception) as failure:
        assert_no_server_file(clone, capsys)

    assert f"{PLANTED}: sits in core/tools/kensai/domain/journey/" in failure.value.msg.splitlines()


def test_the_check_passes_on_a_clone_holding_untracked_bytecode(clone, capsys):
    for path in UNTRACKED_BYTECODE:
        write(clone, path, b"\x00bytecode")

    assert_no_server_file(clone, capsys)
