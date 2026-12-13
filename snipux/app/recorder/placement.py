"""Where a recording's bar goes: near what is recorded, and never in it.

Rectangles here are absolute logical virtual-desktop coordinates.
"""

from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRect, QRectF, QSize
from PySide6.QtGui import QGuiApplication

from snipux import design, platform


def screen_for(rect: QRectF | None, geometries: list[QRectF]) -> QRectF | None:
    """The monitor a recording of `rect` belongs to, or None if there are
    no geometries to choose from.

    Chosen by the recorded area's centre so a recording on a second
    display gets its pill on that display, rather than on whichever
    monitor happens to come first. `rect is None` is a full-screen
    recording, which has no centre worth testing -- the first geometry
    (the primary screen, in the order Qt reports them) is the answer.

    A rect spanning two monitors, or one whose centre lands in the gap
    between two non-adjacent ones, falls back to the union of them all:
    the only rect guaranteed to contain the recorded area.
    """
    if not geometries:
        return None
    if rect is None:
        return geometries[0]
    centre = rect.center()
    for geometry in geometries:
        if geometry.contains(centre):
            return geometry
    union = geometries[0]
    for geometry in geometries[1:]:
        union = union.united(geometry)
    return union


def place_recording_hud(
    rect: QRectF | None,
    geometries: list[QRectF],
    hud_size: QSize,
    margin: float = 12.0,
) -> QRect | None:
    """Find a spot for the recording bar: centred under the region, the
    way the stills bar sits under its selection, and top-centre of the
    region's screen when there is no room below it.

    Under the region because that is where the stills bar is, and the two
    are one surface changing state (the flow handoff's rule 1;
    docs/design/flow/divergences.md 4 has the history). The region stays
    drawn from arming to Stop, so a bar that stayed top-centre while the
    region it belonged to was dragged around below it was reported as the
    thing to fix: "the controls should follow the region no like how
    screenshotting works?"

    Staying clear of `rect` is what keeps the bar out of the recording
    itself, so every candidate is checked against it, and against the
    desktop's own chrome. `None` means nothing fits and the caller shows no
    bar.

    `rect is None` (a full-screen recording) still gets a placement:
    arming needs a visible Start for a full-screen recording too, and
    `RecordingChrome.show` takes the bar down at the moment recording
    actually begins -- the first moment it could contaminate anything.
    """
    screen = screen_for(rect, geometries)
    if screen is None:
        return None
    beside = _on_its_own_screen(rect, usable_area_for(screen), hud_size, margin)
    if beside:
        return _whole(beside[0])
    return _on_another_screen(screen, geometries, rect, hud_size, margin)


def place_over_recording(
    rect: QRectF | None,
    geometries: list[QRectF],
    hud_size: QSize,
    margin: float = 12.0,
) -> QRect | None:
    """Where the bar goes once the OS keeps it out of the recording
    (`Platform.exclude_from_capture`): beside the region where there is
    room, as ever, and otherwise top-centre of the recorded monitor, over
    what is filmed.

    Never on another monitor. The user is looking at what they record, and
    a bar sent to the other screen during a full-screen game was reported
    as no way to stop at all.
    """
    screen = screen_for(rect, geometries)
    if screen is None:
        return None
    usable = usable_area_for(screen)
    beside = _on_its_own_screen(rect, usable, hud_size, margin)
    if beside:
        return _whole(beside[0])
    return _whole(_top_centre(usable, hud_size, margin, inset=margin))


def _on_another_screen(
    screen: QRectF, geometries: list[QRectF], rect: QRectF | None,
    size: QSize, margin: float,
) -> QRect | None:
    """Nothing fits beside the recorded area on its own screen, which is the
    ordinary case for recording a whole monitor: top-centre is inside it
    and "below" falls off the bottom. A second monitor is then the best
    home there is -- it is guaranteed unfilmed, because only one screen
    is being recorded, and the bar is the only visible Stop there is.

    Without this a full-monitor recording had no Stop button at all, and
    was reported exactly that way: "theres no way to stop the recording,
    i dont even see the recording button".
    """
    from snipux.overlay import other_screens_nearest_first

    for other in other_screens_nearest_first(screen, geometries, rect):
        usable = usable_area_for(other)
        candidate = _top_centre(usable, size, margin, inset=0.0)
        if _is_clear(candidate, usable, rect):
            return _whole(candidate)
    return None


def _on_its_own_screen(
    rect: QRectF | None, usable: QRectF, size: QSize, margin: float
) -> list[QRectF]:
    """The spots clear of `rect` on its own screen, best first. `usable` is
    the screen without the desktop's own chrome -- a top bar, a dock -- which
    paints over an always-on-top window: without that the bar sat at y=12 on
    a GNOME primary monitor, underneath a 32px shell bar, invisible."""
    candidates = []
    if rect is not None:
        candidates.append(QRectF(
            _centred_on(rect.center().x(), usable, size, inset=margin),
            rect.bottom() + design.tokens.FlowMetric.BAR_OFFSET_Y,
            size.width(), size.height(),
        ))
    candidates.append(_top_centre(usable, size, margin, inset=margin))
    return [found for found in candidates if _is_clear(found, usable, rect)]


def _top_centre(usable: QRectF, size: QSize, margin: float, *, inset: float) -> QRectF:
    return QRectF(
        _centred_on(usable.center().x(), usable, size, inset=inset),
        usable.top() + margin,
        size.width(), size.height(),
    )


def _centred_on(centre_x: float, usable: QRectF, size: QSize, *, inset: float) -> float:
    """Clamped in from the monitor's edges, as the stills bar is, so a
    region against one edge keeps its bar on the screen."""
    x = centre_x - size.width() / 2
    return min(max(x, usable.left() + inset), usable.right() - inset - size.width())


def _is_clear(candidate: QRectF, usable: QRectF, rect: QRectF | None) -> bool:
    return usable.contains(candidate) and not (
        rect is not None and candidate.intersects(rect)
    )


def _whole(candidate: QRectF) -> QRect:
    return QRect(
        round(candidate.x()), round(candidate.y()),
        round(candidate.width()), round(candidate.height()),
    )


def usable_area_for(screen: QRectF) -> QRectF:
    """`screen` minus what the desktop's own chrome reserves along its edges.

    Resolved through `QGuiApplication.screenAt` so the platform seam can
    answer for the right monitor -- and the whole of `screen` whenever it
    cannot be identified, the same direction `OverlayWindow` takes: the cost
    of being wrong is a bar placed where the shell may cover it, never one
    drawn into a recording.
    """
    found = QGuiApplication.screenAt(screen.center().toPoint())
    if found is None:
        return QRectF(screen)
    try:
        margins = platform.current.reserved_margins(found)
    except Exception:  # noqa: BLE001 - chrome placement, never worth raising for
        return QRectF(screen)
    return screen.marginsRemoved(
        QMarginsF(margins.left(), margins.top(), margins.right(), margins.bottom())
    )
