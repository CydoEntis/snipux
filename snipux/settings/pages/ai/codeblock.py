"""Code to copy: a caption and a Copy button over it, the code under them in
an inset panel that scrolls sideways rather than wrap a long path."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .... import design
from ....i18n import tr
from ....winchrome import mono_font, scrollbar_style, ui_font
from ... import kit
from ...kit import palette
from . import colouring

_COPIED_MS = 1600
_RADIUS = 8
_HEADER_H = 34
_PAD_H, _PAD_V = 14, 12
FILL = "#131518"
HEADER_FILL = "#181B1F"
EDGE = "#2C3037"


class CopyButton(kit.Button):
    """Copy, then a tick and Copied for a moment."""

    def __init__(self, text: str, name: str):
        super().__init__(tr("Copy"), small=True, name=tr("Copy {name}", name=name))
        self.text_to_copy = text
        self.setProperty("kit", "ghost")
        self.setFixedHeight(26)
        self.setIconSize(QSize(14, 14))
        self._show_copied(False)
        self.clicked.connect(self.copy)

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text_to_copy)
        self._show_copied(True)
        QTimer.singleShot(_COPIED_MS, lambda: self._show_copied(False))

    def _show_copied(self, copied: bool) -> None:
        self.setText(tr("Copied") if copied else tr("Copy"))
        colour = palette.accent() if copied else palette.TEXT_2
        self.setIcon(design.icon("check" if copied else "copy", colour))


class CodeBlock(QFrame):
    """`kind` colours the code: "json", "shell", or "" for none."""

    def __init__(self, caption: str, text: str, kind: str = ""):
        super().__init__()
        self.text = text
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._header(caption))
        self.code = _code_label(text, kind)
        self._scroll = _sideways(self.code)
        self._scroll.horizontalScrollBar().rangeChanged.connect(self._fit)
        column.addWidget(self._scroll)

    def _header(self, caption: str) -> QWidget:
        header = QWidget()
        header.setFixedHeight(_HEADER_H)
        row = QHBoxLayout(header)
        row.setContentsMargins(_PAD_H, 0, 4, 0)
        self.caption = QLabel(caption)
        self.caption.setFont(ui_font(12, 500))
        self.caption.setStyleSheet(f"color: {palette.TEXT_2}; background: transparent;")
        row.addWidget(self.caption)
        row.addStretch()
        self.button = CopyButton(self.text, caption)
        row.addWidget(self.button)
        return header

    # -- size ---------------------------------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()

    def _fit(self, *_range) -> None:
        """As tall as the code, and the scroll bar under it only when the
        longest line is wider than the block."""
        bar = self._scroll.horizontalScrollBar()
        too_wide = bar.maximum() > 0
        extra = bar.sizeHint().height() if too_wide else 0
        self._scroll.setFixedHeight(self.code.sizeHint().height() + extra)

    # -- looks --------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), _RADIUS, _RADIUS)
        painter.fillPath(outline, QColor(FILL))
        painter.setClipPath(outline)
        painter.fillRect(0, 0, self.width(), _HEADER_H, QColor(HEADER_FILL))
        painter.fillRect(0, _HEADER_H, self.width(), 1, QColor(EDGE))
        painter.setClipping(False)
        painter.setPen(QColor(EDGE))
        painter.drawPath(outline)
        painter.end()


def _code_label(text: str, kind: str) -> QLabel:
    label = QLabel(colouring.as_html(text, kind))
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setFont(mono_font(12.5))
    label.setContentsMargins(_PAD_H, _PAD_V, _PAD_H, _PAD_V)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setCursor(Qt.CursorShape.IBeamCursor)
    label.setStyleSheet("background: transparent;")
    return label


def _sideways(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidget(content)
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setStyleSheet(
        scrollbar_style()
        + "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
    )
    scroll.viewport().setAutoFillBackground(False)
    return scroll
