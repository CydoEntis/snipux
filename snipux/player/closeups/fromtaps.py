"""What was clicked and pressed, as marks on the recording."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor

from ...design import tokens
from ...recording.taps import Tap
from ...shapes import CloseUp, Ellipse, Text
from .path import ViewPath

# How much of the picture is left of it, closer.
SHARE = 0.5
# Before the click and after it, in seconds; and how soon, and how far off in
# shares of the picture, the next may be and be looked at with it.
_BEFORE_S, _AFTER_S = 0.9, 1.8
_TOGETHER_S, _TOGETHER_SHARE = 3.0, 0.3
_RING_S, _CAPTION_S = 0.5, 1.4
# More marks than this is a file no encoder is quick with.
MOST = 120


def close_ups(taps: list[Tap], size: QRect) -> list[CloseUp]:
    return [_close_up(group, size) for group in _groups(taps)]


def close_up_at(
    centre: QPointF, size: QRect, span: tuple[float, float] | None
) -> CloseUp:
    """The middle of it at `centre`, but for being all on the picture."""
    rect = QRectF(0, 0, size.width() * SHARE, size.height() * SHARE)
    rect.moveCenter(centre)
    rect.moveLeft(max(size.left(), min(rect.left(), size.left() + size.width() - rect.width())))
    rect.moveTop(max(size.top(), min(rect.top(), size.top() + size.height() - rect.height())))
    return CloseUp(
        colour=QColor(tokens.Color.ACCENT), stroke_width=2,
        start=rect.topLeft(), end=rect.bottomRight(), span=span,
    )


def _groups(taps: list[Tap]) -> list[list[Tap]]:
    groups: list[list[Tap]] = []
    for tap in taps:
        if tap.place is None:
            continue
        if groups and _belongs(tap, groups[-1]):
            groups[-1].append(tap)
        else:
            groups.append([tap])
    return groups


def _belongs(tap: Tap, group: list[Tap]) -> bool:
    if tap.at - group[-1].at > _TOGETHER_S:
        return False
    across, down = zip(*(each.place for each in (*group, tap)))
    return all(max(way) - min(way) <= _TOGETHER_SHARE for way in (across, down))


def _close_up(group: list[Tap], size: QRect) -> CloseUp:
    places = [QPointF(*tap.place) for tap in group]
    xs, ys = [place.x() for place in places], [place.y() for place in places]
    middle = QPointF((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    span = (max(0.0, group[0].at - _BEFORE_S), group[-1].at + _AFTER_S)
    return close_up_at(_on(middle, size), size, span)


def _on(place: QPointF, size: QRect) -> QPointF:
    return QPointF(place.x() * size.width(), place.y() * size.height())


def rings(
    taps: list[Tap], size: QRect, colour: str | None = None, scale: float = 1.0
) -> list[Ellipse]:
    """One round each click, `scale` times the usual size."""
    radius = max(10.0, min(size.width(), size.height()) * 0.028) * scale
    reach = QPointF(radius, radius)
    found = []
    for tap in taps:
        if tap.place is not None:
            centre = _on(QPointF(*tap.place), size)
            found.append(Ellipse(
                colour=QColor(colour or tokens.Color.ACCENT), stroke_width=max(2, round(radius / 6)),
                start=centre - reach, end=centre + reach, fill="both",
                span=(tap.at, tap.at + _RING_S),
            ))
    return found[:MOST]


def captions(
    taps: list[Tap], kept: QRect, views: ViewPath | None, within
) -> list[Text]:
    """The keys, at the bottom of what is on screen when they are pressed."""
    pressed = [tap for tap in taps if tap.keys]
    found = []
    for tap, following in zip(pressed, [*pressed[1:], None]):
        end = tap.at + _CAPTION_S
        if following is not None:
            end = max(tap.at + 0.1, min(end, following.at))
        view = QRectF(0, 0, kept.width(), kept.height())
        if views is not None:
            # Once it has got there.
            view = views.at(within(min(tap.at + 0.4, end)))
        view.translate(QPointF(kept.topLeft()))
        found.append(_caption(tap.keys, view, (tap.at, end)))
    return found[:MOST]


def _caption(keys: str, view: QRectF, span: tuple[float, float]) -> Text:
    text = Text(
        colour=QColor("#ffffff"), stroke_width=max(5, round(view.height() * 0.016)),
        text=keys, span=span,
    )
    chip = text.chip_rect()
    text.point = QPointF(
        view.center().x() - chip.width() / 2,
        view.bottom() - chip.height() - view.height() * 0.05,
    )
    return text
