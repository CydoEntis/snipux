"""The Linux `Platform`: a thin adapter onto `snipux.setup_desktop`, plus what
each desktop needs beyond it.

Every desktop-integration operation here already exists in
`setup_desktop` -- `.desktop` entries, the GNOME custom-keybinding dance, XDG
paths -- and is covered by its own, much larger test suite
(`tests/test_setup_desktop.py`) that predates this seam. This module does not
reimplement or duplicate any of that; it only gives it a name in the shape
`snipux/platform/base/` defines, so callers reach it through
`platform.current` instead of importing `setup_desktop` (a Linux specific)
directly. `build_capture_registry()` and `build_recording_registry()` forward
to the builders in `snipux.capture` and `snipux.recording` for the same
reason: the session-type-driven selection is real logic that lives beside the
backends it chooses between.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, QUrl
from PySide6.QtGui import QGuiApplication

from snipux import __version__, capture, ffmpeg, log, recording, setup_desktop
from snipux.i18n import tr

from . import accent, certificates, dragged_files, input_watch, notifications, session, x11
from .. import linux_appimage, tesseract_ocr
from ..base import Platform
from ..base.inputwatch import InputWatch
from .hyprland import own_windows, recording_windows
from .hyprland.keep_maximised import MaximisedWindows
from .hyprland.monitors import Monitors
from .hyprland.overlay_focus import OverlayFocus
from .hyprland.overlay_rules import OverlayRules

# Type-only: the capture and recording packages import this package at their
# top, so a name imported out of either here could still be undefined when
# `platform/__init__.py`'s `_select()` imports this module.
if TYPE_CHECKING:
    from PySide6.QtCore import QMimeData

    from snipux.capture import BackendRegistry
    from snipux.recording import RecorderRegistry


def _problem_in(report: str | None) -> str | None:
    return None if report is None else setup_desktop.shortcut_problem(report)


def _bind_optional(action: setup_desktop.ShortcutAction, shortcut: str | None) -> str:
    exec_path = setup_desktop.find_console_script()
    if exec_path is None:
        return tr(
            "Settings saved, but the snipux console script could not be "
            "found, so the {shortcut} was not re-bound.",
            shortcut=action.noun,
        )
    return setup_desktop.bind_linux_shortcut(exec_path, shortcut, action=action)


class LinuxPlatform(Platform):
    def __init__(self):
        super().__init__()
        self._monitors = Monitors()
        self._overlays = OverlayRules()
        self._focus = OverlayFocus()
        self._maximised = MaximisedWindows()

    def install_desktop_integration(
        self,
        *,
        shortcut: str | None = None,
        record_shortcut: str | None = None,
        history_shortcut: str | None = None,
    ) -> int:
        self.shortcut_problem = None
        self.record_shortcut_problem = self.history_shortcut_problem = None
        self.tool_shortcut_problems.clear()
        return setup_desktop.run_setup(
            shortcut=shortcut,
            record_shortcut=record_shortcut,
            history_shortcut=history_shortcut,
            on_bound=self._on_bound,
        )

    def _on_bound(
        self,
        report: str,
        record_report: str | None,
        history_report: str | None,
        *tool_reports: str | None,
    ) -> None:
        self.shortcut_problem = setup_desktop.shortcut_problem(report)
        self.record_shortcut_problem = _problem_in(record_report)
        self.history_shortcut_problem = _problem_in(history_report)
        for tool, said in zip(setup_desktop.TOOLS, tool_reports):
            self.tool_shortcut_problems[tool] = _problem_in(said)

    def install_editor_integration(self) -> int:
        return setup_desktop.install_editor_entries()

    def remove_desktop_integration(self) -> int:
        return setup_desktop.run_remove()

    def starts_at_login(self) -> bool:
        return setup_desktop.starts_at_login()

    def set_start_at_login(self, enabled: bool) -> bool:
        return setup_desktop.set_start_at_login(enabled)

    def bind_shortcut(self, shortcut: str | None = None) -> str:
        # find_console_script()'s failure is reported here, not inside
        # bind_gnome_shortcut() -- the same split setup_desktop.run_setup()
        # already makes between "no console script" (fatal) and every other
        # step (a note) -- see its own docstring.
        exec_path = setup_desktop.find_console_script()
        if exec_path is None:
            return tr(
                "Settings saved, but the snipux console script could not be "
                "found, so the shortcut was not re-bound."
            )
        return setup_desktop.bind_linux_shortcut(exec_path, shortcut)

    def unbind_shortcut(self) -> str:
        return setup_desktop.unbind_linux_shortcut()

    def bind_record_shortcut(self, shortcut: str | None = None) -> str:
        return _bind_optional(setup_desktop.RECORD, shortcut)

    def unbind_record_shortcut(self) -> str:
        return setup_desktop.unbind_linux_shortcut(action=setup_desktop.RECORD)

    def holds_record_shortcut(self) -> bool:
        return setup_desktop.linux_shortcut_is_set(setup_desktop.RECORD)

    def bind_history_shortcut(self, shortcut: str | None = None) -> str:
        return _bind_optional(setup_desktop.HISTORY, shortcut)

    def unbind_history_shortcut(self) -> str:
        return setup_desktop.unbind_linux_shortcut(action=setup_desktop.HISTORY)

    def holds_history_shortcut(self) -> bool:
        return setup_desktop.linux_shortcut_is_set(setup_desktop.HISTORY)

    def bind_tool_shortcut(
        self, action: setup_desktop.ShortcutAction, shortcut: str | None = None
    ) -> str:
        return _bind_optional(action, shortcut)

    def unbind_tool_shortcut(self, action: setup_desktop.ShortcutAction) -> str:
        return setup_desktop.unbind_linux_shortcut(action=action)

    def holds_tool_shortcut(self, action: setup_desktop.ShortcutAction) -> bool:
        return setup_desktop.linux_shortcut_is_set(action)

    def notify(self, title: str, message: str) -> bool:
        return notifications.notify(title, message)

    def desktop_accent(self) -> str | None:
        return accent.desktop_accent()

    def offer_file(self, mime: "QMimeData", name: str, content: bytes) -> None:
        path = dragged_files.write(name, content)
        if path is not None:
            mime.setUrls([QUrl.fromLocalFile(str(path))])

    def default_save_folder(self) -> Path:
        return setup_desktop.default_save_folder()

    def certificate_bundle(self) -> Path | None:
        return certificates.bundle()

    def update_asset_name(self, version: str) -> str | None:
        """The AppImage for `version`, for a snipux running from an
        AppImage it is able to replace.

        Nothing for the rest: pip and pipx have a command of their own, the
        `.deb` needs root, and an AppImage in a folder this user cannot
        write to was put there by something else, which is what updates it
        (`manual_update_hint` says which).
        """
        appimage = linux_appimage.running_appimage()
        if appimage is None or not linux_appimage.can_replace(appimage):
            return None
        return linux_appimage.asset_name(version)

    def install_update(self, downloaded: Path) -> bool:
        """Put the downloaded AppImage where the running one is, keeping
        the old one beside it as `<name>.<version>.bak`.

        The path does not change, so the app menu entry, autostart and the
        shortcut are left exactly as they are -- see linux_appimage.py.
        """
        appimage = linux_appimage.running_appimage()
        if appimage is None:
            return False
        linux_appimage.install(downloaded, appimage, __version__)
        return True

    def relaunch_after_update(self) -> bool | None:
        appimage = linux_appimage.running_appimage()
        if appimage is None:
            return None
        return linux_appimage.relaunch(appimage)

    def manual_update_hint(self, version: str) -> str:
        return linux_appimage.manual_update_hint(version)

    def active_screen_geometry(self) -> QRect | None:
        """The focused Hyprland output, matched back to Qt's geometry.

        Qt reports ``QCursor.pos() == (0, 0)`` on Hyprland's Wayland
        backend, even when the pointer is on another output. Hyprland keeps
        the focused output in ``hyprctl monitors -j`` and updates it as the
        pointer moves, so use that answer only for a real Hyprland session.
        Every failure degrades to the base class's portable fallback.
        """
        if not setup_desktop.is_hyprland_session():
            return None
        return self._monitors.focused_geometry()

    def records_cursor(self) -> bool:
        """True: GNOME's screencast takes a `draw-cursor` option, which
        `GnomeScreencastBackend` passes straight through."""
        return True

    def build_capture_registry(self) -> BackendRegistry:
        return capture.build_linux_registry()

    def build_recording_registry(self) -> RecorderRegistry:
        return recording.build_linux_registry()

    def reserved_margins(self, screen) -> QMargins:
        """Desktop bars and docks which Qt does not report here.

        `QScreen.availableGeometry()` comes back equal to `geometry()` for
        every monitor on Ubuntu/GNOME under X11 -- measured on a three
        monitor desktop where `_NET_WORKAREA` said `0, 32, 6400, 1337`: the
        shell had reserved 32px along the top and, with the Ubuntu Dock fixed
        to the bottom, 71px along the bottom of the tallest monitor, and Qt
        passed on none of it. The base implementation's portable answer is
        therefore nothing at all here. The chooser hung its 54px panel flush
        against an edge the shell was already painting 32px of its own over,
        and the floating bar for a selection reaching the bottom of that
        monitor sat under the dock, where none of it could be clicked.

        Hyprland exposes the equivalent per-output reservation in
        ``hyprctl monitors -j``. Snipux's Hyprland overlay deliberately no
        longer enters fullscreen, so Omarchy's bar stays visible and its
        reservation must inset capture chrome even though the frozen pixels
        themselves still cover the complete monitor.

        That is a reason to skip the X11-only `xprop` fallback below, not a
        reason to stop asking Qt: `portable` is still a real query --
        `QScreen.availableGeometry()`, read whatever the session type -- so a
        compositor that *did* reserve space on Wayland is returned before
        session type is even consulted. Returning `portable` rather than
        empty margins is what keeps that true: nothing comes back because
        Wayland genuinely reserved nothing, never because this gave up
        asking.
        """
        portable = super().reserved_margins(screen)
        if not portable.isNull():
            return portable
        if session.on_hyprland_wayland():
            return self._monitors.reserved_margins(screen)
        if session.on_x11():
            return x11.reserved_margins(screen)
        return portable

    def skip_map_animation(self, widget) -> bool:
        """Arrange for the capture overlay to map without animation.

        GNOME Shell animates the mapping of `NORMAL`, `DIALOG` and
        `MODAL_DIALOG` windows only (`windowManager.js`, `_mapWindow`), and
        maps every other type at once. Of the types it leaves alone, splash
        took keyboard focus soonest when tried with real overlays on a GNOME 46
        X11 desk: utility and notification windows still had none 120ms after
        mapping, and the overlay lives on the keyboard. Bypassing the window
        manager skips the animation too, but such a window never becomes the
        active window at all (see the flags in `OverlayWindow.__init__`).

        Hyprland can apply a rule before the first map instead -- see
        `OverlayRules.skip_map_animation`.
        """
        if session.on_hyprland_wayland():
            return self._overlays.skip_map_animation(widget)
        if not session.on_x11():
            return False
        widget.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeSplash, True)
        return True

    # What `set_app_identity` names this process. Wayland's app id, which
    # Hyprland reports as the window class and every dock and switcher
    # looks the icon up by; it has to be the installed `snipux.desktop`.
    APP_ID = "snipux"

    def set_app_identity(self) -> None:
        """Name the process after its desktop entry.

        Qt otherwise takes the app id from the program's name, which is
        `snipux` from the AppImage but `__main__.py` or `python3` from a
        pip install, so docks showed a blank icon and no window rule could
        tell Snipux's windows from any other Python program's.
        """
        QGuiApplication.setDesktopFileName(self.APP_ID)

    def prepare_window(self, widget) -> None:
        if session.on_hyprland_wayland():
            own_windows.keep_second_title_bar_off(self.APP_ID)

    def maximised(self, widget) -> bool | None:
        if not session.on_hyprland_wayland():
            return None
        return own_windows.maximised(widget)

    def toggle_maximised(self, widget) -> bool:
        return session.on_hyprland_wayland() and own_windows.toggle_maximised(widget)

    def minimise(self, widget) -> bool:
        return session.on_hyprland_wayland() and own_windows.minimise(widget)

    def place_capture_overlay(self, widget, screen) -> bool:
        return self._overlays.place(widget, screen)

    def prefetch_snip_state(self, screen_names: list[str], geometry_provider) -> None:
        """Hyprland: have the four answers the overlay needs ready before
        the screenshot is back. Each is a ~4ms `hyprctl` spawn, and asked in
        turn after the screenshot three of them were ~15ms of waiting with nothing on
        screen; `grim` takes 55ms or more, so asked beside it they cost
        nothing. Each answer lands in the cache its ordinary caller reads."""
        try:
            if not session.on_hyprland_wayland():
                return
            self._monitors.all()
            if self._overlays.ready:
                self._overlays.install([n for n in screen_names if n])
            active_window = getattr(geometry_provider, "active_window", None)
            if callable(active_window):
                active_window()
            self._maximised.note()
        except Exception:  # noqa: BLE001 - a head start, never worth failing a snip for
            pass

    def keep_others_maximised(self, widget) -> None:
        if session.on_hyprland_wayland():
            self._maximised.keep(widget.windowTitle())

    def take_keyboard_focus(self, widget) -> bool:
        """Qt's `activateWindow()` is enough everywhere but on Hyprland --
        see `OverlayFocus`."""
        if session.on_hyprland_wayland() and widget.windowTitle().startswith(
            "snipux-capture-overlay"
        ):
            self._focus.take(widget)
        return True

    def places_windows(self) -> bool:
        """True under X11. Under Wayland a client cannot place its own
        window at all; the compositor does."""
        return capture.detect_session_type() == "x11"

    def place_recording_controls(
        self, widget, top_left: QPoint, size: QSize
    ) -> bool:
        if not setup_desktop.is_hyprland_session():
            return super().place_recording_controls(widget, top_left, size)
        return recording_windows.place_controls(
            widget, top_left, size, self._maximised.keep
        )

    def show_recording_frame(self, widgets) -> bool:
        # X11 (and tests exercising the portable contract) can use Qt's
        # requested geometries directly.  Check that capability first: the
        # login environment may still name Hyprland while Qt itself is
        # deliberately running on another platform, as the headless suite
        # does.
        if self.places_windows():
            return super().show_recording_frame(widgets)
        if not setup_desktop.is_hyprland_session():
            return super().show_recording_frame(widgets)
        return recording_windows.show_frame(widgets, self._maximised.keep)

    def uses_single_recording_frame_window(self) -> bool:
        """Avoid four independently configured surfaces on Hyprland."""
        return (
            not self.places_windows()
            and setup_desktop.is_hyprland_session()
        )

    def watch_input(self) -> InputWatch | None:
        if self.input_watch_unavailable_reason():
            return None
        try:
            return input_watch.X11InputWatch()
        except OSError as problem:
            log.note(f"Note: clicks cannot be seen: {problem}")
            return None

    def input_watch_unavailable_reason(self) -> str:
        if session.on_x11():
            return ""
        return tr("Wayland does not let a program see clicks in others")

    def can_pin(self) -> bool:
        """True under X11, where an ordinary window can be placed at a
        given rect and asked to stay on top -- the recording bar already
        relies on the second half of that (`flowbars`,
        `WindowStaysOnTopHint`). False under Wayland: a Wayland client can
        neither place its own window nor ask to stay on top, so a pin there
        could meet neither of Pin's own acceptance criteria.
        """
        return capture.detect_session_type() == "x11"

    def pin_unavailable_reason(self) -> str:
        if self.can_pin():
            return ""
        return tr("Wayland doesn't let an app place its own window or keep it on top.")

    def follows_scrolling(self) -> bool:
        """True under X11 and, with grim, on Hyprland. Elsewhere on Wayland
        a grab goes through the portal, which may ask, flash or take a
        second, and the bar cannot be kept off the region."""
        can_place = self.places_windows() or self.uses_single_recording_frame_window()
        return can_place and bool(self.build_capture_registry().unnoticed())

    def scrolling_unavailable_reason(self) -> str:
        if self.follows_scrolling():
            return ""
        if self.uses_single_recording_frame_window():
            return tr("Install grim to use this")
        return tr("Not possible on this Wayland desktop")

    def recognizes_text(self) -> bool:
        """True where a system `tesseract` is on `PATH`.

        Found, never required -- the same rule as `ffmpeg`. Only a `PATH`
        lookup, because the overlay asks every time it opens; it is also
        why installing tesseract takes effect on the next snip, with no
        restart.
        """
        return tesseract_ocr.available()

    def text_recognition_unavailable_reason(self) -> str:
        return "" if tesseract_ocr.available() else tesseract_ocr.install_hint()

    def recognize_text(self, image) -> list:
        return tesseract_ocr.recognize(image)

    def _records_with_gpu_screen_recorder(self) -> bool:
        return (
            capture.detect_session_type() == "wayland"
            and shutil.which("gpu-screen-recorder") is not None
        )


    def records_audio(self) -> bool:
        """Whether the selected Linux recording route can carry sound."""
        if self._records_with_gpu_screen_recorder():
            return True
        capabilities = ffmpeg.probe()
        return capabilities is not None and capabilities.records_sound

    def audio_unavailable_reason(self) -> str:
        if self._records_with_gpu_screen_recorder():
            return ""
        capabilities = ffmpeg.probe()
        if capabilities is None:
            return tr(
                "Recording sound on Linux needs ffmpeg installed -- GNOME's "
                "screen recorder has no audio of its own."
            )
        if capabilities.records_sound:
            return ""
        return tr(
            "This ffmpeg cannot record sound: it needs PulseAudio input and "
            "the Opus encoder."
        )
