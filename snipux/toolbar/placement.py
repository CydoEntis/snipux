"""Where a bar of a given size goes for a selection, as functions of rectangles.

No state and no widget: `placer.BarPlacer` is what remembers.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize

from snipux import design, setup_desktop

# How many bar-heights tall a selection must be before the bar may sit
# inside it: at three, the bar covers at most a third of it.
_INSIDE_MIN_BARS = 3


def placement(
    selection: QRectF,
    bounds: QRectF,
    size: QSize,
    remembered: setup_desktop.BarPosition | None = None,
    elsewhere: QRectF | None = None,
) -> tuple[str, QPoint]:
    """Where a bar of `size` belongs for `selection`: the monitor it is
    on (`setup_desktop.BAR_ON_OWN_MONITOR` or `BAR_ON_OTHER_MONITOR`)
    and its top-left, in the space `selection`, `bounds` and `elsewhere`
    share.

    `bounds` is the selection's own monitor, less whatever the desktop
    reserves on it (`OverlayWindow._chrome_bounds`) -- never the window.
    On a desk whose monitors are staggered vertically, clamping to the
    window put the bar for a selection low on a short monitor into the
    gap below it: inside the window, on no monitor at all.

    Centred on the selection, `BAR_OFFSET_Y` below it, and at least
    `BAR_EDGE_MARGIN` inside `bounds` on every side.

    Where there is no room below, the bar goes inside the foot of a tall
    selection, or above a short one (`beside`) rather than being clamped back
    up over it, as the handoff's `BAR_BOTTOM_ROOM` would put it
    (divergences.md 8). That clamp covers the very pixels the user framed in
    order to mark them up.

    With room on none of those the selection is essentially the whole
    monitor, and anywhere on it covers some of it (#50). Then a `remembered`
    drag wins, on the monitor it names (`resolve`) -- `elsewhere`, when that
    drag ended on another monitor. Were the rule below allowed to override it,
    the user's correction and the rule would take turns on every snip.
    Otherwise the bar is held inside the foot of the selection, never sent to
    `elsewhere` on its own: that put the controls a monitor away from the work
    they were for (#79).

    None of that is consulted while there is room beside the selection, so
    neither a remembered place nor another monitor can take the bar away from
    a selection it could sit beside.
    """
    top = beside(selection, bounds, size)
    if top is None and remembered is not None:
        return resolve(remembered, bounds, elsewhere, size)
    if top is None:
        top = _inside_foot(selection, bounds, size)
    left = _centred_on(selection, bounds, size)
    return setup_desktop.BAR_ON_OWN_MONITOR, QPoint(round(left), round(top))


def _centred_on(selection: QRectF, bounds: QRectF, size: QSize) -> float:
    margin = design.tokens.BarMetric.BAR_EDGE_MARGIN
    left = selection.center().x() - size.width() / 2
    return max(bounds.left() + margin, min(left, bounds.right() - margin - size.width()))


def _inside_foot(selection: QRectF, bounds: QRectF, size: QSize) -> float:
    """Inside the selection's foot, clear of its bottom edge so that edge can
    still be dragged -- or the monitor's foot, when the selection runs on
    under the taskbar."""
    margin = design.tokens.BarMetric.BAR_EDGE_MARGIN
    top = min(bounds.bottom(), selection.bottom()) - margin - size.height()
    return max(bounds.top() + margin, top)


def resolve(
    position: setup_desktop.BarPosition,
    bounds: QRectF,
    elsewhere: QRectF | None,
    size: QSize,
) -> tuple[str, QPoint]:
    """The monitor and top-left that a remembered or dragged `position`
    names for a bar of `size`, given the selection's own usable area
    `bounds` and the other monitor's `elsewhere`. Same space in and out.

    A position on the other monitor, on a desk that now has none, keeps
    its spot on the selection's own monitor: it is still the last place
    the user put the bar, and any place there covers something.
    """
    monitor, spot = position
    if monitor == setup_desktop.BAR_ON_OTHER_MONITOR and elsewhere is not None:
        return monitor, from_spot(spot, elsewhere, size)
    return setup_desktop.BAR_ON_OWN_MONITOR, from_spot(spot, bounds, size)


def beside(selection: QRectF, bounds: QRectF, size: QSize) -> float | None:
    """The top that puts a bar of `size` beside `selection` inside
    `bounds` -- below it, or above it when below does not fit and the
    selection is short -- or None otherwise.

    A tall selection never sends the bar above it: with no room below
    it reaches the bottom of the screen, and above it puts the bar far
    from where the user is working. It gets `placement`'s no-room
    answer instead -- inside its own foot, or where the user dragged
    the bar last time. Above is for a short strip, which the bar inside
    it would cover.
    """
    metric = design.tokens.BarMetric
    below = selection.bottom() + metric.BAR_OFFSET_Y
    if below <= bounds.bottom() - metric.BAR_EDGE_MARGIN - size.height():
        return below
    if selection.height() >= _INSIDE_MIN_BARS * size.height():
        return None
    above = selection.top() - metric.BAR_OFFSET_Y - size.height()
    if above >= bounds.top() + metric.BAR_EDGE_MARGIN:
        return above
    return None


def _travel(bounds: QRectF, size: QSize) -> QRectF:
    """Every top-left that keeps a bar of `size` `BAR_EDGE_MARGIN` inside
    `bounds`, as a rect of top-left points in `bounds`' own space.

    Empty along an axis the bar does not fit on at all, and pinned to
    that axis's near margin, which is where `placement` has always put a
    bar wider than its monitor.
    """
    margin = design.tokens.BarMetric.BAR_EDGE_MARGIN
    return QRectF(
        bounds.left() + margin,
        bounds.top() + margin,
        max(0.0, bounds.width() - 2 * margin - size.width()),
        max(0.0, bounds.height() - 2 * margin - size.height()),
    )


def clamped(top_left: QPointF, bounds: QRectF, size: QSize) -> QPoint:
    """`top_left` moved the least distance that keeps a bar of `size`
    `BAR_EDGE_MARGIN` inside `bounds`. Same space in and out.
    """
    travel = _travel(bounds, size)
    return QPoint(
        round(max(travel.left(), min(top_left.x(), travel.right()))),
        round(max(travel.top(), min(top_left.y(), travel.bottom()))),
    )


def spot(top_left: QPointF, bounds: QRectF, size: QSize) -> tuple[float, float]:
    """Where a bar of `size` at `top_left` sits in `bounds`, as a
    fraction of the room it can travel along each axis: (0, 0) is its
    top-left position and (1, 1) its bottom-right.

    That is the form a position is remembered in, because it means the
    same place on any monitor. Pixels -- absolute or monitor-local --
    point off a smaller monitor, or under a dock added since, and a
    fraction of the monitor itself would still push a bar remembered
    against the right edge off one narrower than it was. A fraction of
    the room the bar has is inside the usable area on every monitor by
    construction, whatever the bar's own width has become.

    The middle, 0.5, along an axis the bar cannot move on at all.
    """
    travel = _travel(bounds, size)

    def fraction(offset: float, room: float) -> float:
        return 0.5 if room <= 0 else max(0.0, min(offset / room, 1.0))

    return (
        fraction(top_left.x() - travel.left(), travel.width()),
        fraction(top_left.y() - travel.top(), travel.height()),
    )


def from_spot(spot: tuple[float, float], bounds: QRectF, size: QSize) -> QPoint:
    """The top-left, in `bounds`' own space, that `spot` names for a bar
    of `size` -- the inverse of `spot`, clamped on the way in so a
    value from anywhere lands inside `bounds`.
    """
    travel = _travel(bounds, size)
    x, y = (max(0.0, min(float(value), 1.0)) for value in spot)
    return clamped(
        QPointF(travel.left() + x * travel.width(), travel.top() + y * travel.height()),
        bounds,
        size,
    )
