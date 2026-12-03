"""Tests for journey_moves that read the repository's own files: the module's own source, and the
real `launcher.md` of every move this repository declares.

The tests that read nothing real are in `unit/test_journey_moves.py`.
"""

from __future__ import annotations

import ast

from kensai_mcp.adapters.journey import DiskLauncherDeclarations
from kensai_mcp.domain.journey.journey_moves import MOVES, declared_moves
from server_test_support import DOMAIN_DIR, REPO_ROOT

MOVES_MODULE = DOMAIN_DIR / "journey_moves.py"


def test_the_moves_module_names_no_michi_agari_and_no_longer_leaves_product_fdr_out():
    # Layer 2: reads the module's own source file, which is a real file.
    source = MOVES_MODULE.read_text(encoding="utf-8")
    docstring = ast.get_docstring(ast.parse(source)) or ""

    assert "michi_agari" not in source
    assert "product-fdr is not among" not in " ".join(docstring.split())


def test_the_moves_module_says_the_list_is_closed_and_only_an_edit_to_it_changes_the_moves():
    # Layer 2: reads the module's own source file, which is a real file.
    docstring = ast.get_docstring(ast.parse(MOVES_MODULE.read_text(encoding="utf-8"))) or ""
    words = " ".join(docstring.split())

    assert "The list is closed" in words
    assert "the owner's to change" in words
    assert "only by an edit to the list" in words


def test_every_move_of_this_repository_is_declared_and_none_is_left_out():
    result = declared_moves(DiskLauncherDeclarations(REPO_ROOT), MOVES)

    assert result.left_out == ()
    assert [declaration.skill for declaration in result.moves] == [move.skill for move in MOVES]
