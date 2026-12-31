"""Which screen a widget is on."""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget


def screen_of(widget: QWidget) -> QScreen:
    """Not `widget.screen()`: PySide takes the screen for a child of the
    widget asked, and has deleted it along with one. Whatever is drawn next
    then takes the process down."""
    middle = widget.mapToGlobal(widget.rect().center())
    return QGuiApplication.screenAt(middle) or QGuiApplication.primaryScreen()
