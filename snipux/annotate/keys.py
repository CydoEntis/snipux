"""The keys of a window with `AnnotationTools`: undo and redo, Escape's
stages, the selected mark's, the crop's, and the bar's own."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeySequence

from ..design import tokens

if TYPE_CHECKING:
    from .canvas import InkCanvas
    from .picture import PictureCanvas
    from .tools import AnnotationTools

_NONE = Qt.KeyboardModifier.NoModifier
_CONTROL = Qt.KeyboardModifier.ControlModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier

# Which method of the store each shortcut is.
_HISTORY = {
    (Qt.Key.Key_Z, _CONTROL): "undo",
    (Qt.Key.Key_Z, _CONTROL | _SHIFT): "redo",
    (Qt.Key.Key_Y, _CONTROL): "redo",
}

# Fit, and one of the picture's pixels to one of the screen's.
_ZOOM = {
    Qt.Key.Key_0: lambda canvas: canvas.fit(),
    Qt.Key.Key_1: lambda canvas: canvas.set_zoom(100),
}

_STEPS = {
    Qt.Key.Key_Left: QPointF(-1, 0), Qt.Key.Key_Right: QPointF(1, 0),
    Qt.Key.Key_Up: QPointF(0, -1), Qt.Key.Key_Down: QPointF(0, 1),
}

_CROPPING = {
    Qt.Key.Key_Escape: lambda window: window.crop_mode.cancel(),
    Qt.Key.Key_Return: lambda window: window.crop_mode.apply(),
    Qt.Key.Key_Enter: lambda window: window.crop_mode.apply(),
}


def handle_tool_key(window: AnnotationTools, event) -> bool:
    """Whether `event` was one of these keys."""
    typing = window._canvas.labels.is_active()
    key, modifiers = event.key(), event.modifiers()
    if window._canvas.crop.is_active() and key in _CROPPING:
        _CROPPING[key](window)
        return True
    if not typing and _handle_document_key(window, event):
        return True
    # A label being typed keeps its own Ctrl+Z, which undoes typing.
    history = None if typing else _HISTORY.get((key, modifiers))
    if history is not None:
        getattr(window._store, history)()
        return True
    if key == Qt.Key.Key_Escape:
        return _escape(window, typing)
    if not typing and _handle_selection_key(window._canvas, key, modifiers):
        return True
    # A label being typed into keeps its own letters, and a letter held
    # with a modifier is somebody else's shortcut.
    return (
        window._canvas.is_annotating()
        and modifiers == _NONE
        and (
            window._bar.handle_tool_key(key)
            or window.styling.popover.handle_key(key)
        )
    )


def _handle_document_key(window: AnnotationTools, event) -> bool:
    if event.matches(QKeySequence.StandardKey.Copy):
        window._copy_document()
    elif event.matches(QKeySequence.StandardKey.Save):
        window._save_document()
    else:
        return _handle_zoom_key(window._canvas, event)
    return True


def _handle_zoom_key(canvas: PictureCanvas, event) -> bool:
    zoom = _ZOOM.get(event.key())
    modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    if zoom is None or modifiers != _CONTROL:
        return False
    zoom(canvas)
    return True


def _escape(window: AnnotationTools, typing: bool) -> bool:
    """Abandon a label being typed, then close a menu, then let go of the
    selected mark, then put the tool down -- the same staged retreat the
    overlay offers, so a half-typed label never costs the window.
    """
    canvas = window._canvas
    if typing:
        canvas.labels.abandon()
    elif window._close_bar_menus():
        pass
    elif canvas.selected is not None:
        canvas.selection.select(None)
    elif canvas.is_annotating() and not canvas.is_selecting():
        window._bar.select_tool(tokens.SELECT_TOOL)
    else:
        return False
    return True


def _handle_selection_key(canvas: InkCanvas, key: int, modifiers) -> bool:
    if canvas.selected is None:
        return False
    if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
        return canvas.selection.delete()
    step = _STEPS.get(key)
    if step is None or modifiers & ~(_SHIFT | Qt.KeyboardModifier.KeypadModifier):
        return False
    return canvas.selection.nudge(step * 10 if modifiers & _SHIFT else step)
