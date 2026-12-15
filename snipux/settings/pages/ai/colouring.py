"""Code as rich text for a label: JSON's keys, values and punctuation each
in a colour of their own, and a shell line's program picked out. No
widgets."""

from __future__ import annotations

import html
import re

from ...kit import palette

KEY = "#D5DAE0"
PUNCTUATION = "#7D848E"

# A JSON string, then whether a colon follows it (a key) or not (a value).
_JSON_TOKEN = re.compile(r'("(?:[^"\\]|\\.)*")(\s*:)?|([{}\[\],:])')


def as_html(text: str, kind: str) -> str:
    """`kind` is "json", "shell" or anything else for plain."""
    if kind == "json":
        body = _json(text)
    elif kind == "shell":
        body = _shell(text)
    else:
        body = html.escape(text)
    return f"<pre style=\"margin:0; color:{KEY};\">{body}</pre>"


def _json(text: str) -> str:
    out, at = [], 0
    for found in _JSON_TOKEN.finditer(text):
        out.append(html.escape(text[at:found.start()]))
        out.append(_json_piece(found))
        at = found.end()
    out.append(html.escape(text[at:]))
    return "".join(out)


def _json_piece(found: re.Match) -> str:
    string, colon, mark = found.groups()
    if mark is not None:
        return _coloured(mark, PUNCTUATION)
    if colon is not None:
        return _coloured(string, KEY) + _coloured(colon, PUNCTUATION)
    return _coloured(string, palette.accent())


def _shell(text: str) -> str:
    """The program in the accent: up to the first space, or the closing
    quote of a path that holds one."""
    end = text.find('"', 1) + 1 if text.startswith('"') else text.find(" ")
    if end <= 0:
        end = len(text)
    return _coloured(text[:end], palette.accent()) + html.escape(text[end:])


def _coloured(text: str, colour: str) -> str:
    return f'<span style="color:{colour};">{html.escape(text)}</span>'
