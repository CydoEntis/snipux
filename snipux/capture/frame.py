"""The frozen frame: the captured pixels and the logical geometry they cover."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF
from PySide6.QtGui import QImage


@dataclass
class Frame:
    """A captured virtual-desktop image plus the logical geometry it covers.

    `logical_origin`/`logical_size` are in logical (unscaled) coordinates —
    the same space window managers report monitor geometry in. `image` is
    the actual captured pixels, which may be a different size than
    `logical_size` under display scaling. The ratio between them is derived
    per-axis in `crop()` rather than trusted from a reported DPI value,
    because fractional scaling setups misreport it (see CLAUDE.md).

    `screen_frames` is empty unless the screens differ in scale. One image
    holds one pixel density, so a desktop with a 150% laptop beside a 100%
    monitor cannot keep both at their own resolution in `image`: that is
    composited at the densest screen's scale (so nothing loses detail) and
    every screen's own grab, at its native resolution, is kept here as a
    `Frame` of its own logical rect. `crop()` takes from whichever one holds
    the whole rect, so a snip inside one monitor comes back as that
    monitor's real pixels rather than a resample of them, and a non-empty
    tuple is also how `overlay.open_overlay` knows no single window can
    show this frame correctly.
    """

    image: QImage
    logical_origin: QPointF
    logical_size: QSizeF
    screen_frames: "tuple[Frame, ...]" = field(default_factory=tuple)

    def crop(self, logical_rect: QRectF) -> "Frame":
        """Return a new `Frame` covering `logical_rect` of this frame.

        `logical_rect` is in the same absolute, virtual-desktop coordinate
        space as `logical_origin` — it is not re-zeroed to this frame. The
        returned `Frame`'s `logical_origin`/`logical_size` are exactly
        `logical_rect`'s top-left/size, so callers (overlay, editor) can keep
        reasoning in logical coordinates after cropping.

        Scaling uses independent x/y ratios (image pixels per logical unit
        on each axis) rather than one scalar, since nothing guarantees the
        two axes scale identically — a single shared ratio would silently
        produce wrong crops on a mixed-DPI multi-monitor setup.

        A rect that lies wholly on one of `screen_frames` is cut from that
        screen's own native image instead (see the class docstring); only a
        rect straddling screens of different scale falls back to the
        composite.

        An empty rect -- or one too thin to cover a single pixel -- comes
        back with a null image.
        """
        for screen_frame in self.screen_frames:
            screen_rect = QRectF(screen_frame.logical_origin, screen_frame.logical_size)
            if screen_rect.contains(logical_rect):
                return screen_frame.crop(logical_rect)

        pixel_rect = self._pixel_rect(logical_rect)
        # Nothing selected is nothing to show. `QImage.copy` reads an empty
        # rect as "all of it" and answered with the whole desktop.
        cropped_image = QImage() if pixel_rect.isEmpty() else self.image.copy(pixel_rect)

        return Frame(
            image=cropped_image,
            logical_origin=QPointF(logical_rect.x(), logical_rect.y()),
            logical_size=QSizeF(logical_rect.width(), logical_rect.height()),
        )

    def _pixel_rect(self, logical_rect: QRectF) -> QRect:
        """`logical_rect` (absolute, logical) in pixels of this image."""
        scale_x = self.image.width() / self.logical_size.width()
        scale_y = self.image.height() / self.logical_size.height()

        # Translate the absolute logical rect into image-local coordinates
        # by subtracting this frame's origin *before* scaling — this is
        # what keeps a negative virtual-desktop origin (a monitor above or
        # left of the primary) correct.
        px_x = (logical_rect.x() - self.logical_origin.x()) * scale_x
        px_y = (logical_rect.y() - self.logical_origin.y()) * scale_y

        # Width/height are the *difference* of rounded edges, not an
        # independently-rounded width/height. Under fractional scaling
        # (1.25x, 1.5x — GNOME's common case) rounding width separately from
        # x can put a crop's right edge a pixel away from where the next
        # crop's left edge rounds to, so adjacent crops would fail to tile
        # exactly. Rounding both edges and subtracting keeps them consistent.
        left = round(px_x)
        top = round(px_y)
        right = round(px_x + logical_rect.width() * scale_x)
        bottom = round(px_y + logical_rect.height() * scale_y)

        return QRect(left, top, right - left, bottom - top)
