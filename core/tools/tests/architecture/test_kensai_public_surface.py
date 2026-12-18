"""The package initializer owns an unchanged empty public surface."""
from pathlib import Path
import runpy


def test_kensai_public_items_are_unchanged():
    initializer = Path(__file__).resolve().parents[2] / "kensai/__init__.py"
    namespace = runpy.run_path(str(initializer))
    public = set(namespace["__all__"]) if "__all__" in namespace else {
        name for name in namespace if not name.startswith("_")
    }
    assert public == set()
