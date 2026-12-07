"""What a colour picker opens."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout

from ..config.colour import hex_or_none
from ..design import tokens
from ..i18n import tr
from ..winchrome import mono_font, ui_font
from .style import field_style


def paint_dot(painter: QPainter, rect: QRectF, colours: list[str]) -> None:
    """A colour dot, or -- for more than one colour -- a pie of them, which is
    how "each tool's own" is drawn: several colours at once, not one."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    if len(colours) == 1:
        painter.setBrush(QColor(colours[0]))
        painter.drawEllipse(rect)
    else:
        span = 360 * 16 // len(colours)
        for index, colour in enumerate(colours):
            painter.setBrush(QColor(colour))
            painter.drawPie(rect, 90 * 16 - index * span, -span)
    # A hairline ring, so the near-black swatch still has an edge against
    # the dark field.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 60), 1))
    painter.drawEllipse(rect)


def dot_pixmap(colours) -> QPixmap:
    pixmap = QPixmap(28, 28)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_dot(painter, QRectF(1, 1, 26, 26), list(colours))
    painter.end()
    return pixmap


class _Swatch(QPushButton):
    """One colour in `ColourPopup`: a disc, ringed when it is the choice."""

    def __init__(self, name: str, colour: str, selected: bool, parent=None):
        super().__init__(parent)
        self.colour = colour
        self._selected = selected
        self.setFixedSize(24, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{name} · {colour.upper()}")
        self.setAccessibleName(name)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_dot(painter, QRectF(4, 4, 16, 16), [self.colour])
        if self._selected or self.underMouse() or self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = tokens.Win.ICON_ACTIVE if self._selected else tokens.Win.ICON_IDLE
            painter.setPen(QPen(QColor(ring), 1.5))
            painter.drawEllipse(QRectF(1, 1, 22, 22))
        painter.end()


class ColourPopup(QFrame):
    """What `ColourPicker` opens: the "no colour of its own" choice, the
    swatches, and a hex field for anything else."""

    chosen = Signal(object)

    def __init__(self, current: str | None, inherit_label: str, inherit_colours, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        # Translucent so the corners can be round; the ground is painted by
        # `paintEvent`, since a translucent top-level paints no stylesheet
        # background of its own.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(8)
        self.inherit = self._inherit_button(inherit_label, inherit_colours, current is None)
        column.addWidget(self.inherit)
        self.swatches: list[_Swatch] = []
        column.addLayout(self._swatch_row(current))
        self.hex = self._hex_field(current)
        column.addWidget(self.hex)

    def _inherit_button(self, label: str, colours, selected: bool) -> QPushButton:
        win = tokens.Win
        button = QPushButton(label)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFont(ui_font(12.5, 600 if selected else 500))
        button.setIcon(QIcon(dot_pixmap(colours)))
        button.setIconSize(QSize(14, 14))
        button.setStyleSheet(
            f"QPushButton {{ text-align: left; border: none; border-radius: 6px;"
            f" padding: 6px 8px; color: {win.TEXT_PRIMARY if selected else win.TEXT_SECONDARY};"
            f" background: {win.SELECTED_BG if selected else 'transparent'}; }}"
            f"QPushButton:hover {{ background: {win.ROW_HOVER}; }}"
        )
        button.clicked.connect(lambda _c=False: self._choose(None))
        return button

    def _swatch_row(self, current: str | None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        for name, colour in tokens.SETTINGS_SWATCHES:
            swatch = _Swatch(tokens.colour_name(name), colour, colour == current)
            swatch.clicked.connect(lambda _c=False, c=colour: self._choose(c))
            row.addWidget(swatch)
            self.swatches.append(swatch)
        return row

    def _hex_field(self, current: str | None) -> QLineEdit:
        field = QLineEdit(current.upper() if current else "")
        field.setPlaceholderText("#RRGGBB")
        field.setAccessibleName(tr("Colour as #RRGGBB"))
        field.setMaxLength(7)
        field.setFont(mono_font(12))
        field.setFixedHeight(28)
        field.setStyleSheet(field_style())
        field.returnPressed.connect(self._take_hex)
        return field

    def paintEvent(self, event) -> None:
        win, metric = tokens.Win, tokens.WinMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(win.CONTROL_BORDER_HOVER), 1))
        painter.setBrush(QColor(win.CHROME_BG))
        radius = metric.CONTROL_RADIUS
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.end()

    def _take_hex(self) -> None:
        text = self.hex.text().strip()
        if not text.startswith("#"):
            text = f"#{text}"
        colour = hex_or_none(text)
        if colour is None:
            # Said where it was typed, not in a dialog over a popup.
            self.hex.setStyleSheet(
                field_style() + f"QLineEdit {{ border-color: {tokens.Win.CLOSE_HOVER}; }}"
            )
            return
        self._choose(colour)

    def _choose(self, colour: str | None) -> None:
        self.chosen.emit(colour)
        self.close()
