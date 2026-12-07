"""Where on one frame something sensitive is, in the video's own pixels.

Coordinates: recognition answers in the pixels of the image it was given,
a decoded frame. Marks on a recording are in the video's own pixels (the
canvas's `source_size`). The two are the same for every file seen so far;
the mapping is kept anyway, per axis, so a decoder that hands over a frame
at another size still puts each box over its word.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QImage

from ... import sensitive, setup_desktop

# Video pixels added round each value. More than a screenshot's two: a
# codec smears glyph edges a pixel or so further than the words OCR boxes,
# and an edge left showing on every frame is a value half given away.
PADDING_PX = 3.0

# Two boxes on one frame overlapping this much of the smaller are one
# value read twice -- recognition may read a frame at two sizes -- and
# become their union.
_SAME_VALUE = 0.5


def hide_list() -> sensitive.CustomList:
    """The user's own hide list, read when a check starts. A list that cannot
    be read costs only the boxes it would have added."""
    try:
        return sensitive.custom_list(setup_desktop.load_hide_list())
    except OSError:
        return sensitive.custom_list(None)


def reader(
    recognize: Callable[[QImage], list],
    custom: sensitive.CustomList,
    source_size: QSize,
) -> Callable[[QImage], list[QRectF]]:
    """What reads one frame: the places on it to cover, in video pixels.

    Raises what `recognize` does, `sensitive.RecognitionFailed` above all:
    a frame that could not be read is a recording that was not checked.
    """

    def read(image: QImage) -> list[QRectF]:
        lines = recognize(image)
        scale_x = _ratio(source_size.width(), image.width())
        scale_y = _ratio(source_size.height(), image.height())
        return places_in(lines, custom, scale_x, scale_y)

    return read


def _ratio(video_px: int, image_px: int) -> float:
    return video_px / image_px if video_px > 0 and image_px > 0 else 1.0


def places_in(
    lines: list, custom: sensitive.CustomList, scale_x: float = 1.0, scale_y: float = 1.0
) -> list[QRectF]:
    """Every value `sensitive` flags in `lines`, padded, with a value read
    twice made one. `scale_*` is video pixels per recognised-image pixel."""
    found = [
        QRectF(
            rect.x() * scale_x - PADDING_PX,
            rect.y() * scale_y - PADDING_PX,
            rect.width() * scale_x + 2 * PADDING_PX,
            rect.height() * scale_y + 2 * PADDING_PX,
        )
        for rect in (finding.image_rect for finding in sensitive.find_sensitive(lines, custom))
    ]
    return _merged(found)


def _merged(rects: list[QRectF]) -> list[QRectF]:
    merged: list[QRectF] = []
    for rect in rects:
        rect = QRectF(rect)
        while (twin := _twin_of(rect, merged)) is not None:
            merged.remove(twin)
            rect = rect.united(twin)
        merged.append(rect)
    return merged


def _twin_of(rect: QRectF, others: list[QRectF]) -> QRectF | None:
    return next((other for other in others if overlap(rect, other) >= _SAME_VALUE), None)


def overlap(a: QRectF, b: QRectF, *, of_larger: bool = False) -> float:
    """How much of the smaller of the two -- or of the larger -- is in both."""
    both = a.intersected(b)
    areas = (a.width() * a.height(), b.width() * b.height())
    whole = max(areas) if of_larger else min(areas)
    return both.width() * both.height() / whole if whole > 0 else 0.0
