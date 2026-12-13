"""Instant replay: whether it runs, and what it keeps -- how long, how big,
how smooth, how sharp, which sound and which monitor -- with the disk that
comes to."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QRectF
from PySide6.QtGui import QGuiApplication

from .... import platform, setup_desktop
from ....i18n import tr
from ....pro import badge_text
from ....recording.frame_rate import frame_rate_for
from ....replay import ReplaySettings, buffer_for, estimate_bytes
from ... import kit
from .replaywords import (
    frame_rate_options,
    keep_options,
    quality_options,
    resolution_options,
    size_text,
    sound_options,
)

# Each control, by the key it is saved as.
_KEYS = (
    "replay_keep", "replay_resolution", "replay_frame_rate", "replay_quality",
    "replay_sound", "replay_monitor",
)


def replay_buffer():
    """What would keep the replay on this computer, or None."""
    try:
        return buffer_for(platform.current.build_recording_registry())
    except platform.UnimplementedPlatformError:
        return None


class ReplayGroup:
    def __init__(self, page, buffer=None):
        self._page = page
        config_dir = page.config_dir
        why_not = _why_not(buffer)
        self.enabled = kit.ToggleRow(
            tr("Instant replay"), why_not or _NOTE,
            setup_desktop.load_replay_enabled(config_dir) and not why_not,
            badge=badge_text("instant_replay"),
        )
        self.enabled.setEnabled(not why_not)
        self._build_controls(config_dir, buffer)
        self.estimate = kit.SettingRow(tr("Disk space"), "")
        page.bind(self.enabled, "replay_enabled")
        for key, control in zip(_KEYS, self._controls):
            control.changed.connect(lambda value, key=key: self._changed(key, value))
        page.section(tr("Instant replay"), kit.Card(self.enabled, *self._rows, self.estimate))
        self.show_estimate()

    def _build_controls(self, config_dir, buffer) -> None:
        self.keep = kit.Dropdown(keep_options(), setup_desktop.load_replay_keep(config_dir), tr("Keep the last"))
        self.resolution = kit.Segmented(resolution_options(), setup_desktop.load_replay_resolution(config_dir), tr("Resolution"))
        self.frame_rate = kit.Segmented(frame_rate_options(), setup_desktop.load_replay_frame_rate(config_dir), tr("Frame rate"))
        self.quality = kit.Segmented(quality_options(), setup_desktop.load_replay_quality(config_dir), tr("Quality"))
        self.sound = kit.Dropdown(sound_options(), setup_desktop.load_replay_sound(config_dir), tr("Sound"))
        all_monitors = buffer is None or buffer.records_all_monitors
        self.monitor = kit.Dropdown(
            _monitor_options(all_monitors), setup_desktop.load_replay_monitor(config_dir), tr("Monitor")
        )
        if self.monitor.currentIndex() < 0:
            self.monitor.setCurrentIndex(0)
        self._controls = (
            self.keep, self.resolution, self.frame_rate, self.quality, self.sound, self.monitor
        )
        sized = buffer is None or buffer.controls_size_and_quality
        self._rows = (
            kit.SettingRow(tr("Keep the last"), tr("Up to an hour. Older is deleted as it goes."), self.keep),
            _sized_row(tr("Resolution"), self.resolution, sized),
            kit.SettingRow(tr("Frame rate"), "", self.frame_rate),
            _sized_row(tr("Quality"), self.quality, sized),
            kit.SettingRow(tr("Sound"), tr("Both are kept as separate tracks too."), self.sound),
            kit.SettingRow(tr("Monitor"), "", self.monitor),
        )

    def _changed(self, key: str, value) -> None:
        self._page.save(key, value)
        self.show_estimate()

    def settings(self) -> ReplaySettings:
        return ReplaySettings(
            keep_seconds=self.keep.value(), resolution=self.resolution.value(),
            frame_rate=self.frame_rate.value(), quality=self.quality.value(),
            sound=self.sound.value(), monitor=self.monitor.value() or "",
        )

    def show_estimate(self) -> None:
        settings = _at_monitor_rate(self.settings())
        estimate = estimate_bytes(settings, _native_px(settings.monitor))
        self.estimate.set_description(tr(
            "About {size} while it runs, in a temporary folder that is deleted "
            "when it stops or Snipux quits.", size=size_text(estimate),
        ))


_NOTE = tr(
    "Keeps the last minutes of the screen, so the Save replay shortcut or the "
    "tray can save them. Nothing is recorded until this is on."
)


def _why_not(buffer) -> str:
    if buffer is None:
        return tr("Snipux has no way to record the screen here.")
    if buffer.is_available():
        return ""
    return buffer.unavailable_reason() or ""


def _sized_row(name: str, control, sized: bool) -> kit.SettingRow:
    note = "" if sized else tr("This recorder picks its own.")
    row = kit.SettingRow(name, note, control)
    row.setEnabled(sized)
    return row


def _monitor_options(all_monitors: bool) -> list[tuple[str, str]]:
    """"" is every monitor, offered only where they can be recorded in one."""
    screens = [(screen.name(), screen.name()) for screen in QGuiApplication.screens()]
    if all_monitors or not screens:
        return [("", tr("All monitors")), *screens]
    return screens


def _at_monitor_rate(settings: ReplaySettings) -> ReplaySettings:
    """"Match the monitor" as the chosen monitor's rate, for the estimate."""
    screens = QGuiApplication.screens()
    named = [screen for screen in screens if screen.name() == settings.monitor] or screens[:1]
    rect = QRectF(named[0].geometry()) if named else None
    return replace(settings, frame_rate=frame_rate_for(settings.frame_rate, rect))


def _native_px(monitor: str) -> tuple[int, int]:
    """The recorded area in physical pixels, for the estimate."""
    screens = QGuiApplication.screens()
    if not screens:
        return (1920, 1080)
    chosen = [screen for screen in screens if screen.name() == monitor] or (
        screens if not monitor else screens[:1]
    )
    width = sum(round(s.geometry().width() * s.devicePixelRatio()) for s in chosen)
    height = max(round(s.geometry().height() * s.devicePixelRatio()) for s in chosen)
    return (width, height)

