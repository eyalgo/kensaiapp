"""`DeclaredProductHome` over real project cards and real git repositories under `tmp_path`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import development_path
import pytest

from kensai.adapters.product_home import DeclaredProductHome
from kensai.ports.product_home import ProductHome, ProductHomeError


@pytest.fixture
def instance(tmp_path):
    return repository(tmp_path / "instance")


def repository(path: Path) -> Path:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path.resolve()


def home(user_home: Path | None = None) -> DeclaredProductHome:
    return DeclaredProductHome(
        repos=development_path.GitRepos(development_path.Git()),
        user_home=str(user_home) if user_home else None,
    )


def card(product_path: str) -> str:
    return f"# Project Context\n\n**Product path:** {product_path}   <!-- where it lives -->\n"


def test_it_is_a_product_home_port():
    assert isinstance(home(), ProductHome)


def test_a_product_inside_the_instance_has_no_repository_of_its_own(instance):
    assert home().repository(instance, card("products/demo")) is None


def test_an_absolute_path_into_the_instance_is_inside_the_instance(instance):
    (instance / "products").mkdir()

    assert home().repository(instance, card(str(instance / "products"))) is None


def test_a_product_in_its_own_repository_is_answered_by_its_root(instance, tmp_path):
    product = repository(tmp_path / "product")
    (product / "package").mkdir()

    assert home().repository(instance, card(str(product / "package"))) == product


def test_a_path_under_the_users_home_is_found_there(instance, tmp_path):
    product = repository(tmp_path / "product")

    assert home(tmp_path).repository(instance, card("~/product")) == product


@pytest.mark.parametrize(
    "text", ["# a card that names no product\n", card("/nowhere/that/is/there")]
)
def test_a_product_that_cannot_be_placed_raises_with_the_reason(instance, text):
    with pytest.raises(ProductHomeError) as raised:
        home().repository(instance, text)

    assert "**Product path:**" in str(raised.value)
