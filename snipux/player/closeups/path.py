"""Which part of the picture is on screen, at each moment of what is kept."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, QSizeF

from ...shapes import CloseUp, Shape
from ..times import FOREVER_S

# How long getting closer takes, and how near one has to follow another for
# the picture to go straight across to it.
_MOVE_S = 0.6
_FOLLOWS_S = 0.3
# The closest there is: so much of the picture across.
_CLOSEST = 0.1


@dataclass(frozen=True)
class Move:
    """From one view to another, between two times."""

    start: float
    end: float
    before: QRectF
    after: QRectF


@dataclass(frozen=True)
class _Stay:
    start: float
    end: float
    view: QRectF
    ends_with_the_clip: bool


class ViewPath:
    """Views are in the pixels of what the crop keeps, whose shape they all
    have, and times are in what the trim does."""

    def __init__(self, first: QRectF, moves: list[Move]):
        self.first = first
        self.moves = moves

    @classmethod
    def of(
        cls, marks: Iterable[Shape], kept: QRect, within: Callable[[float], float]
    ) -> ViewPath | None:
        """None where the whole picture is on screen throughout."""
        stays = _stays(marks, kept, within)
        if not stays:
            return None
        whole = QRectF(0, 0, kept.width(), kept.height())
        opens_close = stays[0].start <= 0
        return cls(
            stays[0].view if opens_close else whole, _moves(stays, whole, opens_close)
        )

    def at(self, seconds: float) -> QRectF:
        view = QRectF(self.first)
        for move in self.moves:
            if seconds <= move.start:
                break
            done = _eased((seconds - move.start) / (move.end - move.start))
            view = _between(view, move.after, done)
        return view


def _stays(marks, kept: QRect, within) -> list[_Stay]:
    """One at a time, in order: the next takes over from one still on."""
    last = within(FOREVER_S)
    found = []
    for mark in marks:
        if not isinstance(mark, CloseUp):
            continue
        start, end = (within(edge) for edge in mark.span or (0.0, FOREVER_S))
        if end - start > 0.05:
            found.append(_Stay(start, end, fitted(mark.rect, kept), end >= last - 0.05))
    found.sort(key=lambda stay: stay.start)
    stays = []
    for stay, following in zip(found, [*found[1:], None]):
        if following is not None and stay.end > following.start - _FOLLOWS_S:
            stay = _Stay(stay.start, following.start, stay.view, False)
        if stay.end > stay.start:
            stays.append(stay)
    return stays


def _moves(stays: list[_Stay], whole: QRectF, opens_close: bool) -> list[Move]:
    moves, now = [], stays[0].view if opens_close else whole
    for number, stay in enumerate(stays):
        takes = min(_MOVE_S, (stay.end - stay.start) / 2)
        if now != stay.view:
            moves.append(Move(stay.start, stay.start + takes, now, stay.view))
            now = stay.view
        goes_on = stay.ends_with_the_clip or (
            number + 1 < len(stays) and stays[number + 1].start <= stay.end
        )
        if not goes_on:
            moves.append(Move(stay.end - takes, stay.end, now, whole))
            now = whole
    return moves


def fitted(rect: QRectF, kept: QRect) -> QRectF:
    """The smallest view of the shape of `kept` with all of `rect` in it, in
    the pixels of `kept`; `rect` is in those of the whole picture."""
    width, height = kept.width(), kept.height()
    share = max(rect.width() / width, rect.height() / height, _CLOSEST)
    size = QSizeF(width, height) * min(1.0, share)
    centre = rect.center() - QPointF(kept.topLeft())
    return QRectF(
        max(0.0, min(centre.x() - size.width() / 2, width - size.width())),
        max(0.0, min(centre.y() - size.height() / 2, height - size.height())),
        size.width(), size.height(),
    )


def _eased(share: float) -> float:
    share = max(0.0, min(1.0, share))
    return share * share * (3 - 2 * share)


def _between(one: QRectF, two: QRectF, share: float) -> QRectF:
    return QRectF(
        one.topLeft() + (two.topLeft() - one.topLeft()) * share,
        one.bottomRight() + (two.bottomRight() - one.bottomRight()) * share,
    )
