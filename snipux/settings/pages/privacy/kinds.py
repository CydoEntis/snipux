"""The three kinds of entry in the hide list, and what each will not take."""

from __future__ import annotations

import re
from typing import NamedTuple

from .... import setup_desktop
from ....i18n import tr


class Kind(NamedTuple):
    section: str        # its name in `hide-list.txt`
    title: str
    note: str
    placeholder: str
    mono: bool = False


KINDS = (
    Kind(
        "words",
        tr("Words to hide"),
        tr("Hidden wherever they appear: your address, your employer, a project codename."),
        tr("Add a word or phrase"),
    ),
    Kind(
        "labels",
        tr("Field names"),
        tr("The value next to one of these is hidden, the way Password already is."),
        tr("Add a field name"),
    ),
    Kind(
        "patterns",
        tr("Patterns"),
        tr("Regular expressions, if you want them. ACME-\\d{6} hides any ACME- badge number."),
        tr("Add a pattern, e.g. ACME-\\d{6}"),
        mono=True,
    ),
)


def complaints(section: str, entries: list[str]) -> list[str]:
    """`validate_hide_list`'s complaints about entries of one section."""
    lists = {name: [] for name in setup_desktop.HIDE_LIST_SECTIONS}
    lists[section] = entries
    return setup_desktop.validate_hide_list(**lists)


def refusal(section: str, draft: str) -> str:
    """Why `draft` cannot be added, or "" when it can."""
    entry = draft.strip()
    if not entry:
        return ""
    # The file would read these back as something other than an entry.
    if entry.startswith("#") or (entry.startswith("[") and entry.endswith("]")):
        return tr("The file would read this as a comment or a heading, so it cannot be added.")
    if section == "patterns" and not _compiles(entry):
        return tr("Not a valid regular expression yet.")
    return "\n".join(complaints(section, [entry]))


def _compiles(pattern: str) -> bool:
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True
