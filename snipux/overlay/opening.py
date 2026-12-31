"""Building and showing the overlay for one snip."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF

from snipux.capture import Frame
from snipux.overlay.dressing import dress_chrome
from snipux.overlay.group import OverlayGroup
from snipux.overlay import monitors
from snipux.overlay.window import OverlayWindow


def open_overlay(
    frame: Frame,
    monitor_geometries: list[QRectF],
    *,
    wayland: bool,
    on_dismissed: Callable[[], None] | None = None,
    # A recording armed and then given up with the overlay still up.
    on_recording_reselect: Callable[[], None] | None = None,
    # For a multi-window group, which is the only case where the interactive
    # window can change.
    on_active_changed: Callable[[OverlayWindow], None] | None = None,
    # The rest are `OverlayWindow`'s own.
    **arguments,
) -> OverlayWindow:
    """Build and show the overlay for one snip, positioned for the caller's
    already-detected session type. Returns the interactive `OverlayWindow`,
    and reports a later cross-screen change through `on_active_changed`.

    One window over the whole virtual desktop where that is possible. Not on
    Wayland, where fullscreen is one output at a time, nor where screens
    differ in scale, which the frame says by carrying `screen_frames`: there
    it is one window per screen (`OverlayGroup`), never moved or remapped.
    """
    arguments["monitor_geometries"] = monitor_geometries
    arguments["on_recording_reselect"] = on_recording_reselect
    primary = primary_geometry(frame, monitor_geometries)
    if not wants_a_window_per_screen(frame, monitor_geometries, wayland):
        overlay = OverlayWindow(frame, on_dismissed=on_dismissed, **arguments)
        dress_chrome(overlay)
        overlay.show_on_screen(monitors.screen_for_geometry(primary) if wayland else None)
        return overlay

    group = OverlayGroup(
        on_dismissed=on_dismissed,
        on_recording_reselect=on_recording_reselect,
        on_active_changed=on_active_changed,
    )
    for geometry in monitor_geometries:
        group.add(frame, geometry, **arguments)
    return group.show(primary)


def primary_geometry(frame: Frame, monitor_geometries: list[QRectF]) -> QRectF:
    if monitor_geometries:
        return monitors.interactive_geometry(monitor_geometries)
    return QRectF(frame.logical_origin, frame.logical_size)


def wants_a_window_per_screen(
    frame: Frame, monitor_geometries: list[QRectF], wayland: bool
) -> bool:
    """On Windows, screens that differ in scale do not even tile in logical
    pixels, so one window over their union cannot line up with them."""
    return len(monitor_geometries) > 1 and (wayland or bool(frame.screen_frames))
