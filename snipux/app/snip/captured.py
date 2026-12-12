"""What happens to a snip once it has been taken."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF

from snipux import history, output, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.app.snip.announcement import SnipAnnouncement
from snipux.app.snip.asked import AskedSnips
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.app.snip.shutter import Shutter
from snipux.i18n import tr
from snipux.resultcard import ResultCards

if TYPE_CHECKING:
    from snipux.overlay import OverlayWindow


class CapturedSnips:
    """Confirms a snip, or opens it in the editor."""

    def __init__(
        self,
        overlay: OpenOverlay,
        saves: RecentSaves,
        editors: EditorWindows,
        notices: Notices,
        cards: ResultCards | None = None,
    ):
        self._overlay = overlay
        self._saves = saves
        self._editors = editors
        self._notices = notices
        self._cards = cards
        self._shutter = Shutter()
        self._announcement = SnipAnnouncement(saves, editors, notices, cards)
        self.asked = AskedSnips(saves)
        # Where the last snip was taken from (logical, virtual-desktop), for
        # its card to go on that monitor.
        self._taken_from: QRectF | None = None
        # The window it was of, as Recents will name it.
        self._window_name = ""

    def note_where(self, overlay: OverlayWindow | None) -> None:
        """Asked while `overlay` can still say what was selected: a save is
        reported after it has closed."""
        if overlay is None or overlay.selection.rect is None:
            return
        self._taken_from = overlay.desk.to_absolute_rect(QRectF(overlay.selection.rect))
        self._window_name = overlay.picking.window_name()

    def note_recording(self, overlay: OverlayWindow | None) -> None:
        """A recording has been asked for: what it is of, for when it lands."""
        self.note_where(overlay)
        self._saves.recording_window = self._window_name

    def make_way(self) -> None:
        """Something is about to read the screen: no card may be in it."""
        if self._cards is not None:
            self._cards.tuck()

    def on_captured(
        self, image, path, *, outcome: str | None = None, save_error: str | None = None,
        copied: bool = False,
    ) -> None:
        """Confirm a finished snip, or open it in Edit where that is turned on.

        Off unless asked for: the overlay already annotates in place, so a
        window after every capture is not a default to inherit. A snip that
        could not be saved opens it whatever was asked for.

        `copied` says a saved snip went to the clipboard as well.

        `outcome` and `save_error` come with a save that was written after
        its overlay closed (`OverlayWindow._save_after_closing`): that
        overlay is no longer the open one to ask, and a newer snip's may
        be. Any other capture arrives while its overlay is still open, and
        the two are read from it.
        """
        self._shutter.play()
        if outcome is None and self._overlay.window is not None:
            self.note_where(self._overlay.window)
            outcome, save_error = (
                self._overlay.window.outcome, self._overlay.window.save_error
            )
        self._list_in_recents(image, path)
        self.asked.taken(image, path)

        opening_review = _wants_review(outcome)
        if save_error is not None:
            # Whatever was chosen. The write failed after the overlay closed,
            # and on Wayland a window that has closed can no longer put
            # anything on the clipboard -- so the copy made in the file's
            # place may not have landed, and a window holding the picture is
            # the one place it certainly is. It does not say that its save
            # failed, so the notice does.
            self._notices.say(tr(
                "Could not save: {problem}. The snip is open in Edit.",
                problem=save_error,
            ))
            opening_review = True

        if opening_review:
            self._open_in_edit(image, path, failed=save_error is not None)
        else:
            self._announcement.show(
                image, path, copied, self._taken_from, self._window_name
            )

    def _list_in_recents(self, image, path: Path | None) -> None:
        """A saved snip goes on the recent list; either way Recents is told
        which window it was of. `path` is None for a clipboard-only one."""
        if path is not None:
            # The picture is already in hand; without this the list's rebuild
            # reads it back out of the file it was just written to.
            history.remember_thumbnail(Path(path), image)
            self._saves.add(path)
        if not self._window_name:
            return
        if path is not None:
            self._saves.describe(Path(path), window=self._window_name)
            return
        newest = output.copy_history()[:1]
        if newest and newest[0].kind == "image":
            output.describe_copy(newest[0], window=self._window_name)

    def _open_in_edit(self, image, path: Path | None, *, failed: bool) -> None:
        self._review(image, path, unsaved=failed)
        # A save that failed has had its notice.
        if not failed:
            self._announcement.show_opened(image, self._taken_from)

    def open_unsaved(self, image) -> None:
        """Open a picture that is nowhere else, so closing it asks first."""
        self.asked.taken(image, None)
        self._review(image, None, unsaved=True)

    def _review(self, image, path: Path | None, *, unsaved: bool) -> None:
        from snipux.review import ReviewWindow

        # A copy of the image, not the overlay's own: the overlay is about
        # to close, and `rendered_image()` hands back a QImage backed by
        # buffers it owns.
        page = ReviewWindow(image.copy(), saved_path=path)
        page.start_as_capture()
        if unsaved:
            page.mark_unsaved()
        self._editors.show_page(page)


def _wants_review(outcome: str | None) -> bool:
    """The chooser is the authority: it is seeded from Settings when the
    overlay opens, so its value is either what Settings says or what the user
    changed it to for this snip. Settings is read fresh, so toggling it takes
    effect on the next snip instead of the next launch."""
    if outcome is not None:
        return outcome == "review"
    return setup_desktop.load_review_window()
