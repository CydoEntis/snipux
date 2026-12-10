"""The eyedropper: the next click takes a colour out of the frozen frame,
with the loupe showing which pixel it would be.

It borrows that one click: the tool in hand stays the tool in hand. The
colour becomes the ink, and its value is copied as well.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QGuiApplication, QPainter, QRegion

from snipux import design, output
from snipux.i18n import tr
from snipux.overlay import chips, loupe
from snipux.overlay.loupe import hex_of, rgb_of
from snipux.overlay.part import OverlayPart
from snipux.overlay.selectionpainting import REPAINT_MARGIN


class Eyedropper(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.active = False

    def set_active(self, active: bool) -> None:
        self.active = active
        self.window.fade.sync()

    def toggle(self) -> None:
        if not self.cancel():
            self.start()

    def start(self) -> None:
        window = self.window
        window.menus.close()
        # The eraser would take the click first.
        window.tools.set_eraser_active(False)
        self.set_active(True)
        window.update()

    def cancel(self) -> bool:
        """Hand the pointer back to the tool in hand. False if the eyedropper
        did not have it."""
        if not self.active:
            return False
        window = self.window
        window.tools.set_eraser_active(window.bar.active_tool == "eraser")
        self.set_active(False)
        window.update()
        return True

    def is_over(self, cursor: QPointF | None) -> bool:
        """Whether a press at `cursor` would pick a colour. Outside the
        selection it would start a new one instead, so a loupe there would
        promise what a click could not take."""
        return cursor is not None and self.window.selection.contains(cursor)

    def color_at(self, point: QPointF) -> QColor:
        """The frame's own pixel under `point` (window-local): never read
        back off this widget, which would show the loupe over it."""
        desk = self.window.desk
        image = desk.frame.image
        scale_x, scale_y = desk.frame_scale(self.window.rect())
        x = max(0, min(round(point.x() * scale_x), image.width() - 1))
        y = max(0, min(round(point.y() * scale_y), image.height() - 1))
        return image.pixelColor(x, y)

    def pick_at(self, point: QPointF) -> None:
        """Take the colour under `point` as the ink, and copy it: hex, or
        `rgb(...)` with Shift held."""
        shift = QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier
        colour = self.color_at(point)
        value = (rgb_of if shift else hex_of)(colour)
        output.copy_text_to_clipboard(value)
        self.window.notices.say("eyedropper", tr("Copied {value}", value=value))
        self.cancel()
        self.window.tools.set_colour(colour.name())
        self.window.menus.open("style")

    def sizing(self) -> bool:
        """Whether an edge of the selection is being dragged, which the loupe
        is as much use for as for a colour."""
        window = self.window
        return window.region_drag.is_active or window.reframing.handle is not None

    def rects(self, cursor: QPointF) -> tuple[QRectF, QRectF]:
        """Where the loupe box and its hex chip go, window-local: clear of
        every piece of showing chrome and inside the monitor under the
        pointer, rather than this window, which can span the whole desk."""
        desk = self.window.desk
        readout_size = chips.icon_chip_size(hex_of(self.color_at(cursor)))
        monitor = desk.to_local_rect(desk.monitor_at(desk.to_absolute(cursor)))
        chrome = self.window.fade.rects_to_keep_clear()
        return loupe.rects(cursor, readout_size, monitor, chrome)

    def region(self, cursor: QPointF | None) -> QRegion:
        """What `paint` draws with the pointer at `cursor`, window-local."""
        region = QRegion()
        if not self.is_over(cursor):
            return region
        margin = REPAINT_MARGIN
        for rect in self.rects(cursor):
            region += rect.toAlignedRect().adjusted(-margin, -margin, margin, margin)
        return region

    def paint(self, painter: QPainter) -> None:
        window = self.window
        cursor = window.placement.cursor_pos
        picking = self.active and self.is_over(cursor)
        if cursor is None or not (picking or self.sizing()):
            return
        zoomed = loupe.magnified(
            window.desk.frame.image, cursor, window.desk.frame_scale(window.rect())
        )
        if zoomed is None:
            return
        box, readout = self.rects(cursor)
        painter.drawImage(box, zoomed)

        center = box.center()
        painter.setPen(loupe.LOUPE_CROSSHAIR_COLOR)
        painter.drawLine(QPointF(box.left(), center.y()), QPointF(box.right(), center.y()))
        painter.drawLine(QPointF(center.x(), box.top()), QPointF(center.x(), box.bottom()))
        if picking:
            _paint_readout(painter, readout, self.color_at(cursor))


def _paint_readout(painter: QPainter, rect: QRectF, colour: QColor) -> None:
    """A swatch of `colour`, then its hex, in the Frozen pill's look."""
    font = chips.frozen_font()
    fm = QFontMetricsF(font)
    swatch_size = chips.FROZEN_ICON_SIZE

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(design.color("CHIP_DARK_BG"))
    painter.drawRoundedRect(rect, chips.CHIP_RADIUS, chips.CHIP_RADIUS)

    swatch = QRectF(
        QPointF(rect.left() + chips.CHIP_PAD_H, rect.top() + (rect.height() - swatch_size) / 2),
        QSizeF(swatch_size, swatch_size),
    )
    painter.setBrush(colour)
    painter.setPen(design.color("CHIP_DARK_FG"))
    painter.drawRoundedRect(swatch, 3, 3)

    text_x = swatch.left() + swatch_size + chips.FROZEN_INNER_GAP
    baseline = rect.top() + (rect.height() - fm.height()) / 2 + fm.ascent()
    painter.setFont(font)
    painter.setPen(design.color("CHIP_DARK_FG"))
    painter.drawText(QPointF(text_x, baseline), hex_of(colour))
