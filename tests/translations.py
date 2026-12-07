"""Every piece of text `snipux/` passes to `i18n.tr` and `i18n.ntr`, found by
reading the source rather than running it, for test_i18n_catalogs.py.

Run as `python -m tests.translations` to print what each catalog lacks and
what it holds that nothing asks for any more.
"""

from __future__ import annotations

import ast
import json
import string
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGS = ROOT / "snipux" / "i18n" / "catalogs"


@dataclass(frozen=True)
class Call:
    """One `tr(...)` or `ntr(...)`. `text` is the catalog key -- for `ntr`,
    the singular -- and is None where the first argument is not a literal;
    `plural` is `ntr`'s English plural."""

    where: str
    kind: str
    text: str | None
    plural: str | None = None


def _kind(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name) and func.id in ("tr", "ntr"):
        return func.id
    is_module = isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
    if is_module and func.value.id == "i18n" and func.attr in ("tr", "ntr"):
        return func.attr
    return None


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _calls_in(path: Path) -> list[Call]:
    found = []
    where = path.relative_to(ROOT).as_posix()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or (kind := _kind(node.func)) is None:
            continue
        args = [*node.args, None, None]
        text = _literal(args[0])
        plural = _literal(args[1]) if kind == "ntr" else None
        if kind == "ntr" and plural is None:
            text = None
        found.append(Call(f"{where}:{node.lineno}", kind, text, plural))
    return found


def calls() -> list[Call]:
    return [
        call
        for path in sorted((ROOT / "snipux").rglob("*.py"))
        if "i18n" not in path.relative_to(ROOT / "snipux").parts[:1]
        for call in _calls_in(path)
    ]


def placeholders(text: str) -> set[str]:
    return {name for _lit, name, _spec, _conv in string.Formatter().parse(text) if name}


def catalog(language: str) -> dict:
    return json.loads((CATALOGS / f"{language}.json").read_text(encoding="utf-8"))


def keys() -> dict[str, Call]:
    """Each literal asked for, once, with the first place that asks."""
    found: dict[str, Call] = {}
    for call in calls():
        if call.text is not None:
            found.setdefault(call.text, call)
    return found


if __name__ == "__main__":
    from snipux.i18n import TRANSLATED

    wanted = keys()
    for code in TRANSLATED:
        entries = catalog(code)
        missing = [key for key in wanted if key not in entries]
        stale = [key for key in entries if key not in wanted]
        print(f"{code}: {len(entries)} entries, {len(missing)} missing, {len(stale)} stale")
    print(f"{len(wanted)} texts asked for")
