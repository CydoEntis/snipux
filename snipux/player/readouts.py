"""How the edit stands, as the window says it: in the title bar and in the
footer."""

from __future__ import annotations

from PySide6.QtCore import QSize

from .. import setup_desktop
from ..annotate import FooterStatus
from .edit import Edit
from .times import format_tenths
from ..i18n import tr


def title_detail(edit: Edit, size: QSize) -> str:
    detail = []
    if not size.isEmpty():
        detail.append(f"{size.width()} × {size.height()}")
    # The file's own rate, read from its metadata, not the rate Snipux
    # records at: a 60 fps recording labelled "30 fps" contradicts the
    # exporter, which already honours the real one.
    detail.append(f"{edit.trim.fps:g} fps")
    detail.append(format_tenths(edit.trim.duration))
    return " · ".join(detail)


def status_text(edit: Edit) -> str:
    if not edit.saved:
        return tr("Edited — not exported")
    if edit.last_export is not None:
        # Stays up, rather than giving way to a bare "Saved" after a few
        # seconds: the name is the only thing that says the edit went to a
        # new file and where.
        return tr("Exported to {name}", name=edit.last_export.name)
    return tr("Not changed")


def say_where(status: FooterStatus, edit: Edit, wanted: str) -> None:
    """What was exported, and until then the original: that it is as it was,
    or where the one exporting as `wanted` would write goes."""
    changed = "" if edit.saved else tr("Changes not exported yet")
    if edit.last_export is not None:
        status.stands(edit.last_export, word=tr("Exported to"), written=True)
    elif edit.saved:
        status.stands(edit.path, word=tr("Opened from"))
    elif setup_desktop.load_ask_where_to_export():
        status.stands(edit.path, word=tr("Original untouched in"), changed=changed)
    else:
        status.stands(
            edit.destination(wanted), word=tr("Exports to"), changed=changed,
            move=tr("Change folder…"),
        )


def unplayable_reason(edit: Edit, message: str) -> str:
    # Qt reports a zero-byte file as "Could not open file", which sounds
    # like a permissions problem. An empty file is a recording that
    # never got any frames written, and saying so ends the hunt.
    try:
        empty = edit.path is not None and edit.path.stat().st_size == 0
    except OSError:
        empty = False
    if empty:
        return tr(
            "This recording is empty: nothing was saved to it, so there is nothing "
            "to play or trim"
        )
    return tr("Could not play this file: {message}", message=message)
