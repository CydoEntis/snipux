"""The plain pieces every page is written with: its notes, and its one-line
fields."""

from __future__ import annotations

from PyQt6.QtWidgets import QLabel, QLineEdit

from ..design import tokens
from ..winchrome import _mono_font, _ui_font
from .style import field_style


def note_label(text: str, colour: str) -> QLabel:
    """A wrapped line of small print."""
    label = QLabel(text)
    label.setWordWrap(True)
    label.setFont(_ui_font(11.5, 400))
    label.setStyleSheet(f"color: {colour};")
    return label


def mono_field(text: str, name: str, *, read_only: bool = False) -> QLineEdit:
    """A field for a path or a filename pattern, called `name` aloud."""
    field = QLineEdit(text)
    field.setReadOnly(read_only)
    field.setFont(_mono_font(12))
    field.setFixedHeight(tokens.WinMetric.CONTROL_H)
    field.setStyleSheet(field_style())
    field.setAccessibleName(name)
    return field
