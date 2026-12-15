"""What an OS does to make Snipux an installed application."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Callable

    from PySide6.QtCore import QMimeData

    from snipux.platform.base.notification import ActionNotification
    from snipux.setup_desktop import ShortcutAction


class DesktopOperations(ABC):
    """Launchers, the global shortcut, starting at login, where files go."""

    # Why the global shortcut could not be bound, or None where it was. Set
    # by whichever step binds it on this OS, which is not the same one on
    # each: setup on Linux, the resident process on Windows.
    shortcut_problem: str | None = None
    # The same for the record shortcut. None where it is off, too.
    record_shortcut_problem: str | None = None
    # And for the recents'.
    history_shortcut_problem: str | None = None

    def __init__(self):
        # And for each of `setup_desktop.TOOLS`.
        self.tool_shortcut_problems: dict[ShortcutAction, str | None] = {}

    @abstractmethod
    def install_desktop_integration(
        self,
        *,
        shortcut: str | None = None,
        record_shortcut: str | None = None,
        history_shortcut: str | None = None,
    ) -> int:
        """Set up whatever makes an installed snipux launchable and
        discoverable outside a terminal. `shortcut`, if given, is bound
        (and remembered) instead of whatever default applies;
        `record_shortcut` is the same for the shortcut that starts a
        recording and `history_shortcut` for the one that shows the
        recents, and "off" turns either off. Returns a process exit
        code: 0 on success.
        """

    @abstractmethod
    def install_editor_integration(self) -> int:
        """Write only the image and video editors' launcher entries and
        "Open with" registrations, and refresh the app icon -- the part of
        `install_desktop_integration()` an upgrade from an older snipux is
        missing. Leaves the shortcut and autostart alone, so
        a user who changed either since is not overruled. Returns a process
        exit code: 0 on success.
        """

    @abstractmethod
    def remove_desktop_integration(self) -> int:
        """Undo everything `install_desktop_integration()` did. Returns a
        process exit code: 0 on success.
        """

    @abstractmethod
    def starts_at_login(self) -> bool:
        """Whether whatever starts snipux at login is in place."""

    @abstractmethod
    def set_start_at_login(self, enabled: bool) -> bool:
        """Put that in place, or take it away, and say whether it worked.
        Touches nothing else `install_desktop_integration()` writes."""

    @abstractmethod
    def bind_shortcut(self, shortcut: str | None = None) -> str:
        """(Re)bind the global shortcut that starts a snip, without
        touching the rest of desktop integration -- what Settings calls
        after a user changes their shortcut. `shortcut` defaults to
        whatever is already remembered. Returns a one-line, human-readable
        report of what happened; never raises.
        """

    @abstractmethod
    def unbind_shortcut(self) -> str:
        """The counterpart to `bind_shortcut()`. Returns a one-line,
        human-readable report; never raises.
        """

    @abstractmethod
    def bind_record_shortcut(self, shortcut: str | None = None) -> str:
        """(Re)bind the global shortcut that opens the overlay on its
        record side -- `bind_shortcut()`'s twin, held separately so
        neither can replace the other. `shortcut` defaults to whatever is
        remembered; when that is nothing (the user turned it off), whatever
        was bound for it is released. Returns a one-line, human-readable
        report; never raises.
        """

    @abstractmethod
    def unbind_record_shortcut(self) -> str:
        """The counterpart to `bind_record_shortcut()`. Returns a one-line,
        human-readable report; never raises.
        """

    @abstractmethod
    def holds_record_shortcut(self) -> bool:
        """Whether a record shortcut is bound now, whichever key it is on.
        What tells a shortcut change in Settings that an install from before there was
        one still has it to bind.
        """

    @abstractmethod
    def bind_history_shortcut(self, shortcut: str | None = None) -> str:
        """`bind_record_shortcut()` for the shortcut that shows the
        recents."""

    @abstractmethod
    def unbind_history_shortcut(self) -> str:
        """The counterpart to `bind_history_shortcut()`."""

    @abstractmethod
    def holds_history_shortcut(self) -> bool:
        """`holds_record_shortcut()` for the recents'."""

    @abstractmethod
    def bind_tool_shortcut(
        self, action: ShortcutAction, shortcut: str | None = None
    ) -> str:
        """`bind_record_shortcut()` for one of `setup_desktop.TOOLS`."""

    @abstractmethod
    def unbind_tool_shortcut(self, action: ShortcutAction) -> str:
        """The counterpart to `bind_tool_shortcut()`."""

    @abstractmethod
    def holds_tool_shortcut(self, action: ShortcutAction) -> bool:
        """`holds_record_shortcut()` for one of them."""

    @abstractmethod
    def default_save_folder(self) -> Path:
        """Where a snip should be saved when the user hasn't chosen
        otherwise.
        """

    def app_settings_folder(self) -> Path:
        """The folder desktop apps keep their settings in, one folder each:
        where another program's settings are found, such as Claude
        Desktop's. XDG's by default."""
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")

    def offer_file(self, mime: "QMimeData", name: str, content: bytes) -> None:
        """Have a drag's `mime` carry `content` as a file called `name`, with
        nothing written to disk. Nothing where that cannot be done: what is
        dragged is then only a picture."""

    def live_shortcuts(self) -> list[tuple[str, str]] | None:
        """Every combination the window system has bound right now, as
        (shortcut, what it does), Snipux's own left out. None where that
        cannot be asked."""
        return None

    def desktop_accent(self) -> str | None:
        """The desktop's own accent colour, `#rrggbb`, where it has one."""
        return None

    def has_screen(self) -> bool:
        """Whether this process was started where there is a screen to
        reach. False on Linux over SSH, say, where Qt aborts on start."""
        return True

    def set_app_identity(self) -> None:
        """Tell the OS this process is Snipux, before any window exists.

        Needed where the OS names a running app after its executable, and
        that executable is the Python interpreter. Never raises; the
        default does nothing, which is right where the OS already names
        the app from its own entry (Linux's `.desktop` file).
        """

    def notify(self, title: str, message: str) -> bool:
        """Put a notification on the desktop without a tray icon to hang it
        from, and say whether one was handed over. What a resident with no
        icon reports through: there, "Snip failed" went to a terminal nobody
        has open.

        False by default -- no way to, so the caller logs it instead. Never
        raises and never blocks: it is called from the handlers of other
        failures, on the UI thread.
        """
        return False

    def notify_with_actions(
        self,
        notification: ActionNotification,
        on_action: Callable[[str], None],
        on_failed: Callable[[], None],
    ) -> bool:
        """Put a notification with a picture and buttons on the desktop.

        False by default -- no way to, so the caller says it some plainer
        way. Never raises and never blocks. `on_action` gets the key of
        what was clicked, and `on_failed` is called if the notification
        turns out not to be shown after all; both on the UI thread.
        """
        return False
