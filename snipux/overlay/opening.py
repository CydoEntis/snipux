"""Building and showing the overlay for one snip."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QRect, QRectF
from PyQt6.QtGui import QImage

from snipux.capture import BackendRegistry, Frame
from snipux.overlay.group import OverlayGroup
from snipux.overlay import monitors
from snipux.overlay.providers import GeometryProvider
from snipux.overlay.window import OverlayWindow


def open_overlay(
    frame: Frame,
    monitor_geometries: list[QRectF],
    *,
    wayland: bool,
    # For a multi-window group, which is the only case where the interactive
    # window can change: a recording armed on one window given up for a
    # press on another, and the window now in charge.
    on_recording_reselect: Callable[[], None] | None = None,
    on_active_changed: Callable[[OverlayWindow], None] | None = None,
    on_dismissed: Callable[[], None] | None = None,
    # The rest are `OverlayWindow`'s own.
    hints_enabled: bool = False,
    geometry_provider: GeometryProvider | None = None,
    registry: BackendRegistry | None = None,
    on_captured: Callable[[QImage, Path | None], None] | None = None,
    on_pin_requested: Callable[[QImage, QRect], None] | None = None,
    on_recording_requested: Callable[[QRectF | None, str, str], bool | None] | None = None,
    on_recording_start: Callable[[], None] | None = None,
    on_recording_reframed: Callable[[QRectF], None] | None = None,
) -> OverlayWindow:
    """Build and show the overlay for one snip, positioned for the caller's
    already-detected session type. Returns the interactive `OverlayWindow`,
    and reports a later cross-screen change through `on_active_changed`.

    One window over the whole virtual desktop where that is possible. Not on
    Wayland, where fullscreen is one output at a time, nor where screens
    differ in scale, which the frame says by carrying `screen_frames`: there
    it is one window per screen (`OverlayGroup`), never moved or remapped.
    """
    arguments = {
        "hints_enabled": hints_enabled,
        "geometry_provider": geometry_provider,
        "monitor_geometries": monitor_geometries,
        "registry": registry,
        "on_captured": on_captured,
        "on_pin_requested": on_pin_requested,
        "on_recording_requested": on_recording_requested,
        "on_recording_start": on_recording_start,
        "on_recording_reframed": on_recording_reframed,
    }
    primary = _primary_geometry(frame, monitor_geometries)
    if not _wants_a_window_per_screen(frame, monitor_geometries, wayland):
        overlay = OverlayWindow(frame, on_dismissed=on_dismissed, **arguments)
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


def _primary_geometry(frame: Frame, monitor_geometries: list[QRectF]) -> QRectF:
    if monitor_geometries:
        return monitors.interactive_geometry(monitor_geometries)
    return QRectF(frame.logical_origin, frame.logical_size)


def _wants_a_window_per_screen(
    frame: Frame, monitor_geometries: list[QRectF], wayland: bool
) -> bool:
    """On Windows, screens that differ in scale do not even tile in logical
    pixels, so one window over their union cannot line up with them."""
    return len(monitor_geometries) > 1 and (wayland or bool(frame.screen_frames))
