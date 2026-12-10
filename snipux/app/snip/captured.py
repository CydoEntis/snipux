"""What happens to a snip once it has been taken."""

from __future__ import annotations

from pathlib import Path

from snipux import history, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.app.snip.shutter import Shutter
from snipux.i18n import tr


class CapturedSnips:
    """Confirms a snip, or opens it in the editor."""

    def __init__(
        self,
        overlay: OpenOverlay,
        saves: RecentSaves,
        editors: EditorWindows,
        notices: Notices,
    ):
        self._overlay = overlay
        self._saves = saves
        self._editors = editors
        self._notices = notices
        self._shutter = Shutter()

    def on_captured(
        self, image, path, *, outcome: str | None = None, save_error: str | None = None,
        copied: bool = False,
    ) -> None:
        """Open the review window for a finished snip, when it is turned on.

        Off unless asked for: the overlay already annotates in place, so a
        window after every capture is a change to the core flow rather than
        a default to inherit. A snip that could not be saved opens it
        whatever was asked for.

        `copied` says a saved snip went to the clipboard as well.

        `outcome` and `save_error` come with a save that was written after
        its overlay closed (`OverlayWindow._save_after_closing`): that
        overlay is no longer the open one to ask, and a newer snip's may
        be. Any other capture arrives while its overlay is still open, and
        the two are read from it.
        """
        self._shutter.play()
        # A still with nowhere else to reopen it from goes on the tray's
        # Recent list. `path` is None for a clipboard-only destination.
        if path is not None:
            # The picture is already in hand; without this the list's rebuild
            # reads it back out of the file it was just written to.
            history.remember_thumbnail(Path(path), image)
            self._saves.add(path)

        if outcome is None and self._overlay.window is not None:
            outcome, save_error = (
                self._overlay.window.outcome, self._overlay.window.save_error
            )
        opening_review = _wants_review(outcome)
        if save_error is not None:
            # Whatever was chosen. The write failed after the overlay closed,
            # and on Wayland a window that has closed can no longer put
            # anything on the clipboard -- so the copy made in the file's
            # place may not have landed, and a window holding the picture is
            # the one place it certainly is. It does not say that its save
            # failed, so the notice does.
            self._notices.say(tr(
                "Could not save: {problem}. The snip is open in the editor.",
                problem=save_error,
            ))
            opening_review = True

        if opening_review:
            self._review(image, path, unsaved=save_error is not None)
        else:
            self._confirm(path, image, copied)

    def open_unsaved(self, image) -> None:
        """Open a picture that is nowhere else, so closing it asks first."""
        self._review(image, None, unsaved=True)

    def _review(self, image, path: Path | None, *, unsaved: bool) -> None:
        from snipux.review import ReviewWindow

        # A copy of the image, not the overlay's own: the overlay is about
        # to close, and `rendered_image()` hands back a QImage backed by
        # buffers it owns.
        page = ReviewWindow(image.copy(), saved_path=path)
        if unsaved:
            page.mark_unsaved()
        self._editors.show_page(page)

    def _confirm(self, path: Path | None, image, copied: bool) -> None:
        """Say, through the tray, that a snip actually happened.

        The overlay has a toast of its own and the user never sees it:
        `copy()`/`save()` raise it and their callers immediately `close()`
        the window. Reported as wanting "a notification or something to let
        us know we copied".

        Only when nothing else is about to appear: a snip headed for the
        review window announces itself by opening one. The folder is named
        rather than the full path: it is the part that answers "where did
        that go", and a full path elides to uselessness in a balloon.
        """
        if path is None:
            self._notices.confirm(tr("Copied to clipboard"), image)
            return
        file = f"{path.parent.name}/{path.name}"
        said = (
            tr("Copied and saved to {file}", file=file) if copied
            else tr("Saved to {file}", file=file)
        )
        self._notices.confirm(said, image)


def _wants_review(outcome: str | None) -> bool:
    """The chooser is the authority: it is seeded from Settings when the
    overlay opens, so its value is either what Settings says or what the user
    changed it to for this snip. Settings is read fresh, so toggling it takes
    effect on the next snip instead of the next launch."""
    if outcome is not None:
        return outcome == "review"
    return setup_desktop.load_review_window()
