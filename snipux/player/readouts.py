"""How the edit stands, as the window says it: in the title bar and in the
footer."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QLabel

from ..design import tokens
from ..winchrome import ui_font
from .edit import Edit
from .times import format_clock
from ..i18n import tr

_C = tokens.PlayerColor


class PendingLabel(QLabel):
    """The dot-and-label pending indicator, after the mono detail line.

    Its whole job is to answer "is what I am looking at what is on disk"
    without the user having to look at the footer, so it lives in the title
    bar where a document's dirty mark belongs.
    """

    def __init__(self):
        super().__init__()
        self.setFont(ui_font(11, 400))

    def show_edit(self, edit: Edit) -> None:
        pending = (
            tr("No pending edits") if edit.saved
            else tr("Unsaved edits") if edit.is_drawn_on else tr("Unsaved trim")
        )
        colour = tokens.Win.TEXT_FAINT if edit.saved else _C.DIRTY_FG
        self.setText(f"●  {pending}")
        self.setStyleSheet(f"color: {colour};")


def title_detail(edit: Edit, size: QSize) -> str:
    detail = []
    if not size.isEmpty():
        detail.append(f"{size.width()} × {size.height()}")
    # The file's own rate, read from its metadata, not the rate Snipux
    # records at: a 60 fps recording labelled "30 fps" contradicts the
    # exporter, which already honours the real one.
    detail.append(f"{edit.trim.fps:g} fps")
    detail.append(format_clock(edit.trim.duration))
    return " · ".join(detail)


def status_text(edit: Edit) -> str:
    if not edit.saved:
        return tr("Edited — not exported")
    if edit.last_export is not None:
        # Stays up, rather than giving way to a bare "Saved" after a few
        # seconds: the name is the only thing that says the edit went to a
        # new file and where.
        return tr("Saved to {name}", name=edit.last_export.name)
    return tr("Saved")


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
