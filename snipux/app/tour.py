"""Opening the tour: by itself on the first launch, and when asked."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QTimer

from snipux import platform, setup_desktop
from snipux.app.windows import present, release_closed

if TYPE_CHECKING:
    from snipux.tour import TourWindow

# After the tray is up and the first launch's own balloon has had its moment.
_FIRST_LAUNCH_MS = 1200
# A first launch asked to snip straight away: try again once it is done.
_BUSY_RETRY_MS = 1000


def bound_shortcuts() -> dict[str, str | None]:
    """Each job the tour names, and the combination that does it -- or None
    where the user turned it off, or the desktop would not take it."""
    from snipux import tour

    current = platform.current
    text_problem = current.tool_shortcut_problems.get(setup_desktop.TEXT)
    return {
        tour.SNIP: _unless(setup_desktop.load_shortcut(), current.shortcut_problem),
        tour.RECORD: _unless(
            setup_desktop.load_record_shortcut(), current.record_shortcut_problem
        ),
        tour.RECENTS: _unless(
            setup_desktop.load_history_shortcut(), current.history_shortcut_problem
        ),
        tour.TEXT: _unless(setup_desktop.load_text_shortcut(), text_problem),
    }


def _unless(shortcut: str | None, problem: str | None) -> str | None:
    if shortcut is None or problem is not None:
        return None
    return setup_desktop.human_shortcut(shortcut)


class Tour:
    """The one tour window, while it is open. Held so Python's GC cannot
    collect it from under a window still on screen."""

    def __init__(self, is_busy: Callable[[], bool]):
        self._is_busy = is_busy
        self.window: TourWindow | None = None

    def open(self) -> None:
        """Show it from the first page, or raise the one already open."""
        if self.window is None or not self.window.isVisible():
            from snipux.tour import TourWindow, tour_pages
            from snipux.webui import dress

            self.window = TourWindow(tour_pages(bound_shortcuts()))
            dress(self.window, "walk", window_has_the_keys=True)
            self.window.closed.connect(self._forget)
        present(self.window)

    def _forget(self) -> None:
        from snipux.webui import undress

        undress(self.window)
        self.window = None
        release_closed()

    def open_after_first_launch(self) -> None:
        QTimer.singleShot(_FIRST_LAUNCH_MS, self._open_when_free)

    def _open_when_free(self) -> None:
        # Over a snip it would be in the picture, and take its keys.
        if self._is_busy():
            QTimer.singleShot(_BUSY_RETRY_MS, self._open_when_free)
            return
        self.open()
