"""The Windows `Platform`: each operation, handed to the facility that does it."""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMargins, QRect
from PySide6.QtGui import QGuiApplication
from PySide6.QtMultimedia import QMediaDevices

from snipux import capture, recording, setup_desktop
from snipux.i18n import tr

from . import (
    accent,
    certificates,
    console,
    dragged_files,
    foreground,
    input_watch,
    integration,
    launcher,
    loopback,
    message_box,
    microphone_sound,
    priority,
    stable_copy,
    updates,
    window_attributes,
    work_area,
)
from .. import windows_ocr, windows_portable
from ..base import Platform, UnimplementedPlatformError, UpdateError
from ..base.inputwatch import InputWatch
from ..base.sound import SoundSource
from .folders import portable_exe_path, roaming_app_data_dir
from .hotkeys import Hotkeys
from .shell_link import APP_USER_MODEL_ID

# Type-only: the capture and recording packages import this package at their
# top, so a name imported out of either here could still be undefined when
# `platform/__init__.py`'s `_select()` imports this module.
if TYPE_CHECKING:
    from PySide6.QtCore import QMimeData

    from snipux.capture import BackendRegistry
    from snipux.recording import RecorderRegistry

_PLATFORM_NAME = "Windows"


class WindowsPlatform(Platform):
    # Media Foundation's, which Qt reaches as `h264_mf` -- measured, see
    # `snipux/__init__.py`.
    qt_encodes_h264 = True

    def __init__(self):
        super().__init__()
        self._hotkeys = Hotkeys()
        # The portable update to start once this process is ready to quit.
        self._portable_update: Path | None = None

    @property
    def registered_shortcut(self) -> str | None:
        """What this process holds a registration for, if anything."""
        return self._hotkeys.registered(setup_desktop.SNIP)

    @property
    def registered_record_shortcut(self) -> str | None:
        """The same for the record shortcut."""
        return self._hotkeys.registered(setup_desktop.RECORD)

    def install_desktop_integration(
        self,
        *,
        shortcut: str | None = None,
        record_shortcut: str | None = None,
        history_shortcut: str | None = None,
    ) -> int:
        """`snipux --setup` on Windows -- see `integration.py` for what that
        is and why."""
        return integration.install(shortcut, record_shortcut, history_shortcut)

    def install_editor_integration(self) -> int:
        return integration.install_editor()

    def remove_desktop_integration(self) -> int:
        return integration.remove()

    def starts_at_login(self) -> bool:
        return integration.starts_at_login()

    def set_start_at_login(self, enabled: bool) -> bool:
        return integration.set_start_at_login(enabled)

    def ensure_stable_install(self) -> Path | None:
        """SNX-103: `Platform`'s optional hook (see its own docstring for
        why this one isn't part of the required six), overridden here to
        forward to `ensure_stable_copy()`.

        `app._become_resident()` calls this once, on every launch that
        becomes the resident instance -- deliberately not folded into
        `install_desktop_integration()` alone, even though that also calls
        `ensure_stable_copy()` (see its own docstring): the latter only
        runs on the one launch that either explicitly asked for `--setup`
        or has never set up before, per `run_first_launch_setup()`'s
        one-time record, so relying on it alone would leave a *newer*
        portable download run over an already-set-up older install never
        relocating itself at all, in direct contradiction of SNX-103's own
        "running a newer version over an older install replaces it"
        acceptance criterion.
        """
        return stable_copy.ensure_stable_copy()

    def hand_off_to_stable_install(self, arguments: list[str]) -> int | None:
        """Run this launch from the folder build the portable exe installs
        itself as (`windows_portable`), so only the first run of a version
        pays for unpacking it.

        The console is joined only once the install is settled. Installing
        starts the new copy once to prove it runs, and a copy started from
        a process that already had the terminal would print into it.

        A launch by the version this one is to replace finishes that update
        instead.
        """
        if windows_portable.is_update(portable_exe_path(), arguments):
            return windows_portable.finish_update(
                portable_exe_path(), arguments, tell=message_box.show
            )
        return windows_portable.hand_off(
            portable_exe_path(),
            arguments,
            before_start=lambda: console.reattach_console(attach=bool(arguments)),
        )

    def relaunch_without_console(self) -> bool:
        """#52: start the resident app again under `windowless_launcher()`
        and return True, so a bare `snipux` -- typed in a terminal, or run
        by a shortcut `--setup` wrote before `snipuxw` existed -- can exit
        and take its console with it instead of being closed along with it.

        False, with nothing started, when there is no launcher to be sure
        of or it cannot be started. The caller then becomes the resident app
        itself, which is what every launch did before this existed -- a
        console left open is worse than none, but far better than no Snipux.
        """
        return launcher.relaunch()

    def bind_shortcut(self, shortcut: str | None = None) -> str:
        """(Re)register the global hotkey via Win32's `RegisterHotKey` --
        Windows' own equivalent of Linux's GNOME custom-keybinding
        dance, except the registration is held by this process for as long
        as it runs rather than remembered by a desktop service (SNX-91).
        `shortcut` defaults to whatever `setup_desktop` remembers
        (`DEFAULT_SHORTCUT`, `Control+Alt+S`, the first time).

        Never raises: a combination already owned by another application is
        the expected, documented way `RegisterHotKey` fails, not a bug, and
        is reported back as a one-line, human-readable clash -- by the
        shortcut's own name, since Win32 has no way to ask *who* holds it,
        unlike GNOME's introspectable schemas -- rather than swallowed. That
        is the acceptance criterion this exists for; `self.registered_shortcut`
        staying `None` afterwards is how a caller (`app`) tells a real
        bind apart from one of these without parsing the message text.
        """
        return self._hotkeys.bind(setup_desktop.SNIP, shortcut)

    def unbind_shortcut(self) -> str:
        """The counterpart to `bind_shortcut()`: releases whatever this
        process currently holds, if anything.

        Also what a clean exit calls (`app` connects this to
        `QApplication.aboutToQuit`) -- though it is not what makes an
        *unclean* one safe. `RegisterHotKey` ties the registration to the
        calling thread, and Windows releases it the moment that thread (and
        so this single-threaded process) goes away, whether this ever runs
        or not -- which is the actual guarantee behind "a restart can
        re-register it", not this method.
        """
        return self._hotkeys.release(setup_desktop.SNIP)

    def bind_record_shortcut(self, shortcut: str | None = None) -> str:
        """`bind_shortcut()` for the shortcut that starts a recording: a
        second `RegisterHotKey`, under an id of its own, so the two are
        held, rebound and released independently.
        """
        return self._hotkeys.bind_optional(setup_desktop.RECORD, shortcut)

    def unbind_record_shortcut(self) -> str:
        return self._hotkeys.release(setup_desktop.RECORD)

    def holds_record_shortcut(self) -> bool:
        return self._hotkeys.registered(setup_desktop.RECORD) is not None

    def bind_history_shortcut(self, shortcut: str | None = None) -> str:
        return self._hotkeys.bind_optional(setup_desktop.HISTORY, shortcut)

    def unbind_history_shortcut(self) -> str:
        return self._hotkeys.release(setup_desktop.HISTORY)

    def holds_history_shortcut(self) -> bool:
        return self._hotkeys.registered(setup_desktop.HISTORY) is not None

    def bind_tool_shortcut(
        self, action: setup_desktop.ShortcutAction, shortcut: str | None = None
    ) -> str:
        return self._hotkeys.bind_optional(action, shortcut)

    def unbind_tool_shortcut(self, action: setup_desktop.ShortcutAction) -> str:
        return self._hotkeys.release(action)

    def holds_tool_shortcut(self, action: setup_desktop.ShortcutAction) -> bool:
        return self._hotkeys.registered(action) is not None

    def set_app_identity(self) -> None:
        """`SetCurrentProcessExplicitAppUserModelID`, so the taskbar shows
        Snipux's window icon instead of pythonw.exe's. Must run before the
        first window is created; best-effort."""
        try:
            set_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
            set_id.argtypes = [ctypes.c_wchar_p]
            set_id(APP_USER_MODEL_ID)
        except (AttributeError, OSError):
            pass

    def find_shortcut_conflict(self, shortcut: str) -> str | None:
        """None if `shortcut` looks free to register, else a short name of
        whatever already holds it -- the Windows answer (SNX-93) to
        `setup_desktop.find_shortcut_conflicts_named()`'s GNOME one, which
        Settings' conflict banner and Save button both call instead of that
        on Windows (`HotkeyEventFilter.is_available()` is what tells them
        apart, the same capability check `app`'s own platform-dependent
        paths already use).
        """
        return self._hotkeys.find_conflict(shortcut)

    def desktop_accent(self) -> str | None:
        return accent.desktop_accent()

    def offer_file(self, mime: "QMimeData", name: str, content: bytes) -> None:
        dragged_files.offer(mime, name, content)

    def default_save_folder(self) -> Path:
        raise UnimplementedPlatformError(_PLATFORM_NAME, "default_save_folder")

    def app_settings_folder(self) -> Path:
        return roaming_app_data_dir()

    def prepare_recording(self) -> None:
        """Which of the graphics card's encoders the system ffmpeg can use,
        found on a thread of its own (`recording/windows/fast/probe.py`)."""
        from snipux.recording.windows.fast import probe

        probe.start()

    def records_cursor(self) -> bool:
        """True where the fast recorder will record: `ddagrab` draws the
        pointer or not (`draw_mouse`). Never waits for the probe -- until it
        has answered this is False, as for the Qt recorder."""
        from snipux.recording.windows.fast import probe

        probe.start()
        found = probe.result()
        return found is not None and found.usable

    def cursor_toggle_unavailable_reason(self) -> str:
        """Why `records_cursor()` is False: the Qt recorder records here, and
        `QScreenCapture` exposes no cursor option of any kind, so there is
        nothing to wire a toggle to. Whether the pointer appears is whatever
        Windows' own capture does.
        """
        return tr("Windows records whatever the capture shows")

    def fetch_authorities(self, url: str, user_agent: str) -> bool:
        return certificates.fetch_authorities(url, user_agent)

    def update_asset_name(self, version: str) -> str | None:
        return updates.update_asset_name(version)

    def build_kind(self) -> str:
        return updates.build_kind() or super().build_kind()

    def install_update(self, downloaded: Path) -> bool:
        """The portable exe replaces itself with nothing running, so its
        update is only kept here: `relaunch_after_update` starts it."""
        if not windows_portable.is_portable_install(portable_exe_path()):
            return updates.install_update(downloaded)
        if not windows_portable.can_update(portable_exe_path()):
            raise UpdateError(windows_portable.manual_hint(portable_exe_path()))
        self._portable_update = downloaded
        return True

    def relaunch_after_update(self) -> bool | None:
        update, self._portable_update = self._portable_update, None
        if update is not None:
            windows_portable.start_update(update)
        return None

    def update_kept_waiting(self, version: str) -> str:
        if self._portable_update is None:
            return super().update_kept_waiting(version)
        return tr(
            "Snipux {version} was not installed, because something in Snipux "
            "is still open. Close it and pick Update again.",
            version=version,
        )

    def confirm_update(self) -> bool:
        target = portable_exe_path()
        return windows_portable.is_this_process(target) and windows_portable.confirm(
            target
        )

    def manual_update_hint(self, version: str) -> str:
        if windows_portable.is_portable_install(portable_exe_path()):
            return windows_portable.manual_hint(portable_exe_path())
        return super().manual_update_hint(version)

    def skip_map_animation(self, widget) -> bool:
        return window_attributes.skip_map_animation(widget)

    def take_keyboard_focus(self, widget) -> bool:
        return foreground.take_keyboard_focus(widget)

    def build_capture_registry(self) -> BackendRegistry:
        return capture.build_windows_registry()

    def build_recording_registry(self) -> RecorderRegistry:
        return recording.build_windows_registry()

    def audio_source_unavailable_reason(self, source: str) -> str:
        """Each is available exactly when Windows has a device for it: the
        microphone is `QAudioInput` on the default input, and the computer's
        sound is WASAPI loopback (`loopback.py`) on the default output.
        """
        if source == recording.AUDIO_SYSTEM and QMediaDevices.defaultAudioOutput().isNull():
            return tr("No speakers or headphones found")
        if source == recording.AUDIO_MIC and QMediaDevices.defaultAudioInput().isNull():
            return tr("No microphone found")
        return ""

    def open_computer_sound(self) -> SoundSource:
        return loopback.LoopbackSource()

    def open_microphone(self, device_id: str) -> SoundSource:
        return microphone_sound.MicrophoneSource(device_id)

    def can_pin(self) -> bool:
        """True: Windows lets a client place its own window at a given rect
        and set `WindowStaysOnTopHint`, the two things a pin needs."""
        return True

    def places_windows(self) -> bool:
        return True

    def shows_result_card(self) -> bool:
        # Asked of Qt as well: an offscreen run has no desktop to put it on.
        return QGuiApplication.platformName() == "windows"

    def pin_unavailable_reason(self) -> str:
        return ""

    def follows_scrolling(self) -> bool:
        return True

    def scrolling_unavailable_reason(self) -> str:
        return ""

    def watch_input(self) -> InputWatch | None:
        return input_watch.WindowsInputWatch()

    def input_watch_unavailable_reason(self) -> str:
        return ""

    def recognizes_text(self) -> bool:
        return windows_ocr.available()

    def text_recognition_unavailable_reason(self) -> str:
        return "" if windows_ocr.available() else tr("Needs Windows PowerShell")

    def recognize_text(self, image) -> list:
        return windows_ocr.recognize(image)

    def reserved_margins(self, screen) -> QMargins:
        margins = work_area.taken_by_the_taskbar(screen)
        return super().reserved_margins(screen) if margins is None else margins

    def show_result_card(self, widget, rect: QRect) -> bool:
        """The taskbar is always on top as well, and a monitor of another
        scale can move a window as it is shown."""
        shown = super().show_result_card(widget, rect)
        if widget.geometry() != rect:
            widget.setGeometry(rect)
        window_attributes.keep_on_top(widget)
        return shown

    def exclude_from_capture(self, widget) -> bool:
        return window_attributes.exclude_from_capture(widget)

    def give_way(self, pid: int) -> None:
        priority.give_way(pid)

    def keep_on_top(self, widget) -> None:
        window_attributes.keep_on_top(widget)
