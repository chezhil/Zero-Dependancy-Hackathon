"""Prove Rummage imports nothing outside the standard library.

Parses every .py file in the repository, collects each top-level module it
imports, and checks the set against ``sys.stdlib_module_names``. Exits 1 if
anything outside the standard library turns up, so it works as a CI gate.
"""

import ast
import pathlib
import sys


#: Directories whose .py files are corpus data rather than project code.
#: sample/ exists to be searched, not run; scanning it would let a file we
#: never execute decide whether the dependency check passes.
NOT_PROJECT_CODE = {"__pycache__", "sample", ".demo", ".repro"}


def imported_modules(root: pathlib.Path) -> set[str]:
    names: set[str] = set()
    for path in sorted(root.rglob("*.py")):
        if NOT_PROJECT_CODE & set(path.parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return names


#: This project's own package. Listing it among the imports would muddy the
#: claim being made, so it is reported separately rather than silently dropped.
FIRST_PARTY = {"src"}


def main() -> int:
    root = pathlib.Path(__file__).resolve().parent.parent
    names = imported_modules(root)

    first_party = sorted(names & FIRST_PARTY)
    stdlib = sorted(n for n in names - FIRST_PARTY if n in sys.stdlib_module_names)
    external = sorted(n for n in names - FIRST_PARTY if n not in sys.stdlib_module_names)

    print(f"{len(stdlib)} standard-library modules imported:")
    for name in stdlib:
        print(f"  {name}")
    if first_party:
        print()
        print(f"first-party packages: {', '.join(first_party)}")
    print()
    if external:
        print(f"FAIL: third-party imports found: {', '.join(external)}")
        return 1
    print("PASS: no import resolves outside the standard library.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
