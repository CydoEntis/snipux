"""Flattening marks onto the image they were drawn on."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QPointF, QRectF, QSizeF
from PyQt6.QtGui import QImage, QPainter

from snipux.capture import Frame

from .base import Shape
from .obscuring import ObscuringShape
from .pixels import rounded_pixel_rect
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


def apply_crop(frame: Frame, shapes: list[Shape], crop_rect: QRectF) -> Frame:
    """Flatten `shapes` onto `frame.image`, then replace it outright with
    the pixels inside `crop_rect` (image-pixel coordinates, already
    normalized by the caller).

    Unlike every other shape, cropping isn't appended to a persistent shape
    list — it flattens what exists (so an annotation half-covering the crop
    region survives inside it) and produces a new base `Frame`, which is
    why this is a plain function rather than a method on `Crop`. Callers
    (Canvas.mouseReleaseEvent) are expected to clear their shape list after
    calling this, since it's now baked into the returned Frame's image.
    """
    flattened = render(frame.image, shapes)

    pixel_rect = rounded_pixel_rect(crop_rect).intersected(flattened.rect())
    if pixel_rect.width() <= 0 or pixel_rect.height() <= 0:
        # QImage.copy() treats a null (0x0) QRect as "copy the whole
        # image" rather than "copy nothing" — not what a degenerate crop
        # means here, so this is constructed directly instead.
        cropped_image = QImage()
    else:
        cropped_image = flattened.copy(pixel_rect)

    # Inverts Frame.crop()'s own pixels-per-logical-unit scaling
    # (capture.py, scale_x/scale_y) rather than re-deriving it, so a future
    # fix to that scaling math only has to land in one place.
    scale_x = frame.image.width() / frame.logical_size.width()
    scale_y = frame.image.height() / frame.logical_size.height()
    new_logical_origin = frame.logical_origin + QPointF(
        pixel_rect.x() / scale_x, pixel_rect.y() / scale_y
    )
    new_logical_size = QSizeF(
        pixel_rect.width() / scale_x, pixel_rect.height() / scale_y
    )

    return Frame(
        image=cropped_image,
        logical_origin=new_logical_origin,
        logical_size=new_logical_size,
    )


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
    return result
