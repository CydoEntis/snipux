"""The watermark (#69), which is not a mark.

Nobody draws it, the undo stack and the eraser never see it, and it is in no
list of shapes: it is laid over the whole capture once, above every mark, by
whatever paints the capture -- the overlay's live preview, and
`render_selection`'s export.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from snipux import design


_WATERMARK_CORNERS = frozenset(corner for corner, _name in design.tokens.WATERMARK_CORNERS)

# Resolved on first use rather than per paint: the overlay repaints at the
# marching ants' rate, and asking the font database for every family it has
# thirty times a second would be most of the cost of a preview.
_watermark_family: str | None = None


def _watermark_font(logical_px: float, scale: float, family: str = "") -> QFont:
    """The text mark's type at `logical_px`, drawn `scale` painter pixels to
    a logical one, in `family` -- or the app's UI font when that is "".
    Measuring and painting both come through here, so a family Qt has to
    substitute for is substituted the same way for both.

    Whole logical pixels first, and only then scaled, as `Text._font` does:
    rounding once in each space keeps the export's type the screen's at the
    crop's ratio, rather than two sizes rounded apart.
    """
    global _watermark_family
    if _watermark_family is None:
        _watermark_family = design.font_families().ui
    metric = design.tokens.WatermarkMetric
    font = QFont(family or _watermark_family)
    font.setPixelSize(max(1, round(max(1, round(logical_px)) * scale)))
    font.setWeight(QFont.Weight(design.tokens.WatermarkFont.MARK_WEIGHT))
    font.setLetterSpacing(
        QFont.SpacingType.AbsoluteSpacing, metric.TEXT_TRACKING * font.pixelSize()
    )
    return font


@dataclass(frozen=True)
class Watermark:
    """A mark stamped once on a whole capture: a line of `text`, or an
    `image`, in one `corner`, at `opacity` percent.

    One rule places it for both of the things that paint it, so a preview
    and an export cannot disagree. The layout is worked out in logical
    pixels against the capture, and only then mapped into the space the
    painter is in: `scale` is the painter's pixels per logical pixel -- 1.0
    on the overlay, whose window coordinates are logical, and the crop's
    ratio on export, whose pixels are physical. The inset and every size go
    through it, so a mark exported from a 1.5x monitor covers one and a half
    times the pixels, exactly as its preview did on that monitor.

    Its height follows the capture (`WatermarkMetric.MARK_H_SHARE`, held
    between `MARK_H_MIN` and `MARK_H_MAX`) and it always fits inside the
    capture's insets. An image is drawn as it is, never stretched past its
    own pixels: that cap is counted in the frame's pixels, `pixel_ratio` of
    them to a logical pixel, whichever space the painter is in. On export
    that is `scale` again; the overlay passes its frame's ratio. Text is the
    spec's placeholder chip grown to the mark's height, elided if the
    capture is too narrow for it.
    """

    corner: str
    opacity: int
    text: str = ""
    image: QImage | None = None
    # The text mark's own look, from Settings. `color` None is the plate's
    # light type; `font_family` "" is the app's UI font. Without `backing`
    # there is no plate, and a thin halo in the opposite lightness keeps the
    # type readable over whatever the corner holds.
    color: QColor | None = None
    font_family: str = ""
    backing: bool = True

    def __post_init__(self) -> None:
        if self.corner not in _WATERMARK_CORNERS:
            raise ValueError(f"not a watermark corner: {self.corner!r}")
        low, high = design.tokens.WATERMARK["opacity_range"]
        if not low <= self.opacity <= high:
            raise ValueError(f"watermark opacity {self.opacity} is outside {low}-{high}")

    def rect(
        self, area: QRectF, scale: float = 1.0, pixel_ratio: float | None = None
    ) -> QRectF | None:
        """Where the mark lands on a capture covering `area`, in `area`'s own
        space -- or None where there is nothing to stamp, or no room inside
        the capture's insets to stamp it."""
        layout = self._layout(area, scale, pixel_ratio)
        return None if layout is None else layout[0]

    def paint(
        self,
        painter: QPainter,
        area: QRectF,
        scale: float = 1.0,
        pixel_ratio: float | None = None,
    ) -> None:
        """Paint the mark on a capture covering `area` -- see `rect`."""
        layout = self._layout(area, scale, pixel_ratio)
        if layout is None:
            return
        rect, text, grow = layout
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(painter.opacity() * self.opacity / 100)
        if self.image is not None:
            painter.drawImage(rect, self.image)
        else:
            self._paint_text(painter, rect, text, grow, scale)
        painter.restore()

    def _paint_text(
        self, painter: QPainter, rect: QRectF, text: str, grow: float, scale: float
    ) -> None:
        metric = design.tokens.WatermarkMetric
        font = _watermark_font(metric.TEXT_PX * grow, scale, self.font_family)
        ink = QColor(self.color) if self.color is not None else design.watermark_color("MARK_TEXT")
        if not self.backing:
            self._paint_haloed_text(painter, rect, text, font, ink)
            return
        radius = metric.TEXT_RADIUS * grow * scale
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.watermark_color("MARK_PLATE"))
        painter.drawRoundedRect(rect, radius, radius)
        pad_h = metric.TEXT_PAD[1] * grow * scale
        painter.setFont(font)
        painter.setPen(ink)
        # Not clipped to the chip: the text was measured at the logical size,
        # and whole-pixel type at another scale can run a pixel wider than the
        # chip scaled from it.
        painter.drawText(
            rect.adjusted(pad_h, 0, -pad_h, 0),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip),
            text,
        )

    @staticmethod
    def _paint_haloed_text(
        painter: QPainter, rect: QRectF, text: str, font: QFont, ink: QColor
    ) -> None:
        """`text` centred in `rect` with no plate: a halo in the opposite
        lightness under the fill, so light type still reads on a light
        corner and dark type on a dark one. As a path, because a stroke
        can only follow an outline, and the fill uses the same path so the
        two cannot drift apart.
        """
        metrics = QFontMetricsF(font)
        advance = metrics.horizontalAdvance(text)
        baseline = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2
        path = QPainterPath()
        path.addText(QPointF(rect.center().x() - advance / 2, baseline), font, text)
        halo = design.watermark_color(
            "MARK_HALO_DARK" if ink.lightnessF() > 0.5 else "MARK_HALO_LIGHT"
        )
        width = max(1.0, font.pixelSize() * design.tokens.WatermarkMetric.HALO_SHARE)
        pen = QPen(halo, width)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(path, pen)
        painter.fillPath(path, ink)

    def _layout(
        self, area: QRectF, scale: float, pixel_ratio: float | None
    ) -> tuple[QRectF, str, float] | None:
        """`(rect in area's space, the text as it fits, how far the text
        chip grew)`, or None -- see `rect`."""
        if scale <= 0:
            return None
        metric = design.tokens.WatermarkMetric
        inset = design.tokens.WATERMARK["inset"]

        # The capture, and the room inside its insets: logical pixels.
        capture = QSizeF(area.width() / scale, area.height() / scale)
        room = QSizeF(capture.width() - 2 * inset, capture.height() - 2 * inset)
        if room.width() <= 0 or room.height() <= 0:
            return None
        height = max(
            metric.MARK_H_MIN,
            min(min(capture.width(), capture.height()) * metric.MARK_H_SHARE, metric.MARK_H_MAX),
        )
        if self.image is not None:
            fitted = self._fit_image(height, capture, room, pixel_ratio or scale)
        else:
            fitted = self._fit_text(height, room)
        if fitted is None:
            return None
        size, text, grow = fitted

        left = inset if self.corner in ("tl", "bl") else capture.width() - inset - size.width()
        top = inset if self.corner in ("tl", "tr") else capture.height() - inset - size.height()
        rect = QRectF(
            area.x() + left * scale,
            area.y() + top * scale,
            size.width() * scale,
            size.height() * scale,
        )
        return rect, text, grow

    def _fit_image(
        self, height: float, capture: QSizeF, room: QSizeF, pixel_ratio: float
    ) -> tuple[QSizeF, str, float] | None:
        """The image `height` tall, or smaller where `room`, the capture's
        width or the image's own pixels hold it to less. Logical pixels."""
        if self.image.isNull():
            return None
        natural_w, natural_h = self.image.width(), self.image.height()
        height = min(height, natural_h / pixel_ratio)
        width = height * natural_w / natural_h
        widest = min(capture.width() * design.tokens.WatermarkMetric.MARK_W_SHARE, room.width())
        if width > widest:
            height *= widest / width
            width = widest
        if height > room.height():
            width *= room.height() / height
            height = room.height()
        return QSizeF(width, height), "", 1.0

    def _fit_text(self, height: float, room: QSizeF) -> tuple[QSizeF, str, float] | None:
        """The spec's chip grown to `height`, and the text elided to `room`.
        Logical pixels."""
        if not self.text:
            return None
        metric = design.tokens.WatermarkMetric
        height = min(height, room.height())
        pad_v, pad_h = metric.TEXT_PAD
        grow = height / (metric.TEXT_PX + 2 * pad_v)
        metrics = QFontMetricsF(_watermark_font(metric.TEXT_PX * grow, 1.0, self.font_family))
        pad = pad_h * grow
        text = metrics.elidedText(self.text, Qt.TextElideMode.ElideRight, room.width() - 2 * pad)
        if not text:
            return None
        width = min(metrics.horizontalAdvance(text) + 2 * pad, room.width())
        return QSizeF(width, height), text, grow
