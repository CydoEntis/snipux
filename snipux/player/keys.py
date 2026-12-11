"""The player's keys."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

if TYPE_CHECKING:
    from .window import PlayerWindow

_Key = Qt.Key

_NONE = Qt.KeyboardModifier.NoModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier

# The letters that are tools' have Shift with them here.
_KEYS = {
    (_Key.Key_Space, _NONE): lambda window: window.toggle_play(),
    (_Key.Key_Left, _NONE): lambda window: window.playback.nudge(-0.1),
    (_Key.Key_Right, _NONE): lambda window: window.playback.nudge(0.1),
    (_Key.Key_Left, _SHIFT): lambda window: window.playback.nudge(-1.0),
    (_Key.Key_Right, _SHIFT): lambda window: window.playback.nudge(1.0),
    # A frame at a time, and for while a mark is selected, which the arrows
    # then move.
    (_Key.Key_Comma, _NONE): lambda window: window.playback.step(-1),
    (_Key.Key_Period, _NONE): lambda window: window.playback.step(1),
    (_Key.Key_I, _SHIFT): lambda window: window.trimming.mark_in(),
    (_Key.Key_O, _SHIFT): lambda window: window.trimming.mark_out(),
    (_Key.Key_Z, _SHIFT): lambda window: window.close_up_here(),
    (_Key.Key_X, _NONE): lambda window: window.trimming.mark_cut(),
    (_Key.Key_F, _NONE): lambda window: window.trimming.mark_faster(),
    (_Key.Key_M, _NONE): lambda window: window.toggle_mute(),
    (_Key.Key_L, _SHIFT): lambda window: window.playback.toggle_loop(),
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
    if not window.canvas.labels.is_active() and _handle_timeline_key(window, event):
        return True
    if window._handle_tool_key(event):
        return True
    # What a label being typed has no use for is not the window's either.
    if window.canvas.labels.is_active():
        return True
    return _act(window, event)


def _handle_timeline_key(window: PlayerWindow, event) -> bool:
    """The keys that mean something else while drawing, or with a cut or a
    change of speed selected."""
    key = event.key()
    if key in (_Key.Key_Delete, _Key.Key_Backspace) and window.canvas.selected is None:
        return window.effects.remove_selected()
    # While drawing these are the eyedropper's and the ellipse's.
    if event.modifiers() != _NONE or window.drawing:
        return False
    if key == _Key.Key_I:
        window.trimming.mark_in()
    elif key == _Key.Key_O:
        window.trimming.mark_out()
    else:
        return False
    return True


def _is_export(event) -> bool:
    # Ctrl+S is what a hand does after an edit, and is the tools' too.
    return (
        event.key() == _Key.Key_E
        and event.modifiers() == Qt.KeyboardModifier.ControlModifier
    )


def _close_what_is_open(window: PlayerWindow, key: int) -> bool:
    if key != _Key.Key_Escape:
        return False
    if window.menus.is_open():
        window.menus.close()
        return True
    if window.hiding.busy and not window.canvas.labels.is_active():
        window.hiding.toggle()
        return True
    if window.trimming.is_cutting() and window.canvas.is_selecting():
        window.trimming.cancel_cut()
        return True
    if window.canvas.labels.is_active():
        return False
    if window.effects_ui.close_shelf():
        return True
    if window.canvas.selected is None and window.effects.selected is not None:
        window.effects.select(None)
        return True
    return False


def _act(window: PlayerWindow, event) -> bool:
    modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    action = _KEYS.get((event.key(), modifiers))
    if action is None:
        return False
    action(window)
    return True
