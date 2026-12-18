"""The library stands alone: a workflow environment installs it without science or beliefs."""
from __future__ import annotations

import ast
import sys
import tomllib
from pathlib import Path

import science_crosswalk

PACKAGE = Path(science_crosswalk.__file__).parent
ALLOWED = {"refs", "science_crosswalk"}


def imported_roots(path: Path) -> set[str]:
    roots = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name} uses a relative import"
            roots.add((node.module or "").split(".")[0])
    return roots


def test_the_library_imports_only_the_standard_library_and_refs():
    modules = sorted(PACKAGE.rglob("*.py"))
    assert len(modules) >= 10
    for module in modules:
        outside = imported_roots(module) - ALLOWED - set(sys.stdlib_module_names)
        assert not outside, f"{module.name} imports {sorted(outside)}"


def test_the_library_has_no_network_or_claim_writing_module():
    forbidden = {"socket", "urllib", "http", "ssl", "subprocess", "ftplib", "requests", "beliefs", "science", "nodes"}
    for module in sorted(PACKAGE.rglob("*.py")):
        assert not imported_roots(module) & forbidden, module.name


def test_the_declared_dependency_is_refs_alone_and_every_export_exists():
    project = tomllib.loads((PACKAGE.parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == ["verifiably-refs"]
    assert science_crosswalk.__all__ == sorted(science_crosswalk.__all__)
    assert all(hasattr(science_crosswalk, name) for name in science_crosswalk.__all__)
