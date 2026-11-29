"""A filename pattern, and the name it makes."""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from ..design import tokens

# One strftime directive, with the glibc and Windows padding flags.
_DIRECTIVE_RE = re.compile(r"%[-_0^#:]*[A-Za-z%]")

# Offered by Settings until 1.4.1 as a counter and the active window's name,
# neither of which was ever filled in: strftime took them first, as the whole
# date -- with colons, which no Windows file name can hold -- and a weekday
# number. A stored pattern that still has one loses it.
_RETIRED_DIRECTIVES = ("%c", "%w")


def _render_directive(directive: str, moment) -> str:
    if directive == "%%":
        return "%"
    if directive in _RETIRED_DIRECTIVES:
        return ""
    try:
        rendered = moment.strftime(directive)
    except ValueError:
        # Windows' strftime refuses what Linux's passes through.
        return directive
    # What a date expands to must stay part of the name: `%x` is full of
    # slashes and `%X` of colons. A slash typed into the pattern is kept,
    # being how a pattern names a folder of its own.
    return re.sub(r"[/\\:]", "-", rendered)


def preview_filename(folder: str | Path, pattern: str, extension: str = "png") -> str:
    """The full path a snip taken *now* would be written to.

    Rendered live under the pattern field, so the answer to "what will this
    actually produce" is visible while typing rather than after saving.
    """
    moment = datetime.datetime.now()

    def render(template: str) -> str:
        return _DIRECTIVE_RE.sub(
            lambda match: _render_directive(match.group(), moment), template
        ).strip()

    stamped = render(pattern)
    # Nothing left to call the file -- an empty pattern, one that was only a
    # retired token, or one ending in a folder.
    if not stamped.replace("\\", "/").rpartition("/")[2].strip():
        stamped = render(tokens.FILENAME_DEFAULT)
    return str(Path(folder) / f"{stamped}.{extension}")
