"""Giving the capture overlay the keyboard."""

from __future__ import annotations

import json
import re

from PyQt6.QtCore import QTimer

from .ctl import evaluate


class OverlayFocus:
    """Focusing the overlay, because asking nicely does not.

    Qt's ``activateWindow()`` becomes an xdg-activation request, which
    Hyprland answers by flagging the window urgent and leaving focus
    where it was (``misc:focus_on_activate`` is off by default); the
    overlay's rule opens it ``silent`` as well. Measured on Omarchy: in
    3 of 6 snips the browser behind the overlay kept the keyboard, so
    Esc, Enter and every tool letter went to the page underneath.
    Whether the overlay won depended on whether the pointer happened to
    be over it.

    Every overlay of a snip calls this as it is shown, the one on the
    pointer's monitor last, so only the last widget asked is focused,
    once, when control is back in the event loop.
    """

    # How long to wait for Hyprland to map the overlay before asking for
    # focus again, and how many times to ask. The window exists only once Qt
    # has committed its first frame, a few milliseconds after `show()`.
    _RETRY_MS = 12
    MAX_TRIES = 15

    def __init__(self):
        self._widget = None
        self._scheduled = False
        self._tries = 0

    def take(self, widget) -> None:
        self._widget = widget
        if not self._scheduled:
            self._scheduled = True
            self._tries = 0
            QTimer.singleShot(self._RETRY_MS, self._step)

    def _step(self) -> None:
        widget = self._widget
        if widget is None or not widget.isVisible():
            self._scheduled = False
            return
        selector = json.dumps(f"title:^{re.escape(widget.windowTitle())}$")
        result = evaluate(f"hl.dispatch(hl.dsp.focus({{window={selector}}}))")
        # A window that is not mapped yet is not an error to Hyprland: it
        # exits 0 and prints "window not found".
        missing = (
            result is not None
            and result.returncode == 0
            and "not found" in result.stdout + result.stderr
        )
        self._tries += 1
        if missing and self._tries < self.MAX_TRIES:
            QTimer.singleShot(self._RETRY_MS, self._step)
            return
        self._scheduled = False
        self._widget = None
