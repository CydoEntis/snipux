"""The ⋯ menu: what the rail has no button of its own for."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout, QWidget

from ... import design
from ...i18n import tr
from ...popovers.options import panel
from ...winchrome import ui_font

_MIN_WIDTH = 200
_ROW_H = 34


@dataclass(frozen=True)
class _Item:
    name: str
    icon: str
    label: str
    key: str = ""


# None is a line between groups.
_ITEMS = (
    _Item("crop", "crop", tr("Crop"), "C"),
    _Item("spotlight", "spotlight", tr("Spotlight"), "S"),
    _Item("redo", "redo", tr("Redo"), "Ctrl+Shift+Z"),
    None,
    _Item("callout", "callout", tr("Callout")),
    _Item("stamp", "stamp", tr("Stamp"), "K"),
    _Item("dashed", "line", tr("Dashed lines"), "D"),
    _Item("snap", "highlighter", tr("Snap highlighter to text")),
)


class _Row(QPushButton):
    def __init__(self, item: _Item):
        super().__init__()
        self.item = item
        self.ticked = False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(item.label)
        self.setFixedHeight(_ROW_H)
        panel.style_button(self, "transparent", radius=7)
        self.setFont(ui_font(13, 400))
        metrics = self.fontMetrics()
        self.setMinimumWidth(
            56 + metrics.horizontalAdvance(item.label) + metrics.horizontalAdvance(item.key) + 24
        )

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        colour = panel.TEXT if self.isEnabled() else panel.ICON_DISABLED
        icon = "check" if self.ticked else self.item.icon
        design.paint_icon(
            painter, icon, panel.ACCENT if self.ticked else colour,
            QRect(10, (_ROW_H - 15) // 2, 15, 15).toRectF(),
        )
        text = self.rect().adjusted(36, 0, -10, 0)
        painter.setFont(ui_font(13, 400))
        painter.setPen(QColor(colour))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, self.item.label)
        painter.setFont(ui_font(12, 400))
        painter.setPen(QColor(panel.MUTED))
        painter.drawText(
            text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.item.key
        )
        painter.end()


class MoreMenu(panel.Panel):
    chosen = Signal(str)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(5, 5, 5, 5)
        column.setSpacing(0)
        self.rows: dict[str, _Row] = {}
        for item in _ITEMS:
            if item is None:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet("background: rgba(255, 255, 255, 0.09);")
                column.addSpacing(4)
                column.addWidget(line)
                column.addSpacing(4)
                continue
            row = _Row(item)
            row.clicked.connect(lambda _=False, n=item.name: self.chosen.emit(n))
            self.rows[item.name] = row
            column.addWidget(row)
        self.setMinimumWidth(_MIN_WIDTH)
        self.adjustSize()
        self.hide()

    def open_over(self, rail: QRect, *, can_redo: bool, dashed: bool, snapping: bool) -> None:
        """Above `rail`, their right ends in line."""
        self.rows["redo"].setEnabled(can_redo)
        self.rows["dashed"].ticked = dashed
        self.rows["snap"].ticked = snapping
        self.adjustSize()
        self.move(rail.right() + 1 - self.width(), rail.top() - 8 - self.height())
        self.show()
        self.raise_()
        self.update()
