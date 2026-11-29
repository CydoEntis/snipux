"""The player's keys."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence

if TYPE_CHECKING:
    from .window import PlayerWindow

_Key = Qt.Key

# What works with or without the drawing tools open.
_MOVING = {
    _Key.Key_Space: lambda window: window.toggle_play(),
    _Key.Key_Left: lambda window: window.playback.step(-1),
    _Key.Key_Right: lambda window: window.playback.step(1),
    # For while a mark is selected, which the arrows then move.
    _Key.Key_Comma: lambda window: window.playback.step(-1),
    _Key.Key_Period: lambda window: window.playback.step(1),
}

# The letters are the tools' while drawing, and M and L and the rest that
# happen to be free would do something else entirely.
_EDITING = {
    _Key.Key_I: lambda window: window.trimming.mark_in(),
    _Key.Key_O: lambda window: window.trimming.mark_out(),
    _Key.Key_X: lambda window: window.trimming.mark_cut(),
    _Key.Key_M: lambda window: window.toggle_mute(),
    _Key.Key_L: lambda window: window.playback.toggle_loop(),
}

_CROP_KEYS = {
    _Key.Key_Escape: lambda window: window.crop_mode.cancel(),
    _Key.Key_Return: lambda window: window.crop_mode.apply(),
    _Key.Key_Enter: lambda window: window.crop_mode.apply(),
}


def handle_key(window: PlayerWindow, event) -> bool:
    """Whether `event` was for the player. Not with nothing to play: then
    only Open… is."""
    if event.matches(QKeySequence.StandardKey.Open):
        window.choose_file()
        return True
    if window.path is None:
        return _close_what_is_open(window, event.key())
    if _is_export(event):
        window.exporting.run()
        return True
    if _close_what_is_open(window, event.key()):
        return True
    if window._handle_tool_key(event):
        return True
    # What a label being typed has no use for is not the window's either.
    if window.canvas.labels.is_active():
        return True
    return _act(window, event.key())


def _is_export(event) -> bool:
    # Ctrl+S is what a hand does after an edit. It did nothing, and an
    # edit that Ctrl+S does not save reads as an edit that cannot be.
    return event.matches(QKeySequence.StandardKey.Save) or (
        event.key() == _Key.Key_E
        and event.modifiers() == Qt.KeyboardModifier.ControlModifier
    )


def _close_what_is_open(window: PlayerWindow, key: int) -> bool:
    escaped = key == _Key.Key_Escape
    if escaped and window.menus.is_open():
        window.menus.close()
        return True
    if window.canvas.crop.is_active() and key in _CROP_KEYS:
        _CROP_KEYS[key](window)
        return True
    if escaped and window.trimming.is_cutting() and not window.canvas.is_annotating():
        window.trimming.cancel_cut()
        return True
    return False


def _act(window: PlayerWindow, key: int) -> bool:
    action = _MOVING.get(key)
    if action is None and not window.canvas.is_annotating():
        action = _EDITING.get(key)
    if action is None:
        return False
    action(window)
    return True
