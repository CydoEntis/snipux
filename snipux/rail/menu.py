"""A menu off a rail or bar: a column of rows, or a strip of icon buttons.

A child widget of the overlay, not a popup window: it opens on a click, only
one at a time, and `MenuHost` is what says which.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from . import icons, style
from .surface import Surface

_PAD, _GAP, _CHECK_W, _KEY_GAP = 10, 10, 14, 18


class MenuRow(QAbstractButton):
    """A row: a check where the menu is a choice, a glyph, its name and its
    key. `checked` None leaves the check column out. `danger` is for what
    throws something away."""

    def __init__(
        self,
        label: str,
        *,
        icon: str | None = None,
        key: str = "",
        checked: bool | None = None,
        label_font=None,
        danger: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.danger = danger
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.label, self.icon_name, self.key = label, icon, key
        self._checked = checked
        self._label_font = label_font
        self.setAccessibleName(label)
        self.setFixedHeight(style.Metric.ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_key(self, key: str) -> None:
        self.key = key
        self.update()

    def set_content(self, label: str, icon: str | None) -> None:
        self.label, self.icon_name = label, icon
        self.setAccessibleName(label)
        self.update()

    @property
    def is_checked(self) -> bool:
        return bool(self._checked)

    def set_checked(self, checked: bool) -> None:
        self._checked = bool(checked)
        self.update()

    def sizeHint(self) -> QSize:
        wide = 2 * _PAD + QFontMetricsF(self._font()).horizontalAdvance(self.label)
        if self._checked is not None:
            wide += _CHECK_W + _GAP
        if self.icon_name:
            wide += style.Metric.ROW_ICON + _GAP
        if self.key:
            wide += _KEY_GAP + QFontMetricsF(style.font(11, mono=True)).horizontalAdvance(self.key)
        return QSize(round(wide) + 1, style.Metric.ROW_H)

    def _font(self):
        return self._label_font or style.font(13, 400)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        hovered = self.isEnabled() and self.underMouse()
        if hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(style.colour("row_hover"))
            painter.drawRoundedRect(QRectF(self.rect()), 7, 7)
        x = self._paint_marks(painter, float(_PAD))
        text = QRectF(x, 0, self.width() - x - _PAD, self.height())
        painter.setFont(self._font())
        painter.setPen(style.colour("danger" if self.danger else "row_text"))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, self.label)
        if self.key:
            painter.setFont(style.font(11, mono=True))
            painter.setPen(style.colour("key"))
            painter.drawText(
                text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.key
            )
        painter.end()

    def _paint_marks(self, painter: QPainter, x: float) -> float:
        """The check and the glyph; returns where the name starts."""
        middle = self.height() / 2
        if self._checked is not None:
            if self._checked:
                icons.paint(
                    painter, "check", style.colour("accent"),
                    QRectF(x, middle - _CHECK_W / 2, _CHECK_W, _CHECK_W), weight=2.4,
                )
            x += _CHECK_W + _GAP
        if self.icon_name:
            side = style.Metric.ROW_ICON
            icons.paint(
                painter, self.icon_name, style.colour("danger" if self.danger else "icon"),
                QRectF(x, middle - side / 2, side, side),
            )
            x += side + _GAP
        return x


class Menu(Surface):
    """What `MenuHost.open` puts up. `strip` lays it out as a row of icon
    buttons rather than a column of rows."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        strip: bool = False,
        min_width: int | None = None,
        padding: int | None = None,
        spacing: int | None = None,
    ):
        super().__init__(
            parent,
            ground="menu",
            radius=style.Metric.MENU_RADIUS,
            padding=style.Metric.MENU_PAD if padding is None else padding,
            spacing=(style.Metric.GAP if strip else 1) if spacing is None else spacing,
            vertical=not strip,
        )
        if min_width is None:
            min_width = 0 if strip else style.Metric.MENU_MIN_W
        self.setMinimumWidth(min_width)
        self.hide()

    def add_row(
        self,
        label: str,
        *,
        icon: str | None = None,
        key: str = "",
        checked: bool | None = None,
        label_font=None,
        danger: bool = False,
    ) -> MenuRow:
        return self.add(MenuRow(
            label, icon=icon, key=key, checked=checked,
            label_font=label_font, danger=danger, parent=self,
        ))

    def clear(self) -> None:
        while self.row.count():
            widget = self.row.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def fit(self) -> None:
        """Take the size the rows now want."""
        self.row.activate()
        self.resize(self.sizeHint().expandedTo(self.minimumSize()))
