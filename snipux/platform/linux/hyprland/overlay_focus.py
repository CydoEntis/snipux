"""Giving the capture overlay the keyboard."""

from __future__ import annotations

import json
import re

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

from .ctl import evaluate


def has_keyboard() -> bool:
    """Whether any Snipux window has the keyboard, as Qt was told."""
    return QGuiApplication.focusWindow() is not None


def _focus(widget):
    selector = json.dumps(f"title:^{re.escape(widget.windowTitle())}$")
    return evaluate(f"hl.dispatch(hl.dsp.focus({{window={selector}}}))")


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
        self._retake = KeyboardRetake()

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
        result = _focus(widget)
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
        if not missing:
            self._retake.start(widget)


class KeyboardRetake:
    """Asking for the keyboard again until the overlay really has it.

    A menu or dropdown open in another program holds the keyboard for as long
    as it is open: Hyprland names the overlay the active window and goes on
    sending every key to the menu. So Esc closed the menu under the frozen
    picture of it, Hyprland handed the keyboard back to that menu's window,
    and the overlay never heard a key until it was clicked: the second Esc
    went to the program behind.

    Nothing takes the keyboard from an open menu, so the first key still goes
    to it. Once it has closed the next ask succeeds, so the asking goes on
    until Qt reports a key focus -- and stops there, so a window the user
    turns to afterwards on purpose keeps it.
    """

    # When to check that the keyboard really arrived, how often to ask again
    # while it has not, and for how long: a minute, by which time the snip is
    # over or the user has clicked on it, which focuses it too.
    _FIRST_MS = 50
    _EVERY_MS = 250
    MAX_TRIES = 240

    def __init__(self):
        self._widget = None
        self._scheduled = False
        self._tries = 0

    def start(self, widget) -> None:
        self._widget = widget
        self._tries = 0
        if not self._scheduled:
            self._scheduled = True
            QTimer.singleShot(self._FIRST_MS, self._step)

    def _step(self) -> None:
        if self._is_over():
            self._scheduled = False
            self._widget = None
            return
        self._tries += 1
        _focus(self._widget)
        QTimer.singleShot(self._EVERY_MS, self._step)

    def _is_over(self) -> bool:
        return (
            not self._widget.isVisible()
            or has_keyboard()
            or self._tries >= self.MAX_TRIES
        )
