"""Staging copies bytes to neutral names, retaining reversible source locations."""
from kensai.adapters.code_quality.filesystem import LocalFiles
from kensai.domain.code_quality.model import SourceFile, Population


def test_staging_preserves_bytes_and_never_uses_source_names_as_commands(tmp_path):
    files = LocalFiles(base=tmp_path)
    source = SourceFile("src/quote' $(touch SENTINEL).mjs", "JavaScript", Population.TEST, b"1\n")
    stage = files.stage((source,))
    assert stage.names == (("source000000.js", source.path),)
    assert files.read(stage.path, "source000000.js") == b"1\n"
    assert not (tmp_path / "SENTINEL").exists()
    assert not (tmp_path / "src").exists()
    files.release(stage)
    from pathlib import Path
    assert not Path(stage.path).exists()


def test_successful_git_inventory_keeps_paths_despite_a_platform_warning(tmp_path):
    from unittest.mock import create_autospec
    from kensai.adapters.code_quality.filesystem import GitInventory
    from kensai.ports.code_quality import Processes, ProcessResult
    process = create_autospec(Processes, spec_set=True, instance=True)
    process.run.return_value = ProcessResult(0, "src/a.py\0tests/a.py\0", "platform warning")
    inventory = GitInventory(root=tmp_path, process=process, git="git")
    assert inventory.tracked_files() == ("src/a.py", "tests/a.py")
