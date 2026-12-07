"""The marks that replace what is under them: blur, pixelate, redact, blackout."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from snipux import design

from .base import Shape, rect_from_corners
from .pixels import clamped_pixel_rect


@dataclass
class ObscuringShape(Shape):
    """Blur/Pixelate: shapes that replace already-rendered pixels rather
    than paint onto a painter. Unlike every other Shape, correctness here
    depends on reading pixels that reflect every shape drawn before this
    one in the list — render() special-cases this base class, closing the
    QPainter it was holding open before apply() runs and reopening a fresh
    one afterwards, per CLAUDE.md's rule against reading a QPixmap/QImage
    while a QPainter is still active on it.

    `strength` is the tray's Strength slider (docs/design/overlay-redesign.md's
    "Blur tray"), range `Metric.BLUR_MIN`-`Metric.BLUR_MAX`, defaulting to
    `Metric.BLUR_DEFAULT` here so a shape built without the tray (tests,
    programmatic callers) still gets the same effect the UI defaults to.

    `strength` is not one of the lengths `_scaled` stretches, though it
    reads like one -- a pixelate block is about `strength` pixels across.
    It is already in the frozen frame's own physical pixels wherever it
    shows: the overlay bakes a committed blur into the frame image itself
    (`OverlayWindow._base_layer_image`), and `render_selection` applies it
    to the crop of that same image. Screen and export already agree;
    scaling it on export would make the export blockier than the screen by
    the crop's ratio.
    """

    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    strength: int = design.tokens.Metric.BLUR_DEFAULT

    # The one difference between Blur and Pixelate: which interpolation the
    # final upscale uses. Smooth blends block edges into a blur; nearest
    # neighbour keeps them hard, producing visible blocks. Overridden by
    # each subclass rather than duplicating the rest of apply()'s pipeline.
    # ClassVar so dataclass doesn't turn it into a per-instance __init__
    # field — it's a per-type constant, not shape state.
    _upscale_mode: ClassVar[Qt.TransformationMode] = Qt.TransformationMode.SmoothTransformation

    def pixel_rect(self, bounds: QRect) -> QRect | None:
        """The pixels this obscures of an image whose own are `bounds`, or
        None when there are none."""
        return clamped_pixel_rect(self.start, self.end, bounds)

    def sample_size(self, pixel_rect: QRect) -> tuple[int, int]:
        """How few pixels what is under `pixel_rect` is averaged down to."""
        return (
            max(1, pixel_rect.width() // self.strength),
            max(1, pixel_rect.height() // self.strength),
        )

    def apply(self, image: QImage) -> QImage:
        """Return a new QImage: `image` with this shape's rect replaced by
        an obscured version. Does not mutate `image` in place, matching
        the copy-on-write discipline render() itself follows.

        Obscures by downscaling the sampled patch to `1/strength` then
        scaling it back up — per docs/design/overlay-redesign.md's "blur"
        entry. `drawImage()` below replaces the rect's pixels outright
        rather than drawing a translucent effect over the original
        content, which is what makes this destructive: the source pixels
        are gone from the returned image, not merely covered, so they
        cannot be recovered from the export. The averaging a smooth
        downscale performs is what produces the blur/pixelate effect, so
        no manual convolution and no numpy/Pillow/OpenCV dependency, per
        CLAUDE.md.
        """
        pixel_rect = self.pixel_rect(image.rect())
        if pixel_rect is None:
            return image  # degenerate/out-of-bounds rect: no-op

        patch = image.copy(pixel_rect)
        small = patch.scaled(
            *self.sample_size(pixel_rect),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        obscured = small.scaled(
            pixel_rect.width(),
            pixel_rect.height(),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            self._upscale_mode,
        )

        result = QImage(image)
        painter = QPainter(result)
        painter.drawImage(pixel_rect, obscured)
        painter.end()  # closed before this apply() call returns the image
        return result

    def draw(self, painter: QPainter) -> None:
        # Concrete (not abstract) only to satisfy Shape's own abstract
        # draw() — render() never calls this for an ObscuringShape, it
        # calls apply() instead. Raises rather than silently no-op-ing so a
        # caller that bypasses render()'s isinstance check fails loudly.
        raise NotImplementedError("ObscuringShape uses apply(), not draw()")

    def hit_test(self, point: QPointF) -> bool:
        # The whole filled patch counts as the mark, unlike a stroke-only
        # shape's outline -- so no HIT_TOLERANCE slack is added here, same
        # as the analogous case in editor's own hit-testing.
        return rect_from_corners(self.start, self.end).contains(point)


@dataclass
class Blur(ObscuringShape):
    """Obscures its rect by downscaling then upscaling with smooth
    (bilinear) interpolation on both steps — the default `_upscale_mode`
    ObscuringShape.apply() already uses, so nothing to override here beyond
    the type itself.
    """


@dataclass
class Pixelate(ObscuringShape):
    """Obscures its rect the same way `Blur` does, except the final
    upscale uses nearest-neighbour (`FastTransformation`) instead of
    smooth interpolation, producing hard block edges — genuinely
    distinguishable from `Blur`'s soft result over the same region.
    """

    _upscale_mode: ClassVar[Qt.TransformationMode] = Qt.TransformationMode.FastTransformation


@dataclass
class Redact(ObscuringShape):
    """Replaces its rect with opaque black -- the one obscuring shape whose
    result carries nothing of what was underneath.

    Blur and Pixelate average the original pixels, so what they export is
    still a function of the text they covered, and short strings (PINs,
    card numbers, keys) can be recovered by rendering candidates the same
    way and comparing. A solid fill has no such function to invert, which
    is why automatic hiding of sensitive text uses this and not the other
    two.

    `strength` is inherited and ignored: there is no degree of black.
    """

    _FILL = QColor("#000000")

    def apply(self, image: QImage) -> QImage:
        pixel_rect = clamped_pixel_rect(self.start, self.end, image.rect())
        if pixel_rect is None:
            return image

        result = QImage(image)
        painter = QPainter(result)
        painter.fillRect(pixel_rect, self._FILL)
        painter.end()  # closed before this apply() call returns the image
        return result


@dataclass
class Blackout(Redact):
    """The stills bar's Blackout: a `Redact` in the bar's own near-black.

    A subclass rather than a colour on `Redact` itself, so Hide sensitive's
    boxes keep exactly the fill they have always exported, while
    `_hide_sensitive_text` still counts a region the user blacked out by
    hand as already covered.
    """

    _FILL = QColor(design.tokens.BLACKOUT_FILL)
