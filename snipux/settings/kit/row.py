"""A setting on one line: its name and what it does, then its control."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from . import palette
from .text import Badge, description, label
from .toggle import Toggle


class SettingRow(QWidget):
    """The control sits to the right, and drops under the words when they
    would be left less than `ROW_TEXT_MIN_W`.

    `setEnabled(False)` greys the whole row.
    """

    def __init__(
        self, name: str, note: str = "", control: QWidget | None = None, *, badge: str = ""
    ):
        super().__init__()
        self.setMinimumHeight(palette.ROW_MIN_H)
        self.control: QWidget | None = None
        self.label = label(name)
        self.description = description("")
        self.badge = Badge(badge) if badge else None
        self._line = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._line.setContentsMargins(
            palette.ROW_PAD_H, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
        )
        self._line.setSpacing(palette.ROW_GAP)
        self._line.addWidget(self._build_words(), 1)
        self.set_description(note)
        if control is not None:
            self.set_control(control)

    def _build_words(self) -> QWidget:
        words = QWidget()
        column = QVBoxLayout(words)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addStretch()
        top = QHBoxLayout()
        top.setSpacing(8)
        if self.badge is None:
            top.addWidget(self.label, 1)
        else:
            self.label.setWordWrap(False)
            top.addWidget(self.label)
            top.addWidget(self.badge)
            top.addStretch()
        column.addLayout(top)
        column.addWidget(self.description)
        column.addStretch()
        return words

    def set_control(self, control: QWidget) -> None:
        self.control = control
        if not control.accessibleName():
            control.setAccessibleName(self.label.text())
        control.setAccessibleDescription(self.description.text())
        self._line.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_description(self, note: str) -> None:
        self.description.setText(note)
        self.description.setVisible(bool(note))
        if self.control is not None:
            self.control.setAccessibleDescription(note)

    def is_stacked(self) -> bool:
        """Whether the control has dropped under the words."""
        return self._line.direction() == QBoxLayout.Direction.TopToBottom

    def sizeHint(self) -> QSize:
        # A wrapped label suggests a narrow, tall shape; the row is as tall
        # as it is at the width the column gives it.
        hint = self.layout().sizeHint()
        height = self.layout().heightForWidth(self.width() or palette.COLUMN_W)
        return QSize(hint.width(), max(palette.ROW_MIN_H, height))

    def minimumSizeHint(self) -> QSize:
        # Narrow enough to be asked to stack.
        width = self.control.minimumSizeHint().width() if self.control else 0
        return QSize(width + 2 * palette.ROW_PAD_H, palette.ROW_MIN_H)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.control is None:
            return
        beside = (
            self.width() - 2 * palette.ROW_PAD_H - palette.ROW_GAP
            - self.control.sizeHint().width()
        )
        stacked = beside < palette.ROW_TEXT_MIN_W
        direction = (
            QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight
        )
        if direction != self._line.direction():
            self._line.setDirection(direction)
            self._line.setSpacing(10 if stacked else palette.ROW_GAP)
            self._line.setAlignment(
                self.control,
                Qt.AlignmentFlag.AlignLeft if stacked else Qt.AlignmentFlag.AlignVCenter,
            )


class ToggleRow(SettingRow):
    """A row with a toggle, clickable anywhere along it."""

    changed = Signal(bool)

    def __init__(self, name: str, note: str = "", on: bool = False, *, badge: str = ""):
        self.toggle = Toggle(on, name)
        super().__init__(name, note, self.toggle, badge=badge)
        self.toggle.changed.connect(self.changed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def value(self) -> bool:
        return self.toggle.value()

    def set_value(self, on: bool) -> None:
        self.toggle.set_value(on)

    def mousePressEvent(self, event) -> None:
        # Accepted so the release comes here too.
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.toggle.click()
