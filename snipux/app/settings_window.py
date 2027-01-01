"""Opening Settings."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from snipux import log
from snipux.app.crashlog import crash_log_path
from snipux.app.shortcut import CaptureShortcut
from snipux.app.windows import present, release_closed
from snipux.feedback.opening import send_feedback as open_feedback

if TYPE_CHECKING:
    from snipux.app.updating.status import UpdateStatus
    from snipux.settings import SettingsDialog


def send_feedback() -> None:
    open_feedback(crash_log_path(), log.notes_path())


class SettingsWindow:
    """The one Settings window, while it is open.

    Held because a parentless widget is fair game for Python's GC to collect
    out from under a window still on screen. Non-modal, so a snip can still
    be taken while it is open.
    """

    def __init__(
        self,
        shortcut: CaptureShortcut,
        on_saved: Callable[[str], None],
        on_show_tour: Callable[[], None] | None = None,
        on_check_updates: Callable[[], None] | None = None,
        on_try_lesson: Callable[[str], None] | None = None,
        update_status: Callable[[], UpdateStatus | None] = lambda: None,
    ):
        self._shortcut = shortcut
        self._on_saved = on_saved
        self._on_show_tour = on_show_tour
        self._on_check_updates = on_check_updates
        self._on_try_lesson = on_try_lesson
        self._update_status = update_status
        self.dialog: SettingsDialog | None = None

    def open(self, page: str = "") -> None:
        """Show the Settings window, or raise the one already open; on
        `page` where one is named."""
        if self.dialog is None or not self.dialog.isVisible():
            from snipux.settings import SettingsDialog
            from snipux.webui import dress

            self._shortcut.note_what_is_bound()
            self.dialog = SettingsDialog(
                on_saved=self._on_saved, on_report_problem=send_feedback,
                on_show_tour=self._on_show_tour,
                on_check_updates=self._on_check_updates,
                on_try_lesson=self._on_try_lesson,
                update_status=self._update_status(),
            )
            dress(self.dialog, "settings")
            self.dialog.closed.connect(self._forget)
        if page in self.dialog.pages:
            self.dialog.show_page(page)
        present(self.dialog)

    def _forget(self) -> None:
        from snipux.webui import undress

        undress(self.dialog)
        self.dialog = None
        release_closed()
