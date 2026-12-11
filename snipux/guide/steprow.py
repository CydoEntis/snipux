"""One step of a guide, in its window."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from ..winchrome import mono_font
from .fields import line_field
from .steps import Step

_PICTURE = QSize(760, 320)
_BUTTON = 30


class StepRow(QWidget):
    edited = Signal()
    moved = Signal(object, int)     # the Step, and -1 up or 1 down
    removed = Signal(object)        # the Step

    def __init__(self, step: Step, place: int, count: int):
        super().__init__()
        self.step = step
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(_number(place + 1))
        self.field = line_field(tr("What to do here"), 13.0)
        self.field.setText(step.words)
        self.field.textEdited.connect(self._on_words)
        top.addWidget(self.field, 1)
        self.up_button = _button("↑", tr("Move up"))
        self.up_button.setEnabled(place > 0)
        self.up_button.clicked.connect(self._on_up)
        self.down_button = _button("↓", tr("Move down"))
        self.down_button.setEnabled(place < count - 1)
        self.down_button.clicked.connect(self._on_down)
        self.remove_button = _button("", tr("Remove this step"))
        self.remove_button.setIcon(design.icon("trash", tokens.Win.ICON_ACTIVE))
        self.remove_button.clicked.connect(self._on_remove)
        for button in (self.up_button, self.down_button, self.remove_button):
            top.addWidget(button)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(10)
        column.addLayout(top)
        self.picture = QLabel()
        self.picture.setPixmap(self._small())
        column.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignLeft)

    def _small(self) -> QPixmap:
        """Logical, and sharp on the screen it is first shown on."""
        ratio = self.devicePixelRatioF()
        picture = self.step.picture
        most = _PICTURE * ratio
        if picture.width() > most.width() or picture.height() > most.height():
            picture = picture.scaled(
                most, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        small = QPixmap.fromImage(picture)
        small.setDevicePixelRatio(ratio)
        return small

    def _on_words(self, words: str) -> None:
        self.step.words = words
        self.edited.emit()

    def _on_up(self) -> None:
        self.moved.emit(self.step, -1)

    def _on_down(self) -> None:
        self.moved.emit(self.step, 1)

    def _on_remove(self) -> None:
        self.removed.emit(self.step)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(tokens.Win.BORDER))
        painter.setBrush(QColor(tokens.Win.CHROME_BG))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        painter.end()


def _number(number: int) -> QLabel:
    label = QLabel(str(number))
    label.setFont(mono_font(13.0))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setMinimumWidth(_BUTTON)
    label.setFixedHeight(_BUTTON)
    label.setStyleSheet(
        f"background: {tokens.Color.ACCENT}; color: {tokens.Color.ACCENT_FG};"
        f" border-radius: {_BUTTON // 2}px; padding: 0 6px;"
    )
    return label


def _button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setFixedSize(_BUTTON, _BUTTON)
    button.setToolTip(name)
    button.setAccessibleName(name)
    win = tokens.Win
    button.setStyleSheet(
        f"QPushButton {{ background: {win.CONTROL_BG}; color: {win.TEXT_SECONDARY};"
        f" border: 1px solid {win.CONTROL_BORDER}; border-radius: 7px; }}"
        f"QPushButton:hover {{ border-color: {win.CONTROL_BORDER_HOVER}; }}"
        f"QPushButton:disabled {{ color: {win.TEXT_DISABLED}; }}"
    )
    return button
