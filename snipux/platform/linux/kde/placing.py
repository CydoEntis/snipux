"""A pin or result card where it belongs, and above everything, on Plasma's
Wayland session.

A Wayland client can neither place its own window nor keep it on top -- Qt
drops `WindowStaysOnTopHint` there -- but KWin runs scripts it is handed,
and a script may set any window's `frameGeometry` and `keepAbove`. So the
window is given a title nothing else has, shown, and a script finds it by
that title and this process's id. A window KWin has not mapped yet is not
found, so it is asked again, a few times, as the event loop turns.
"""

from __future__ import annotations

import itertools
import json
import os

from PySide6.QtCore import QRect, QTimer, Qt

from snipux import log
from snipux.capture.geometry import kwin_script

_TITLE = "snipux-kwin-"
_numbers = itertools.count(1)
_TRIES = 10
_RETRY_MS = 50

_SCRIPT = """
var snipuxFound = false;
var snipuxAll = workspace.windowList ? workspace.windowList() : workspace.clientList();
for (var i = 0; i < snipuxAll.length; i++) {
    var w = snipuxAll[i];
    if (w.pid !== %(pid)d || w.caption !== %(title)s) continue;
    w.frameGeometry = {x: %(x)d, y: %(y)d, width: %(width)d, height: %(height)d};
    w.keepAbove = true;
    w.onAllDesktops = true;
    w.skipTaskbar = true;
    w.skipSwitcher = true;
    snipuxFound = true;
}
"""


def script(title: str, rect: QRect) -> str:
    """The script that puts the window called `title` at `rect` (logical,
    virtual-desktop: KWin's own space) and keeps it above."""
    return _SCRIPT % {
        "pid": os.getpid(), "title": json.dumps(title),
        "x": rect.x(), "y": rect.y(), "width": rect.width(), "height": rect.height(),
    }


def show_placed(widget, rect: QRect, run=kwin_script.run) -> None:
    """Show `widget` at `rect`, above everything, as far as KWin allows."""
    title = f"{_TITLE}{next(_numbers)}"
    # A Qt `Tool` window may publish no title, which is all KWin can match.
    widget.setWindowFlags((widget.windowFlags() & ~Qt.WindowType.Tool) | Qt.WindowType.Window)
    widget.setWindowTitle(title)
    # Where is KWin's to say, but the size is the window's own.
    widget.setGeometry(rect)
    widget.show()
    _ask(widget, title, rect, run, _TRIES)


def _ask(widget, title: str, rect: QRect, run, tries: int) -> None:
    try:
        if run(script(title, rect), "snipuxFound") is True:
            return
    except kwin_script.KWinScriptError as problem:
        log.note(f"Note: KWin could not be asked to place {title}: {problem}")
        return
    if tries <= 1:
        log.note(f"Note: KWin did not find {title} to place it")
        return
    QTimer.singleShot(_RETRY_MS, widget, lambda: _ask(widget, title, rect, run, tries - 1))
