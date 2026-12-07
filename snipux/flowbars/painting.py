"""What every bar of the flow is painted with: its type, its glass, its notch."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPainterPath

from snipux import design, glass
from snipux.design import tokens


def flow_font(size: float, weight: int, mono: bool = False) -> QFont:
    families = design.font_families()
    font = QFont(families.mono if mono else families.ui)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


def paint_bar_glass(
    painter: QPainter, surface: "glass.Glass", rect: QRectF, radius: float, *, live: bool
) -> None:
    """The warm glass every bar is drawn on: `surface`'s blur of the frozen
    frame behind it under the fill, as the stills bar's is, or -- with no
    frame behind it to blur -- the denser fill `snipux.glass` falls back to.

    It used to be the 93% fill alone, on the grounds that the desktop behind
    was a frozen grab with nothing moving to give the missing blur away. But
    a still desktop has text in it, and 7% of a window title through the
    bar read as a ghost of some other control sitting behind it.

    Alpha, not opacity -- a translucent *fill* under fully opaque children.
    `setWindowOpacity(0.93)` would wash the glyphs out with it, which the
    handoff calls out by name.

    `live` swaps the hairline for red. Red appears nowhere else in the
    product, which is exactly what lets the border alone say "recording"
    without a label; do not spend it on anything that is not live.
    """
    path = glass.rounded(rect, radius)
    surface.paint(painter, path, design.flow_color("BAR_BG"))

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        design.flow_color("BAR_BORDER_LIVE" if live else "BAR_BORDER")
    )
    painter.drawPath(path)


def paint_notch(painter: QPainter, width: float, height: float, *, enabled: bool) -> None:
    """The stills bar's "this opens a menu" triangle, in a control's
    bottom-right corner -- the same geometry and colour as its `_Notch`, so
    the two bars say it the same way.
    """
    metric = tokens.BarMetric
    leg = metric.NOTCH_TRIANGLE
    right = float(width - metric.NOTCH_INSET)
    bottom = height - metric.NOTCH_INSET - (metric.NOTCH_BOX - leg) / 2
    path = QPainterPath()
    path.moveTo(right, bottom - leg)
    path.lineTo(right, bottom)
    path.lineTo(right - leg, bottom)
    path.closeSubpath()
    painter.fillPath(
        path, design.bar_color("NOTCH_IDLE" if enabled else "TOOL_DISABLED_FG")
    )
