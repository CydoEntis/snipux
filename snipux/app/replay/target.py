"""What a replay records: the monitor Settings names, or all of them."""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication

from snipux import setup_desktop
from snipux.config.recording import load_recording_microphone
from snipux.recording.frame_rate import frame_rate_for
from snipux.replay import ReplaySettings, ReplayTarget


class _Screen(Protocol):
    def name(self) -> str: ...
    def geometry(self): ...
    def devicePixelRatio(self) -> float: ...


def read_settings() -> ReplaySettings:
    """What Settings says, read each time the buffer starts."""
    return ReplaySettings(
        keep_seconds=setup_desktop.load_replay_keep(),
        resolution=setup_desktop.load_replay_resolution(),
        frame_rate=setup_desktop.load_replay_frame_rate(),
        quality=setup_desktop.load_replay_quality(),
        sound=setup_desktop.load_replay_sound(),
        monitor=setup_desktop.load_replay_monitor(),
        draw_cursor=setup_desktop.load_recording_draw_cursor(),
        microphone=load_recording_microphone(),
    )


def at_monitor_rate(settings: ReplaySettings, target: ReplayTarget) -> ReplaySettings:
    """"Match the monitor" as the frame rate of the monitor recorded."""
    return replace(settings, frame_rate=frame_rate_for(settings.frame_rate, target.rect))


def target_for(
    monitor: str, all_monitors_possible: bool, screens: list[_Screen] | None = None
) -> ReplayTarget | None:
    """`monitor` by its name; "" is all of them where the recorder can take
    them in one, and the primary one where it cannot. A monitor no longer
    there is the primary one too. Rects are absolute logical virtual-desktop
    coordinates; `native_px` is physical pixels."""
    if screens is None:
        screens = QGuiApplication.screens()
    if not screens:
        return None
    if not monitor and all_monitors_possible:
        return _all_of(screens)
    named = next((screen for screen in screens if screen.name() == monitor), screens[0])
    rect = QRectF(named.geometry())
    ratio = named.devicePixelRatio()
    return ReplayTarget(rect, (round(rect.width() * ratio), round(rect.height() * ratio)))


def _all_of(screens: list[_Screen]) -> ReplayTarget:
    rect = QRectF()
    for screen in screens:
        rect = rect.united(QRectF(screen.geometry()))
    # The sharpest monitor's scale: no part of the desktop is made blurrier
    # than it is on screen.
    ratio = max(screen.devicePixelRatio() for screen in screens)
    native = (round(rect.width() * ratio), round(rect.height() * ratio))
    return ReplayTarget(rect, native, whole_desktop=True)
