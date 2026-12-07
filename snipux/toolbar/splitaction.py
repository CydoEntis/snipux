"""The bar's primary action: a destination, and a caret for the others."""

from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.i18n import tr

# The destinations are identifiers the bar dispatches on; this is what the
# face shows for each.
_FACE_LABELS = {"Copy": tr("Copy"), "Save": tr("Save"), "Open": tr("Open"), "Pin": tr("Pin")}


def _label_font() -> QFont:
    """The split action's label font."""
    font = QFont(design.font_families().ui)
    size, weight = design.tokens.BarFont.SPLIT
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


class _SplitAction(QWidget):
    """The bar's primary action: a destination on the face, and a caret
    that offers the other two.

    The handoff's stills bar leads with one of these rather than a row of
    equal icon buttons -- "the chooser sets the split button's face; the
    chevron always offers the other two", so the destination picked before
    the snip is the one already under the cursor, and changing your mind
    costs a menu rather than a hunt.

    Two hit areas, one control: pressing the face fires the destination,
    pressing the caret opens the menu. The seam between them is drawn, so
    which half a click will land in is visible before the click.
    """

    activated = Signal(str)
    menuRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._destination = "Copy"
        self._icon_name = "copy"
        self._hovered_half = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(design.tokens.BarMetric.BTN)
        self._relayout()

    def destination(self) -> str:
        return self._destination

    def set_destination(self, destination: str, icon_name: str) -> None:
        self._destination = destination
        self._icon_name = icon_name
        self._relayout()

    def _label(self) -> str:
        return _FACE_LABELS.get(self._destination, self._destination)

    def _relayout(self) -> None:
        metric = design.tokens.BarMetric
        text = QFontMetricsF(_label_font()).horizontalAdvance(self._label())
        # Rounded up: a face a fraction of a pixel narrow clips the label's
        # last glyph, and the fallback faces this runs in are measured, not
        # the Plex the handoff's widths assume.
        self._face_w = math.ceil(
            metric.SPLIT_PAD_H + metric.SPLIT_ICON + metric.SPLIT_GAP + text + metric.SPLIT_PAD_H
        )
        # The seam is a pixel of its own between the halves, as the spec
        # draws it, rather than a line painted over the face's edge.
        self.setFixedWidth(self._face_w + 1 + metric.SPLIT_CARET_W)
        self.updateGeometry()
        self.update()

    def _half_at(self, x: float) -> str:
        return "face" if x < self._face_w else "caret"

    def mouseMoveEvent(self, event) -> None:
        half = self._half_at(event.position().x())
        if half != self._hovered_half:
            self._hovered_half = half
            self.update()

    def leaveEvent(self, event) -> None:
        self._hovered_half = None
        self.update()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if not self.rect().contains(event.position().toPoint()):
            return
        if self._half_at(event.position().x()) == "caret":
            self.menuRequested.emit()
        else:
            self.activated.emit(self._destination)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text_colour = design.bar_color("ACCENT_FG")
        self._paint_ground(painter)
        self._paint_face(painter, text_colour)
        # The seam: which half a click lands in has to be visible before
        # the click, or a split button is just a button that sometimes does
        # something else.
        painter.fillRect(
            QRectF(self._face_w, 0, 1, self.height()), design.bar_color("SPLIT_SEAM")
        )
        self._paint_caret(painter, text_colour)
        painter.end()

    def _paint_ground(self, painter: QPainter) -> None:
        radius = design.tokens.BarMetric.BTN_RADIUS
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), radius, radius)
        fill = design.bar_color("ACCENT")
        painter.fillPath(shape, fill)
        if self._hovered_half is None:
            return
        # Only the half under the pointer brightens: the two halves do
        # different things, so hover has to say which one is live.
        caret_left = self._face_w + 1
        half = (
            QRectF(0, 0, self._face_w, self.height())
            if self._hovered_half == "face"
            else QRectF(caret_left, 0, self.width() - caret_left, self.height())
        )
        clip = QPainterPath()
        clip.addRect(half)
        painter.fillPath(shape.intersected(clip), fill.lighter(106))

    def _paint_face(self, painter: QPainter, colour: QColor) -> None:
        metric = design.tokens.BarMetric
        x = float(metric.SPLIT_PAD_H)
        size = metric.SPLIT_ICON
        pixmap = design.icon(self._icon_name, colour).pixmap(size, size)
        painter.drawPixmap(round(x), round((self.height() - size) / 2), pixmap)
        x += size + metric.SPLIT_GAP

        painter.setFont(_label_font())
        painter.setPen(colour)
        painter.drawText(
            QRectF(x, 0, self._face_w - x, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label(),
        )

    def _paint_caret(self, painter: QPainter, colour: QColor) -> None:
        metric = design.tokens.BarMetric
        caret = metric.CHEVRON
        pixmap = design.icon("chevron", colour).pixmap(caret, caret)
        painter.drawPixmap(
            round(self._face_w + 1 + (metric.SPLIT_CARET_W - caret) / 2),
            round((self.height() - caret) / 2),
            pixmap,
        )
