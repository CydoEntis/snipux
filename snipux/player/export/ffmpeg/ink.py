"""Marks as what ffmpeg can lay over a video: pictures of ink, and the
samples of the frame that a blur or a pixelation needs."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QImage

from .... import markedit
from ....shapes import (
    Blur, CloseUp, Ellipse, Pixelate, Shape, Spotlight, Stamp, Text, render, transformed,
)
from ...times import FOREVER_S

Span = tuple[float, float]


@dataclass
class InkLayer:
    """One thing for ffmpeg to lay over a video: a picture with nothing but
    ink in it, or a mark that needs the pixels of the frame it is on and the
    part of the frame that is."""

    picture: QImage | None = None
    at: QPoint = field(default_factory=QPoint)
    mark: Shape | None = None
    rect: QRect | None = None
    # When it is there, in seconds of the source. None is always.
    span: Span | None = None


def _spotlights_by_time(spotlights: list[Shape]) -> list[tuple[Span | None, list[Shape]]]:
    """The times between which the same `spotlights` are on, and which."""
    if not spotlights:
        return []
    if all(mark.span == spotlights[0].span for mark in spotlights):
        return [(spotlights[0].span, spotlights)]
    always = (0.0, FOREVER_S)
    edges = sorted({edge for mark in spotlights for edge in mark.span or always})
    return [
        ((start, end), on)
        for start, end in pairwise(edges)
        if (on := [mark for mark in spotlights if mark.shows_at(start)])
    ]


class _Layers:
    """Layers being put together: ink that is there at the same time, and
    next to each other in the order, is one picture."""

    def __init__(self, size: QSize):
        self._size = size
        self._run: list[Shape] = []
        self._span: Span | None = None
        self.done: list[InkLayer] = []

    def ink(self, marks: list[Shape], span: Span | None) -> None:
        if span != self._span:
            self.flush()
            self._span = span
        self._run.extend(marks)

    def sample(self, mark: Shape) -> None:
        rect = mark.pixel_rect(QRect(QPoint(0, 0), self._size))
        if rect is not None:
            self.flush()
            self.done.append(InkLayer(mark=mark, rect=rect, span=mark.span))

    def flush(self) -> None:
        if self._run:
            self._paint(QRect(QPoint(0, 0), self._size))
            self._run.clear()


    def _paint(self, whole: QRect) -> None:
        # No bigger than it has to be where there may be hundreds, one for
        # each click: ffmpeg holds them all.
        rect = whole if self._span is None else _reach(self._run, whole)
        if rect.isEmpty():
            return
        picture = QImage(rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
        picture.fill(Qt.GlobalColor.transparent)
        corner = QPointF(rect.topLeft())
        marks = self._run
        if not corner.isNull():
            marks = [transformed(mark, lambda point: point - corner) for mark in marks]
        self.done.append(InkLayer(render(picture, marks), rect.topLeft(), span=self._span))


def _reach(marks: list[Shape], whole: QRect) -> QRect:
    """What all the ink of `marks` is inside of."""
    reach = QRectF()
    for mark in marks:
        if not isinstance(mark, (Ellipse, Stamp, Text)):
            return whole
        room = mark.stroke_width + 4
        reach = reach.united(markedit.bounds(mark).adjusted(-room, -room, room, room))
    return reach.toAlignedRect().intersected(whole)


def ink_layers(marks: list[Shape], size: QSize) -> list[InkLayer]:
    """`marks` as what ffmpeg can lay over a video `size` pixels big, bottom
    first."""
    layers = _Layers(size)
    dims = _spotlights_by_time([mark for mark in marks if isinstance(mark, Spotlight)])
    for mark in marks:
        if isinstance(mark, CloseUp):
            continue
        if isinstance(mark, (Blur, Pixelate)):
            layers.sample(mark)
        elif isinstance(mark, Spotlight):
            # All that are on at once where the first of them is, one dim
            # with several holes, as `render` has them. It only ever adds
            # ink to the ones it gets.
            for when, on in dims:
                if on[0] is mark:
                    layers.ink(on, when)
        else:
            layers.ink([mark], mark.span)
    layers.flush()
    return layers.done


def ink_graph(layers: list[InkLayer], seek: float = 0.0) -> tuple[str, str]:
    """ffmpeg's filter graph for `ink_layers`, whose pictures are its inputs
    from 1 up, and the label of what comes out. The video's own time starts
    at `seek` seconds of the source, which is what a layer's span is in.

    In RGB throughout: in the video's own 4:2:0 an overlay or a crop can
    only start on an even pixel, and what a blur is there to cover would
    show past its edge.
    """
    steps = ["[0:v]format=gbrp[v0]"]
    pictures = 0
    for number, layer in enumerate(layers):
        when = _enabled(layer.span, seek)
        if layer.picture is not None:
            pictures += 1
            steps.append(
                f"[v{number}][{pictures}:v]overlay={_at(layer)}format=gbrp{when}[v{number + 1}]"
            )
        else:
            steps += _sample_steps(layer, number, when)
    return ";".join(steps), f"[v{len(layers)}]"


def _at(layer: InkLayer) -> str:
    return "" if layer.at.isNull() else f"{layer.at.x()}:{layer.at.y()}:"


def _enabled(span: Span | None, seek: float) -> str:
    if span is None:
        return ""
    start, end = (edge - seek for edge in span)
    return f":enable='gte(t,{start:.4f})*lt(t,{end:.4f})'"


def _sample_steps(layer: InkLayer, number: int, when: str) -> list[str]:
    """The same shrink and stretch as `ObscuringShape.apply`."""
    rect = layer.rect
    small_w, small_h = layer.mark.sample_size(rect)
    back = "neighbor" if isinstance(layer.mark, Pixelate) else "bilinear"
    return [
        f"[v{number}]split[b{number}][c{number}]",
        f"[c{number}]crop={rect.width()}:{rect.height()}:{rect.x()}:{rect.y()},"
        f"scale={small_w}:{small_h}:flags=area,"
        f"scale={rect.width()}:{rect.height()}:flags={back}[p{number}]",
        f"[b{number}][p{number}]overlay={rect.x()}:{rect.y()}"
        f":format=gbrp{when}[v{number + 1}]",
    ]
