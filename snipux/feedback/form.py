"""The address of the feedback page on snipux.com, filled in.

Pure: it builds strings and sends nothing. What Snipux knows goes in the
address's fragment, after `#`, never in its query: a browser does not send
the fragment to the server, so the version, the system line and the log
stay in the browser until the person sends the form. The page reads them
with `URLSearchParams`, so they are encoded the way a form is (a space is
`+`).
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote_plus, urlencode

FEEDBACK_URL = "https://snipux.com/feedback"

# Some browsers cut a long address short well before the 32 KB they
# nominally allow, and with no browser it goes on the clipboard whole.
URL_BUDGET = 6000

# The fragment's fields, as the page reads them.
VERSION = "v"
OS = "os"
SYSTEM = "system"
KIND = "kind"
LOG = "log"

# A crash report is a bug. Send feedback leaves the kind to the person.
BUG = "bug"

# Between the crash log and snipux.log in the one log field.
NOTES_HEADING = "=== snipux.log ===\n"
# How much of the room snipux.log may take when there is a crash log too:
# the traceback is the part a report cannot do without.
_NOTES_SHARE = 3


@dataclass(frozen=True)
class ThisComputer:
    """What a report always has to ask for. `os` is `windows` or `linux`."""

    version: str
    os: str
    system: str


def feedback_url(
    computer: ThisComputer, crash_log: str = "", notes: str = "", *,
    kind: str = "", budget: int = URL_BUDGET,
) -> str:
    """The feedback page, filled in with `computer`, `kind`, and as much of
    the end of `crash_log`, then of `notes`, as still fits in `budget`
    characters."""
    fields = {
        VERSION: computer.version, OS: computer.os, SYSTEM: computer.system, KIND: kind,
    }
    fields = {name: value for name, value in fields.items() if value}
    room = budget - len(_url(fields)) - len(f"&{LOG}=")
    log = _log_field(crash_log, notes, room)
    if log:
        fields[LOG] = log
    return _url(fields)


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
    return len(quote_plus(text, safe=""))


def _url(fields: dict[str, str]) -> str:
    return FEEDBACK_URL + "#" + urlencode(fields)
