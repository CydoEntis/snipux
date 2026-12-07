"""The flat always-on-top surfaces a region frame is made of."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QRegion
from PySide6.QtWidgets import QWidget


class _Panel(QWidget):
    """One flat rectangle of colour, painted rather than styled.

    A stylesheet background is not reliable here: a plain `QWidget` does not
    paint one without `WA_StyledBackground`, and combined with
    `WA_TranslucentBackground` the widget is simply cleared to nothing --
    which is exactly how four correctly-sized, correctly-coloured, visible
    scrim panels managed to render as no scrim at all. Painting it is one
    line and cannot be undone by an attribute.
    """

    def __init__(self, colour: QColor):
        super().__init__(None)
        self._revealed_colour = QColor(colour)
        self._colour = QColor(colour)
        self._colour.setAlpha(0)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        # Recording-frame surfaces are mapped transparent and revealed only
        # after a compositor-specific platform has placed every edge.  This
        # prevents Wayland from showing four tool windows opening one by one
        # at their compositor-chosen staging positions.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def reveal(self) -> None:
        self._colour = QColor(self._revealed_colour)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._colour)
        painter.end()


class _OutlinePanel(_Panel):
    """One transparent surface whose paint lives outside the capture rect."""

    def __init__(self, colour: QColor, thickness: int):
        super().__init__(colour)
        self._thickness = thickness

    def resizeEvent(self, event) -> None:
        """Make the centre absent, not merely transparent.

        Hyprland may occlude the client beneath an alpha-zero part of a
        regular Wayland surface.  A native window mask gives the compositor
        only the four border strips, so the recorded region is not a window
        at all and cannot hide anything beneath it.
        """
        t = self._thickness
        width, height = self.width(), self.height()
        border = QRegion(0, 0, width, t)
        border = border.united(QRegion(0, height - t, width, t))
        border = border.united(QRegion(0, t, t, max(0, height - 2 * t)))
        border = border.united(
            QRegion(width - t, t, t, max(0, height - 2 * t))
        )
        self.setMask(border)
        super().resizeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        t = self._thickness
        width, height = self.width(), self.height()
        painter.fillRect(0, 0, width, t, self._colour)
        painter.fillRect(0, height - t, width, t, self._colour)
        painter.fillRect(0, t, t, max(0, height - 2 * t), self._colour)
        painter.fillRect(width - t, t, t, max(0, height - 2 * t), self._colour)
        painter.end()
