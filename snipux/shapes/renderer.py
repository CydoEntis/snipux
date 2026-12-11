"""Flattening marks onto the image they were drawn on."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QTransform

from snipux.capture import Frame

from .base import Shape
from .obscuring import ObscuringShape
from .spotlight import Spotlight
from .transform import transformed
from .watermark import Watermark


class _Flattening:
    """The copy being painted, and the one painter open on it.

    What reads pixels back is given them with that painter closed
    (`replace_with`): one left open is not guaranteed to have flushed pending
    strokes where a plain pixel read would see them.
    """

    def __init__(self, base_image: QImage):
        # A cheap copy, by Qt's implicit sharing, until the painter writes to
        # it -- and what makes "never mutates base_image" hold.
        self.image = QImage(base_image)
        self._open()

    def _open(self) -> None:
        self.painter = QPainter(self.image)
        self.painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    def replace_with(self, apply: Callable[[QImage], QImage]) -> None:
        self.painter.end()
        self.image = apply(self.image)
        self._open()

    def close(self) -> None:
        # isActive() because `replace_with` ends the painter before rebinding
        # it, so an exception between the two leaves nothing to close.
        if self.painter.isActive():
            self.painter.end()


def render(base_image: QImage, shapes: list[Shape]) -> QImage:
    """Flatten `shapes` onto a copy of `base_image`, in list order.

    An `ObscuringShape` (`Blur`/`Pixelate`/`Redact`) reads already-rendered
    pixels rather than painting onto a painter, so it is applied with the
    painter closed, and whatever follows it gets a fresh one. `Spotlight` is
    the one not applied individually: every `Spotlight` in `shapes` is
    flattened in one `Spotlight.apply_all()` call, the first time any of them
    is reached, so several combine into a single dim with several holes
    rather than each redimming the last one's (see `Spotlight`).

    A `StepMarker`'s number is whatever `next_step_number()` gave it when it
    was made: nothing here recomputes one from list order.
    """
    spotlights = [shape for shape in shapes if isinstance(shape, Spotlight)]
    spotlights_done = False
    flattening = _Flattening(base_image)
    # try/finally, not a plain sequence: one shape raising out of draw() --
    # ObscuringShape.draw() does so by design, and a shape built by replace()
    # can dodge check_style -- would otherwise leave this painter open on the
    # image, and the caller reads it straight back.
    try:
        for shape in shapes:
            if isinstance(shape, Spotlight):
                if not spotlights_done:
                    flattening.replace_with(lambda image: Spotlight.apply_all(image, spotlights))
                    spotlights_done = True
            elif isinstance(shape, ObscuringShape):
                flattening.replace_with(shape.apply)
            else:
                shape.draw(flattening.painter)
    finally:
        flattening.close()
    return flattening.image


def _into_crop(cropped: Frame, origin: QPointF):
    """`(map_point, length_scale)`: what takes a point, and a length, from
    the overlay window's space to `cropped`'s own pixels.

    `origin` is the crop's top-left in the window's space.

    A length has no axis -- a stroke's width runs across it, a dash along it,
    a badge's radius every way -- so it takes one ratio for both; the two
    differ only by the crop's rounding. A length left out of it exports
    smaller than the screen drew it by this ratio, and a dash left out repeats
    more often along its edge, a different pattern from the screen's. An
    overlay selection is whole logical pixels, so at 1x the crop is exactly as
    many image pixels and this is exactly 1.0: nothing painted there moves.
    """
    logical_width = cropped.logical_size.width()
    logical_height = cropped.logical_size.height()
    scale_x = cropped.image.width() / logical_width if logical_width else 1.0
    scale_y = cropped.image.height() / logical_height if logical_height else 1.0

    def to_cropped_pixel(point: QPointF) -> QPointF:
        local = point - origin
        return QPointF(local.x() * scale_x, local.y() * scale_y)

    return to_cropped_pixel, (scale_x + scale_y) / 2


def render_selection(
    frame: Frame,
    shapes: list[Shape],
    selection: QRectF,
    watermark: Watermark | None = None,
    outline: QPainterPath | None = None,
) -> QImage:
    """Export the annotated selection as a flattened `QImage`.

    `selection` and every point in `shapes` are in overlay-window coordinates
    -- local to `frame`'s own top-left (see this package's docstring) -- never
    in the absolute virtual-desktop space `frame.logical_origin`/
    `Frame.crop()` use, or in `frame.image`'s own pixel space, which can
    differ from both under display scaling.

    This is the one translation docs/design/overlay-redesign.md's "Ink lives
    in screen coordinates" describes: `selection` is offset back onto
    `frame.logical_origin` for `Frame.crop()`'s sake, then every mark is
    shifted by `-selection`'s own origin and scaled, lengths and all, by the
    crop's image pixels per logical pixel before `render()` flattens them. A
    mark that lands outside the cropped image is simply never painted there,
    which keeps this consistent with the live ink layer's clip rect without an
    explicit clip.

    `watermark`, when there is one, is stamped last, once, above every mark
    and over the whole crop, at the same ratio as every mark's lengths -- its
    inset and size are logical pixels too. It never joins `shapes`, so nothing
    that edits marks can reach it.
    """
    cropped = frame.crop(selection.translated(frame.logical_origin))
    to_cropped_pixel, length_scale = _into_crop(cropped, selection.topLeft())
    mapped = [transformed(shape, to_cropped_pixel, length_scale) for shape in shapes]
    result = render(cropped.image, mapped)
    if watermark is not None:
        painter = QPainter(result)
        watermark.paint(painter, QRectF(result.rect()), length_scale)
        painter.end()
    if outline is not None:
        result = _mask_outside(result, _outline_in_crop(outline, to_cropped_pixel))
    return result


def _outline_in_crop(outline: QPainterPath, to_cropped_pixel) -> QPainterPath:
    """`outline` moved and scaled as `to_cropped_pixel` moves a point. The
    map is affine, so three points fix it."""
    origin = to_cropped_pixel(QPointF(0, 0))
    across = to_cropped_pixel(QPointF(1, 0)) - origin
    down = to_cropped_pixel(QPointF(0, 1)) - origin
    transform = QTransform(
        across.x(), across.y(), down.x(), down.y(), origin.x(), origin.y()
    )
    return transform.map(outline)


def _mask_outside(image: QImage, path: QPainterPath) -> QImage:
    """A copy of `image` with every pixel outside `path` transparent. The
    mask is composited with DestinationIn, which zeroes the whole image
    outside it; filling the path onto `image` would only touch its own
    pixels."""
    result = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    mask = QImage(result.size(), QImage.Format.Format_ARGB32_Premultiplied)
    mask.fill(Qt.GlobalColor.transparent)
    painter = QPainter(mask)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0))
    painter.drawPath(path)
    painter.end()
    painter = QPainter(result)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.drawImage(0, 0, mask)
    painter.end()
    return result
