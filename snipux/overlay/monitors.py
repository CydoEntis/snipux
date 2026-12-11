"""Questions about the desk's monitors that no one window can answer."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QApplication

from snipux import platform


class MonitorGone(Exception):
    """The monitor a delayed snip's window covered went during the wait."""


def screen_for_geometry(geometry: QRectF) -> QScreen | None:
    """The real `QScreen` whose own geometry matches `geometry` exactly, or
    None if none does -- e.g. under the offscreen platform tests run with,
    which reports no real screens a synthetic `monitor_geometries` entry
    could ever match.
    """
    for screen in QApplication.screens():
        if QRectF(screen.geometry()) == geometry:
            return screen
    return None


def other_screens_nearest_first(
    home: QRectF, geometries: list[QRectF], rect: QRectF | None
) -> list[QRectF]:
    """Every monitor in `geometries` except `home`, nearest to `home` first,
    leaving out any that `rect` reaches into. All in absolute logical
    virtual-desktop coordinates.

    Where a bar goes when the monitor it belongs on leaves it nowhere to
    sit: the recording bar when the whole of `home` is being recorded
    (`app`), and where a drag can take the stills bar when a selection is
    essentially the whole of `home` (`OverlayWindow.placement.bar_elsewhere`, #50).
    Nearest, so the bar turns up beside the work rather than three displays
    away, where it is a control nobody looks at. A monitor `rect` reaches
    into is excluded outright: a bar there would be in the recording, which
    is the one thing placement may never do, or over the very pixels being
    marked up.

    Near is measured between monitor centres, across plus down.
    """
    others = [
        screen
        for screen in geometries
        if screen != home and not (rect is not None and screen.intersects(rect))
    ]
    return sorted(
        others,
        key=lambda screen: abs(screen.center().x() - home.center().x())
        + abs(screen.center().y() - home.center().y()),
    )


def interactive_geometry(monitor_geometries: list[QRectF]) -> QRectF:
    """Which monitor gets the one interactive window on Wayland.

    On Hyprland/Wayland Qt reports the cursor at (0, 0), so the Linux
    platform asks Hyprland which output is focused and returns that output's
    Qt geometry. This is exactly the monitor the shortcut was invoked from.
    Other desktops retain the primary-screen answer, then the old first-entry
    fallback for synthetic/headless callers.
    """
    if not monitor_geometries:
        return QRectF()
    active = platform.current.active_screen_geometry()
    if active is not None:
        geometry = QRectF(active)
        if geometry in monitor_geometries:
            return geometry
    primary = QApplication.primaryScreen()
    if primary is not None:
        geometry = QRectF(primary.geometry())
        if geometry in monitor_geometries:
            return geometry
    return monitor_geometries[0]
