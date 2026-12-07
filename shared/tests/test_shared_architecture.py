"""The rules every module in zkzk_shared follows (design §6, rules 1 and 2)."""

import pathlib

import pytest

from zkzk_shared.infrastructure.import_rules import layer_violations, stdlib_violations

PKG = pathlib.Path(__file__).resolve().parents[1] / "src" / "zkzk_shared"
LAYERS = ("domain", "application", "infrastructure")


def make_package(root: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    """Build a tiny package `root/pkg` with the three layers and the given files."""
    pkg = root / "pkg"
    for folder in (pkg, *(pkg / layer for layer in LAYERS)):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "__init__.py").write_text("")
    for relpath, source in files.items():
        (pkg / relpath).write_text(source)
    return pkg


def test_shared_imports_only_stdlib():
    assert stdlib_violations(PKG, frozenset({"zkzk_shared"})) == []


def test_shared_layers_point_inward():
    assert layer_violations(PKG, LAYERS) == []


def test_scanner_catches_third_party_import(tmp_path):
    pkg = make_package(tmp_path, {"domain/a.py": "import requests\n"})
    assert stdlib_violations(pkg, frozenset({"pkg"})) == ["domain/a.py imports requests"]


def test_scanner_catches_outward_imports(tmp_path):
    pkg = make_package(
        tmp_path,
        {"domain/b.py": "from ..infrastructure import x\nfrom pkg import application\n"},
    )
    assert layer_violations(pkg, LAYERS) == [
        "domain/b.py imports pkg.application",
        "domain/b.py imports pkg.infrastructure",
    ]


def test_scanner_allows_inward_imports(tmp_path):
    pkg = make_package(
        tmp_path,
        {"infrastructure/c.py": "from ..domain import d\nimport pkg.application\n"},
    )
    assert layer_violations(pkg, LAYERS) == []


def test_scanner_rejects_a_missing_package(tmp_path):
    # A wrong path must fail loudly, not scan nothing and report no violations.
    (tmp_path / "not_a_package").mkdir()  # a folder without __init__.py
    for path in (tmp_path / "missing", tmp_path / "not_a_package"):
        with pytest.raises(FileNotFoundError):
            stdlib_violations(path, frozenset({"pkg"}))
        with pytest.raises(FileNotFoundError):
            layer_violations(path, LAYERS)
