"""Check a package's imports against two rules (design §6).

1. Standard library only: every import is in `sys.stdlib_module_names`
   or in an allowed root (the package itself).
2. Layers point inward: a module in layer i never imports layer j > i.

Both shared/tests and v2/tests use this. It reads source files, so it lives
in infrastructure. It sees static `import` statements only; a dynamic
`importlib.import_module("x")` is not caught.

Each violation is "<path relative to package_dir, posix> imports <name>".
Lists are sorted, with no duplicates.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path


def _imported_names(path: Path, package_dir: Path) -> set[str]:
    """Every dotted module name the file imports, relative imports resolved.

    `from X import a, b` gives X, X.a and X.b, because a or b may be a
    module (`from pkg import application`). A relative import that climbs
    above the package is kept as written (`...x`), so it is reported.
    """
    rel = path.relative_to(package_dir)
    # The package a relative import resolves against: the file's folder.
    # That holds for __init__.py and for plain modules alike.
    package_parts = (package_dir.name, *rel.parts[:-1])
    tree = ast.parse(path.read_bytes(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = node.module or ""
            elif node.level - 1 < len(package_parts):
                parts = package_parts[: len(package_parts) - (node.level - 1)]
                base = ".".join((*parts, node.module) if node.module else parts)
            else:
                names.add("." * node.level + (node.module or ""))
                continue
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names if alias.name != "*")
    return names


def _python_files(package_dir: Path) -> list[Path]:
    # A wrong path must fail loudly: scanning nothing would report no violations.
    if not (package_dir / "__init__.py").is_file():
        raise FileNotFoundError(f"{package_dir} is not a package: no __init__.py")
    return sorted(package_dir.rglob("*.py"))


def stdlib_violations(package_dir: Path, allowed_roots: frozenset[str]) -> list[str]:
    """Imports that are neither standard library nor under an allowed root."""
    found: set[str] = set()
    for path in _python_files(package_dir):
        relpath = path.relative_to(package_dir).as_posix()
        for name in _imported_names(path, package_dir):
            root = name if name.startswith(".") else name.split(".")[0]
            if root not in sys.stdlib_module_names and root not in allowed_roots:
                found.add(f"{relpath} imports {root}")
    return sorted(found)


def layer_violations(package_dir: Path, layers: tuple[str, ...]) -> list[str]:
    """Imports from a layer to a layer further out.

    `layers` runs from the innermost (index 0) outward. Files directly in
    the package root, and in folders that are not layers, are not checked.
    """
    pkg = package_dir.name
    found: set[str] = set()
    for path in _python_files(package_dir):
        rel = path.relative_to(package_dir)
        if len(rel.parts) < 2 or rel.parts[0] not in layers:
            continue
        own = layers.index(rel.parts[0])
        outer = [f"{pkg}.{layer}" for layer in layers[own + 1 :]]
        for name in _imported_names(path, package_dir):
            for target in outer:
                if name == target or name.startswith(target + "."):
                    found.add(f"{rel.as_posix()} imports {target}")
    return sorted(found)
