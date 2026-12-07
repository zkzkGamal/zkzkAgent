"""The rules the v2 runtime follows (CLAUDE.md §2, design §7)."""

import pathlib

from zkzk_shared.infrastructure.import_rules import layer_violations, stdlib_violations

PKG = pathlib.Path(__file__).resolve().parents[1] / "src" / "linux_ai"


def test_v2_runtime_imports_only_stdlib_and_shared():
    assert (PKG / "__init__.py").is_file()  # a wrong path would scan nothing and pass
    assert stdlib_violations(PKG, frozenset({"linux_ai", "zkzk_shared"})) == []


def test_v2_layers_point_inward():
    assert (PKG / "__init__.py").is_file()
    assert layer_violations(PKG, ("domain", "application", "infrastructure", "interfaces")) == []
