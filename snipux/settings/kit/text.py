"""Words: titles, labels, descriptions, badges and section headings."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...design import font_families
from ...winchrome import mono_font, ui_font
from . import palette


def _styled(text: str, kind: str, font: QFont, *, wrap: bool) -> QLabel:
    label = QLabel(text)
    label.setProperty("kit", kind)
    label.setFont(font)
    label.setWordWrap(wrap)
    return label


def title(text: str) -> QLabel:
    font = ui_font(22, 600)
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98)
    return _styled(text, "title", font, wrap=True)


def subtitle(text: str) -> QLabel:
    return _styled(text, "subtitle", ui_font(14, 400), wrap=True)


def label(text: str) -> QLabel:
    """A setting's name."""
    return _styled(text, "label", ui_font(14, 500), wrap=True)


def description(text: str) -> QLabel:
    """The wrapped small print under a name. May hold `code()`."""
    return _styled(text, "description", ui_font(13, 400), wrap=True)


def warning(text: str = "") -> QLabel:
    return _styled(text, "warning", ui_font(12, 400), wrap=True)


def preview(text: str = "") -> QLabel:
    """A path or a result, in the accent."""
    made = _styled(text, "preview", mono_font(12), wrap=True)
    made.setTextFormat(Qt.TextFormat.PlainText)
    return made


def code(text: str) -> str:
    """`text` as inline code inside a description's rich text."""
    return (
        f'<span style="font-family:\'{font_families().mono}\'; color:#D5DAE0;'
        f' background-color:{palette.BG_CHIP};">&nbsp;{html.escape(text)}&nbsp;</span>'
    )


class Badge(QLabel):
    """The small pill after a name, such as "Wayland"."""

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setProperty("kit", "badge")
        self.setFont(ui_font(11, 500))
        self.setFixedHeight(20)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class SectionHeading(QWidget):
    """The uppercase name over a group, with room for a button on its line."""

    def __init__(self, text: str, trailing: QWidget | None = None):
        super().__init__()
        font = ui_font(12, 600)
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)
        self.label = _styled(text.upper(), "section", font, wrap=True)
        self.label.setAccessibleName(text)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 0, 0)
        row.addWidget(self.label, 1, Qt.AlignmentFlag.AlignBottom)
        if trailing is not None:
            row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignBottom)
