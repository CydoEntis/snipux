"""The two global shortcuts: holding them, and binding new ones."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.record_shortcut import RecordShortcut
from snipux.platform.windows import HotkeyEventFilter


class CaptureShortcut:
    """Which combination the OS has, as far as this process knows. The record
    shortcut's half is `RecordShortcut`'s; both are bound from here, the snip
    one first, so that a clash is the record shortcut's to lose."""

    def __init__(self, notices: Notices):
        self._notices = notices
        self._record = RecordShortcut()
        # What a Save in Settings is compared with. None when nothing has
        # been seen to take.
        self.bound: str | None = None
        self._bind_failed = False
        self.hotkey_filter: HotkeyEventFilter | None = None

    def listen(
        self, on_pressed: Callable[[], None], on_record_pressed: Callable[[], None]
    ) -> None:
        """Register the two Windows global hotkeys (defaulting to Ctrl+Alt+S
        and Ctrl+Alt+R) and start listening for them. A no-op everywhere
        else -- the desktop already owns the keybindings on Linux and invokes
        `snipux --snip` or `--record` itself.

        `RegisterHotKey` is a real OS-level registration for as long as this
        call holds it, so only the process that is really going to stay
        resident calls this.

        A clash with another application's own hotkey -- the one failure
        mode `RegisterHotKey` documents -- is reported by name rather than
        swallowed; `platform.current.registered_shortcut` staying `None`
        afterwards is how that is told apart from success without parsing
        the report string (see `WindowsPlatform.bind_shortcut`).
        """
        if not HotkeyEventFilter.is_available():
            return

        self.hotkey_filter = HotkeyEventFilter(on_pressed, on_record_pressed)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        # Best-effort: Windows already releases the registration itself the
        # moment this process's thread goes away, clean exit or not (see
        # WindowsPlatform.unbind_shortcut), so this is tidiness for a clean
        # Quit, not the mechanism a restart's re-registration depends on.
        QApplication.instance().aboutToQuit.connect(platform.current.unbind_shortcut)
        QApplication.instance().aboutToQuit.connect(platform.current.unbind_record_shortcut)
        self._bind_at_startup()

    def _bind_at_startup(self) -> None:
        """Said only when one could not be had: a routine bind is not worth a
        balloon."""
        message = platform.current.bind_shortcut()
        platform.current.shortcut_problem = None
        if platform.current.registered_shortcut is None:
            platform.current.shortcut_problem = message
        self._say(platform.current.shortcut_problem, self._record.bind_at_startup())

    def _say(self, *messages: str | None) -> None:
        """One balloon for both: a second replaces the first before it has
        been read."""
        said = "\n".join(message for message in messages if message)
        if said:
            self._notices.say(said)

    def note_what_is_bound(self) -> None:
        """Remember it as Settings opens, to compare with what it saves."""
        self._record.note()
        if HotkeyEventFilter.is_available():
            self.bound = getattr(platform.current, "registered_shortcut", None)
        elif not self._bind_failed:
            self.bound = setup_desktop.load_shortcut()

    def bind_if_changed(self) -> None:
        """Re-bind the stored shortcuts, which neither GNOME nor a
        still-running `RegisterHotKey` registration knows about on its own.
        The platform seam chooses Windows' live registration, GNOME's custom
        keybinding, or Hyprland's config binding.

        Only when it changed, or when the last try did not take. Binding on
        every Save put back a shortcut the user had since changed in GNOME's
        own settings, and announced a shortcut nobody had touched.
        """
        self._say(self._bind_snip_if_changed(), self._record.bind_if_changed())

    def _bind_snip_if_changed(self) -> str:
        shortcut = setup_desktop.load_shortcut()
        if shortcut == self.bound:
            return ""
        message = platform.current.bind_shortcut()
        # Linux's report is all there is to go by: the shortcut belongs to
        # the desktop, which says nothing back.
        self._bind_failed = not message.startswith("Bound")
        self.bound = None if self._bind_failed else shortcut
        return message
