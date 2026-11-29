"""How long the files and functions in `snipux/` are, against the limits in
docs/CODE-STANDARDS.md.

Run as `python -m tests.code_shape` after splitting something, to write down
what is still over: the baseline only ever gets smaller.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = Path(__file__).with_name("code_shape_baseline.json")

MAX_FILE_LINES = 500
MAX_FUNCTION_LINES = 50

# Nothing but values: there is no logic in it to split.
EXEMPT = {"snipux/design/tokens.py"}


def _functions(tree: ast.AST, prefix: str = ""):
    for node in ast.iter_child_nodes(tree):
        named = isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        name = f"{prefix}{node.name}" if named else prefix
        if named and not isinstance(node, ast.ClassDef):
            yield name, node.end_lineno - node.lineno + 1
        yield from _functions(node, f"{name}." if named else prefix)


def oversized() -> dict[str, int]:
    """What is over a limit, and how long it is."""
    over: dict[str, int] = {}
    for path in sorted((ROOT / "snipux").rglob("*.py")):
        name = path.relative_to(ROOT).as_posix()
        if name in EXEMPT:
            continue
        source = path.read_text(encoding="utf-8")
        lines = source.count("\n")
        if lines > MAX_FILE_LINES:
            over[name] = lines
        for function, length in _functions(ast.parse(source)):
            if length > MAX_FUNCTION_LINES:
                over[f"{name}::{function}"] = length
    return over


def baseline() -> dict[str, int]:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    BASELINE.write_text(json.dumps(oversized(), indent=1) + "\n", encoding="utf-8")
