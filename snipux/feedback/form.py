"""The new-issue links for the issue forms in `.github/ISSUE_TEMPLATE/`.

Pure: it builds strings and sends nothing. GitHub fills a form's field in
from the query parameter named after that field's `id`, so the names here
must match the ids in `bug.yml`.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlencode

NEW_ISSUE_URL = "https://github.com/CydoEntis/snipux/issues/new"
BUG_FORM = "bug.yml"
IDEA_FORM = "idea.yml"

# GitHub answers a longer new-issue URL with an error page, and some
# browsers truncate well before the 32 KB they nominally allow.
URL_BUDGET = 6000

# `bug.yml`'s field ids.
VERSION = "version"
OS = "os"
SESSION = "session"
SYSTEM = "system"
CRASH_LOG = "crash-log"

# `bug.yml`'s OS and session choices, spelt exactly as there.
WINDOWS_11 = "Windows 11"
WINDOWS_10 = "Windows 10"
GNOME = "Ubuntu/GNOME"
KDE_PLASMA = "KDE Plasma"
HYPRLAND = "Hyprland"
OTHER_LINUX = "Other Linux"
WAYLAND = "Wayland"
X11 = "X11"
NO_SESSION = "n.a."

# Between the crash log and snipux.log in the one log field.
NOTES_HEADING = "=== snipux.log ===\n"
# How much of the room snipux.log may take when there is a crash log too:
# the traceback is the part a report cannot do without.
_NOTES_SHARE = 3


@dataclass(frozen=True)
class ThisComputer:
    """What a bug report always has to ask for. `os` and `session` are one
    of the form's choices, or empty when none fits."""

    version: str
    os: str
    session: str
    system: str


def bug_report_url(
    computer: ThisComputer, crash_log: str = "", notes: str = "",
    budget: int = URL_BUDGET,
) -> str:
    """The bug form, filled in with `computer` and as much of the end of
    `crash_log`, then of `notes`, as still fits in `budget` characters."""
    fields = {
        "template": BUG_FORM, VERSION: computer.version, OS: computer.os,
        SESSION: computer.session, SYSTEM: computer.system,
    }
    fields = {name: value for name, value in fields.items() if value}
    room = budget - len(_url(fields)) - len(f"&{CRASH_LOG}=")
    log = _log_field(crash_log, notes, room)
    if log:
        fields[CRASH_LOG] = log
    return _url(fields)


def idea_url() -> str:
    return _url({"template": IDEA_FORM})


def _log_field(crash_log: str, notes: str, room: int) -> str:
    """The end of `crash_log`, then the end of `notes` under its heading,
    in `room` characters of URL. With both, the notes get a third at most."""
    notes_part = ""
    if notes.strip():
        notes_room = room // _NOTES_SHARE if crash_log.strip() else room
        tail = log_tail(notes, notes_room - _encoded_len(NOTES_HEADING))
        notes_part = NOTES_HEADING + tail if tail else ""
        room -= _encoded_len(notes_part)
    crash_part = log_tail(crash_log, room) if crash_log.strip() else ""
    return crash_part + notes_part


def log_tail(text: str, room: int) -> str:
    """The last whole lines of `text` whose URL-encoded length fits in
    `room`. Cut on a line boundary so the newest entry -- the traceback --
    is never half a line; empty when not even the last line fits."""
    kept: list[str] = []
    used = 0
    for line in reversed(text.splitlines()):
        cost = _encoded_len(line + "\n")
        if used + cost > room:
            break
        kept.append(line)
        used += cost
    return "".join(line + "\n" for line in reversed(kept))


def _encoded_len(text: str) -> int:
    return len(quote(text, safe=""))


def _url(fields: dict[str, str]) -> str:
    return NEW_ISSUE_URL + "?" + urlencode(fields, quote_via=quote)
