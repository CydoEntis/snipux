"""The overlay's ink caches: the images a repaint composes from the frozen
frame and the committed marks, and each mark's bounds.

A repaint happens on every mouse move of a drag and every tick of the
marching ants, and none of what is held here changes at that rate: marks
change only through the `MarkStore`, and the frame only on a delayed
re-capture. `InkLayers` builds each image when what it was built from
changes and hands the same one back until then.

It has no need of the window: it is handed the frame, the marks and the sizes
to build for, and returns images. That keeps every cache and the rule for
when it is stale in one place, away from the code that decides what to paint.

Coordinates: marks are in the caller's window-local logical pixels
throughout. The base and covered images are in the frame's own pixels;
the ink layer is window-sized, at the device pixel ratio it is given.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from snipux.capture import Frame
from snipux.overlay.markbounds import mark_bounds
from snipux.shapes import ObscuringShape, Shape, Spotlight, render_selection


def covered_mark_count(marks: Sequence[Shape]) -> int:
    """How many leading marks have to be flattened together because an
    obscuring mark was drawn over ink: everything up to and including
    the last obscuring mark, or 0 when no ink comes before one.

    0 is the ordinary case, and leaves painting exactly as it was:
    obscuring marks baked into Layer 1, ink drawn live over them.
    """
    last = max(
        (index for index, shape in enumerate(marks) if isinstance(shape, ObscuringShape)),
        default=-1,
    )
    if any(not isinstance(shape, ObscuringShape) for shape in marks[:last]):
        return last + 1
    return 0


class InkLayers:
    """One overlay window's cached layers. See the module docstring."""

    def __init__(self) -> None:
        # So a repaint for something else -- a pen stroke, a resize drag,
        # the marching ants -- does not redo blur and pixelate's sampling.
        self._base_layer_cache: tuple[tuple, QImage] | None = None
        # Cached output of `covered_ink_image`, with what it was built
        # from: the frame, the marks themselves and each obscuring mark's
        # geometry. Holding the marks rather than their ids is what makes
        # an identity check safe after one of them has been freed.
        self._covered_ink_cache: tuple[Frame, tuple[Shape, ...], tuple, QImage] | None = None
        # id(mark) -> its bounds; dropped whenever the marks change.
        self._mark_bounds_cache: dict[int, QRectF | None] | None = None
        # (key, the marks drawn on it, the image) -- see `ink_layer_image`.
        self._ink_layer_cache: tuple[tuple, tuple[Shape, ...], QImage] | None = None

    def marks_changed(self) -> None:
        """The marks are no longer the ones the bounds were worked out
        for. The images check for themselves; see each method."""
        self._mark_bounds_cache = None

    def release_ink_layer(self) -> None:
        """Let go of the ink layer: a window-sized image, not worth
        holding while nothing shows it."""
        self._ink_layer_cache = None

    def base_layer_image(
        self, frame: Frame, marks: Sequence[Shape], scale: tuple[float, float]
    ) -> QImage:
        """The frame's own pixels with every committed `ObscuringShape` baked
        in, in list order, each sampling the output of the ones before it --
        as `shapes.render()` does for an export, but without flattening the
        marks that can still be drawn live and undone.

        Never reads the selection, so an obscured patch sits over exactly
        the pixels it was drawn on however the selection is re-framed.

        `scale` is frame pixels per window-local logical pixel on each axis:
        `apply()` expects its rect and its image in one space.
        """
        obscuring = [shape for shape in marks if isinstance(shape, ObscuringShape)]
        # With `strength`, not only identity, so a committed mark's look
        # follows a change to it on the very next repaint.
        key = (
            id(frame),
            tuple((type(shape).__name__, *_geometry(shape)) for shape in obscuring),
        )
        if self._base_layer_cache is None or self._base_layer_cache[0] != key:
            image = _obscure(frame.image, [_scaled(shape, *scale) for shape in obscuring])
            self._base_layer_cache = (key, image)
        return self._base_layer_cache[1]

    def covered_ink_image(
        self, frame: Frame, marks: Sequence[Shape], count: int
    ) -> QImage:
        """The frame with the first `count` of `marks` flattened onto it in
        the order they were drawn, in the frame's own pixels.

        Marks apply in order, so a blackout or blur drawn after a pen
        stroke covers it -- that is what `shapes.render` exports. On screen
        the stroke used to show on top: every obscuring mark is baked into
        Layer 1 and all ink is painted over that, whichever came first.
        This is the export's own flattening, run over the whole frame, so
        the two cannot disagree; `InkPainter.paint` draws it
        clipped to the selection in place of those marks.

        Cached like `base_layer_image`, and only ever built when ink sits
        under an obscuring mark.
        """
        covered = marks[:count]
        obscuring_key = tuple(
            _geometry(shape) for shape in covered if isinstance(shape, ObscuringShape)
        )
        cache = self._covered_ink_cache
        if (
            cache is not None
            and cache[0] is frame
            and len(cache[1]) == count
            and all(was is now for was, now in zip(cache[1], covered))
            and cache[2] == obscuring_key
        ):
            return cache[3]
        whole_frame = QRectF(QPointF(0, 0), frame.logical_size)
        image = render_selection(frame, list(covered), whole_frame)
        self._covered_ink_cache = (frame, covered, obscuring_key, image)
        return image

    def ink_layer_image(
        self,
        marks: Sequence[Shape],
        covered: int,
        width: int,
        height: int,
        ratio: float,
    ) -> QImage | None:
        """Every committed mark from `covered` on that draws itself, on a
        transparent image `width` x `height` logical pixels -- the size of
        the window -- at device pixel ratio `ratio`. None when there is
        nothing to draw.

        Stroking the marks from their vectors was most of a repaint once a
        snip had some ink on it -- 61% of the profile with 40 pen strokes,
        and a repaint happens on every mouse move of a drag and every tick
        of the marching ants. Marks only change through the `MarkStore`, so
        they are drawn once here and blitted after that.

        A mark added to the end is drawn onto the image already held, which
        is the whole cost of finishing a stroke; any other change starts the
        image again.
        """
        marks = tuple(
            shape for shape in marks[covered:] if not isinstance(shape, ObscuringShape)
        )
        if not marks:
            self._ink_layer_cache = None
            return None
        key = (covered, width, height, ratio)
        drawn, image = self._ink_drawn_so_far(key, marks)
        if image is None:
            image = _transparent(width, height, ratio)
        if len(drawn) < len(marks):
            ink_painter = QPainter(image)
            for shape in marks[len(drawn):]:
                shape.draw(ink_painter)
            # Closed before the image is read by the caller's drawImage.
            ink_painter.end()
        self._ink_layer_cache = (key, marks, image)
        return image

    def _ink_drawn_so_far(
        self, key: tuple, marks: tuple[Shape, ...]
    ) -> tuple[tuple[Shape, ...], QImage | None]:
        """The leading marks the held image already shows, and that image."""
        if self._ink_layer_cache is None or self._ink_layer_cache[0] != key:
            return (), None
        _key, held, image = self._ink_layer_cache
        if len(held) <= len(marks) and all(a is b for a, b in zip(held, marks)):
            return held, image
        return (), None

    def marks_in(
        self, marks: Sequence[Shape], selection: QRectF
    ) -> list[Shape]:
        """The `marks` that can show inside `selection`, both in the same
        space.
        """
        # Each mark's bounds are worked out once per change to the marks,
        # not once per paint: the size chip asks this on every repaint, and
        # walking every point of every pen stroke was most of a repaint
        # once a snip had some ink on it.
        if self._mark_bounds_cache is None:
            self._mark_bounds_cache = {id(shape): mark_bounds(shape) for shape in marks}
        bounds = self._mark_bounds_cache
        return [
            shape
            for shape in marks
            if (reach := bounds[id(shape)]) is None or reach.intersects(selection)
        ]


def _geometry(shape: ObscuringShape) -> tuple[float, ...]:
    """What decides how an obscuring mark looks, for a cache key."""
    return (shape.start.x(), shape.start.y(), shape.end.x(), shape.end.y(), shape.strength)


def _scaled(shape: ObscuringShape, scale_x: float, scale_y: float) -> ObscuringShape:
    return replace(
        shape,
        start=QPointF(shape.start.x() * scale_x, shape.start.y() * scale_y),
        end=QPointF(shape.end.x() * scale_x, shape.end.y() * scale_y),
    )


def _obscure(image: QImage, obscuring: list[ObscuringShape]) -> QImage:
    """Every spotlight goes in the first one's turn, as several holes in one
    dim: one at a time would leave only their intersection lit. The special
    case `shapes.render()` makes too."""
    spotlights = [shape for shape in obscuring if isinstance(shape, Spotlight)]
    for shape in obscuring:
        if not isinstance(shape, Spotlight):
            image = shape.apply(image)
        elif shape is spotlights[0]:
            image = Spotlight.apply_all(image, spotlights)
    return image


def _transparent(width: int, height: int, ratio: float) -> QImage:
    image = QImage(
        math.ceil(width * ratio),
        math.ceil(height * ratio),
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    return image
