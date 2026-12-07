"""The style popover's colour row: the ink swatches and the custom colour."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy

from snipux import design
from snipux.i18n import tr


def _fit_to_the_colour_row(button: QPushButton) -> None:
    """The spec's `flex: 1`: every box in the colour row the same width, the
    row's width shared between them, and none of them taking keyboard focus.
    """
    button.setFixedHeight(design.tokens.BarMetric.SWATCH_H)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)


class _SwatchButton(QPushButton):
    """One ink swatch in the popover's colour row, and its key.

    A real `QPushButton` for its click handling and tooltip, with the colour
    and ring hand-painted. The spec rings the picked swatch outward -- "0 0 0
    2px #1a1c18, 0 0 0 3.5px #f1f3e8" -- and a child widget cannot paint past
    its own bounds, so the same two rings are drawn inward: the light ring at
    the edge, the dark gap inside it, the colour inside that.
    """

    def __init__(self, name: str, hex_colour: str, key: str, parent=None):
        super().__init__(parent)
        # Keys belong to the overlay -- see CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._colour = QColor(hex_colour)
        self._selected = False
        _fit_to_the_colour_row(self)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(f"{design.tokens.colour_name(name)} — {key}")
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")

    def sizeHint(self) -> QSize:
        # The row shares its width out between the swatches, so this only
        # has to be small enough never to push the row past the popover.
        return QSize(design.tokens.BarMetric.SWATCH_H // 2, design.tokens.BarMetric.SWATCH_H)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @property
    def hex_colour(self) -> str:
        return self._colour.name()

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._selected:
            self._paint_ringed(painter)
        else:
            self._paint_plain(painter)
        painter.end()

    def _paint_ringed(self, painter: QPainter) -> None:
        metric = design.tokens.BarMetric
        rect = QRectF(self.rect())
        radius = metric.SWATCH_RADIUS
        ring = metric.SWATCH_RING
        # From the outside in, each over the middle of the last.
        for inset, colour in (
            (0, design.bar_color("SWATCH_RING")),
            (ring, design.bar_color("SWATCH_RING_GAP")),
            (ring + metric.SWATCH_RING_GAP, self._colour),
        ):
            inner = max(radius - inset, 0)
            painter.setBrush(colour)
            painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), inner, inner)

    def _paint_plain(self, painter: QPainter) -> None:
        rect = QRectF(self.rect())
        radius = design.tokens.BarMetric.SWATCH_RADIUS
        # The spec's border lies over the colour, not beside it, so a
        # swatch the colour of the popover still has an edge.
        painter.setBrush(self._colour)
        painter.drawRoundedRect(rect, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(design.bar_color("SWATCH_BORDER"), 1))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class _CustomColorButton(QPushButton):
    """The colour row's `+`: a swatch's box with a dashed border and a plus,
    that opens `QColorDialog`. Whether a colour picked here should join the
    swatches for good is still open on #63, so it does what it always has.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        # Keys belong to the overlay -- see CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        metric = design.tokens.BarMetric
        _fit_to_the_colour_row(self)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setToolTip(tr("Custom colour"))
        self.setFlat(True)
        border = design.bar_color("CUSTOM_BORDER")
        # One border in one state, so a stylesheet can draw it.
        self.setStyleSheet(
            "QPushButton { border: 1px dashed rgba(%d, %d, %d, %s);"
            " border-radius: %dpx; background: transparent; }"
            % (border.red(), border.green(), border.blue(), border.alphaF(), metric.SWATCH_RADIUS)
        )
        self.setIcon(design.icon("plus", design.bar_color("CUSTOM_FG")))
        self.setIconSize(QSize(metric.CUSTOM_ICON, metric.CUSTOM_ICON))

    def sizeHint(self) -> QSize:
        # `QPushButton`'s own hint is wide enough for placeholder text this
        # button never has, which would take the row's width from the
        # swatches.
        return QSize(design.tokens.BarMetric.SWATCH_H // 2, design.tokens.BarMetric.SWATCH_H)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()
