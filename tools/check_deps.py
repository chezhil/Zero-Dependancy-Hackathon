"""Prove the project imports nothing outside the standard library.

Parses every .py file in the repository, collects each top-level module it
imports, and checks the set against ``sys.stdlib_module_names``. Exits 1 if
anything outside the standard library turns up, so it works as a CI gate.
"""

import ast
import pathlib
import sys


def imported_modules(root: pathlib.Path) -> set[str]:
    names: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return names


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    names = imported_modules(root)
    external = sorted(n for n in names if n not in sys.stdlib_module_names and n != "src")

    print(f"{len(names)} top-level modules imported:")
    for name in sorted(names):
        print(f"  {name}")
    print()
    if external:
        print(f"FAIL: not in the standard library: {', '.join(external)}")
        return 1
    print("PASS: every import resolves to the Python standard library.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
