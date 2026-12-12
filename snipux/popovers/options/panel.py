"""The dark rounded surface the image editor's rail, its options and its menu
are drawn on, and the buttons on them. The overlay's rail has its own
ground, which its options panel takes on (`Panel.dress`)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QPushButton, QWidget

from ... import design

BG = "#1c1d21"
BORDER = QColor(255, 255, 255, 20)
RADIUS = 13
ICON = "#c9cbd0"
ICON_DISABLED = "#5b5e65"
TEXT = "#e6e7e9"
MUTED = "#8b9099"
ACCENT = "#b6e34d"
HOVER_CSS = "rgba(255, 255, 255, 0.08)"
PRESSED_CSS = "rgba(255, 255, 255, 0.12)"
ACTIVE_CSS = "rgba(182, 227, 77, 0.16)"


class Panel(QWidget):
    """`own_shadow` False leaves the graphics effect free for a window that
    fades its chrome with one, and casts its shadow some other way."""

    def __init__(self, parent: QWidget | None = None, *, own_shadow: bool = True):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.ground, self.ring, self.radius = QColor(BG), BORDER, RADIUS
        if own_shadow:
            self._cast_shadow()

    def dress(self, ground: QColor, ring: QColor, radius: int) -> None:
        """Take on the ground of the bar it belongs to."""
        self.ground, self.ring, self.radius = QColor(ground), QColor(ring), radius
        self.update()

    def _cast_shadow(self) -> None:
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(0, 0, 0, 128))
        self.setGraphicsEffect(shadow)

    def outline(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius
        )
        return path

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self.ground)
        painter.setPen(QPen(self.ring, 1))
        painter.drawPath(self.outline())
        painter.end()

    # A press between two controls is not a press on the picture under it.
    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        event.accept()


def button(tooltip: str = "") -> QPushButton:
    """A button that leaves the keyboard to the window."""
    made = QPushButton()
    made.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.setToolTip(tooltip)
    made.setAccessibleName(tooltip)
    return made


def style_button(made: QPushButton, background: str, colour: str = TEXT, radius: int = 8):
    hover = background if background != "transparent" else HOVER_CSS
    made.setStyleSheet(
        f"QPushButton {{ border: none; border-radius: {radius}px;"
        f" background: {background}; color: {colour}; }}"
        f"QPushButton:hover:enabled {{ background: {hover}; }}"
        f"QPushButton:disabled {{ color: {ICON_DISABLED}; }}"
    )


class IconButton(QPushButton):
    """A square button with a glyph: lime on a lime wash while it is on."""

    def __init__(self, icon_name: str, tooltip: str, side: int = 32, glyph: int = 17):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setFixedSize(side, side)
        self.setIconSize(QSize(glyph, glyph))
        self.icon_name = icon_name
        self.is_on = False
        self.on_colour, self.on_background = ACCENT, ACTIVE_CSS
        self._dress()

    def set_icon(self, name: str) -> None:
        self.icon_name = name
        self._dress()

    def set_on(self, on: bool) -> None:
        self.is_on = on
        self._dress()

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self._dress()

    def _dress(self) -> None:
        colour = self.on_colour if self.is_on else ICON
        if not self.isEnabled():
            colour = ICON_DISABLED
        self.setIcon(design.icon(self.icon_name, colour))
        style_button(self, self.on_background if self.is_on else "transparent")
