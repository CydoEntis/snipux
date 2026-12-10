"""Finishing a request that was sent to the resident: what to say when it did
not answer, and opening the editor here when it cannot."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from snipux import handoff
from snipux.app.transport import Delivery
from snipux.app.windows import present


def report_delivery(delivery: Delivery) -> int:
    """Finish a request only the resident can act on, saying so in the
    terminal it was typed in when it did not."""
    if delivery is Delivery.ACKNOWLEDGED:
        return 0
    if delivery is Delivery.NO_ANSWER:
        print(handoff.BUSY_MESSAGE, file=sys.stderr)
        return 0
    if delivery is Delivery.IGNORED:
        print(
            "snipux: the Snipux that is already running is an older version and "
            "does not understand this. Quit it from the tray and start it again "
            "to finish updating.",
            file=sys.stderr,
        )
        return 1
    print("snipux: the Snipux that was running stopped. Try again.", file=sys.stderr)
    return 1


def after_delivery(delivery: Delivery, *, path: Path | None = None) -> int:
    """Finish an editor request a resident was sent. Only a resident that
    hung up, or could not be reached, means opening the editor here: one
    that is busy has the request, and a second editor would be a duplicate.
    """
    if delivery is Delivery.ACKNOWLEDGED:
        return 0
    if delivery is Delivery.NO_ANSWER:
        print(handoff.BUSY_MESSAGE, file=sys.stderr)
        return 0
    return _open_editor_here(path=path, older=delivery is Delivery.IGNORED)


def _open_editor_here(*, path: Path | None = None, older: bool) -> int:
    """Open the editor window in this process, because the resident will not: it
    is a Snipux from before the editors (`older`), left running by an
    upgrade, which dropped the request without a word -- or it went away
    between this launch finding it and asking it.

    Here rather than only telling the user to restart, because a launcher
    that opens its window is better than one that explains why it did not
    -- and an editor needs nothing the resident owns. The window is
    standalone: when it closes this process ends, and the old resident
    keeps the tray and the shortcut until it is restarted.
    """
    from snipux.editor import EditorWindow

    if older:
        message = (
            "snipux: the Snipux that is already running is an older version, so "
            "this editor opened on its own. Quit Snipux from the tray and start "
            "it again to finish updating."
        )
    else:
        message = "snipux: could not reach the running Snipux, so this editor opened on its own."
    print(message, file=sys.stderr)
    window = EditorWindow()
    if path is not None:
        window.open_path(path)
    present(window)
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(True)
    return app.exec()
