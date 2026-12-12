"""Where a finished snip goes: the clipboard, a file, the editor, a pin.

Everything that ends the snip waits on Hide sensitive first
(`Hiding.holds`). The clipboard and file writes themselves are
`snipux.output`'s, looked up on the module at call time.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QImage

from snipux import output, setup_desktop
from snipux.i18n import tr
from snipux.overlay.part import OverlayPart
from snipux.shapes import render_selection


class Delivery(OverlayPart):
    def __init__(
        self,
        window,
        on_captured: Callable[[QImage, Path | None], None] | None,
        on_pin_requested: Callable[[QImage, QRect], None] | None,
    ):
        super().__init__(window)
        self.on_captured = on_captured
        self.on_pin_requested = on_pin_requested
        # Why the last save failed, or None. Read by app's notice.
        self.save_error: str | None = None
        # A save is being written after the window closed, and is reported
        # once it has landed.
        self.writing = False

    def finish_instantly(self) -> None:
        """The same ending the bar's buttons have, with no bar in front of it."""
        if setup_desktop.load_instant_saves():
            self.save_and_close()
        else:
            self.copy_and_close()

    def finish_from_enter(self) -> None:
        """Enter does what the green button does."""
        self.finish_as(self.window.destinations.primary())

    def finish_as(self, destination: str) -> None:
        """A key's ending: "Copy", "Save" or "Open" (Edit)."""
        self._finish_from_key(partial(self.window.destinations.run, destination))

    def copy_from_key(self) -> None:
        """Ctrl+C, whatever the green button does."""
        self._finish_from_key(self.copy_and_close)

    def _finish_from_key(self, finish: Callable[[], None]) -> None:
        """A window being hovered is taken first. Instant finishes the snip in
        that commit, and must not be followed by a second ending.
        """
        if self.window.picking.take_hovered_window() and self.window.outcome == "instant":
            return
        finish()

    def rendered_image(self) -> QImage:
        """The exported image: the marks flattened onto the selection's crop of the
        frozen frame, translated to its origin once, and the watermark over them.
        """
        window = self.window
        if window.selection.rect is None:
            raise ValueError("no selection to export")
        # A label still being typed is on screen, so it belongs in the
        # picture. The bar's buttons take no focus, so clicking Copy never
        # ended the edit: the snip left without the label, or without the
        # whole callout, and the mark was added to an overlay already
        # closing.
        window.ink.text_editor.commit()
        return render_selection(
            window.desk.frame,
            window.ink.marks,
            QRectF(window.selection.rect),
            watermark=window.watermark.mark(),
            outline=window.selection.outline,
        )

    def copy(self) -> None:
        """Put the snip on the clipboard, with the marks present right now."""
        image = self.rendered_image()
        output.copy_image_to_clipboard(image)
        self.window.notices.say("copy", tr("Copied to clipboard"))
        self._report(image, None)

    def save(self) -> Path | None:
        """Write the snip into the save folder. The path written, or None if
        the write failed.

        A full disk, a read-only folder, or Windows' Controlled Folder
        Access: the snip itself is still good, so it goes to the clipboard
        and is reported with no path. `save_error` is how the app's notice
        tells that from an ordinary copy.
        """
        directory = setup_desktop.load_save_folder()
        image = self.rendered_image()
        try:
            path = output.save_image(image, directory)
        except OSError as exc:
            output.copy_image_to_clipboard(image)
            self.save_error = str(exc)
            self.window.notices.say("save", tr("Could not save: {reason}", reason=exc))
            self._report(image, None)
            return None
        self.window.notices.say(
            "save", tr("Saved to {folder}", folder=output.display_path(directory))
        )
        self._report(image, path)
        return path

    def _report(self, image: QImage, path: Path | None) -> None:
        """Tell the caller a snip happened, and what came of it. Not the same as
        the window closing, which a cancelled snip does too.
        """
        self.window.last_region.remember()
        if self.on_captured is not None:
            self.on_captured(image, path)

    def copy_and_close(self) -> None:
        if self.window.hiding.holds(self.copy_and_close):
            return
        self.copy()
        self.window.close()

    def save_and_close(self) -> None:
        if self.window.hiding.holds(self.save_and_close):
            return
        self._save_after_closing()

    def _save_after_closing(self) -> None:
        """Save as `save` does, but take the window off the screen before the file
        is written: encoding the PNG takes 130-190 ms for a 4K selection, and the
        frozen frame sat there for all of it after the user had let go.

        The caller is told only once the write has landed: the Recent list, the
        editor and the "Saved to" notice all take the path as a file that exists.
        So `outcome` and `save_error` go with it -- by then the caller can no
        longer ask a window that has gone.
        """
        window = self.window
        directory = setup_desktop.load_save_folder()
        # A copy this window has no part in: the worker thread encodes it
        # and the report carries it, both after this window has closed.
        image = self.rendered_image().copy()
        # Opening the editor is not finishing, so it copies nothing.
        copies = window.outcome != "review" and setup_desktop.load_copy_on_save()
        report = _report_written(image, self.on_captured, window.outcome, copies)
        window.last_region.remember()
        try:
            path = output.save_image_later(image, directory, on_written=report)
        except OSError as exc:
            # The folder itself could not be made, so nothing was started.
            self.save_error = str(exc)
            report(None, exc)
        else:
            self.writing = True
            # Before the window closes: Wayland takes a copy only from the
            # window that has the keyboard.
            if copies:
                output.copy_image_to_clipboard(image, saved_as=path)
        window.close()

    def open_and_close(self) -> None:
        """Save, then have `app` open the editor, which it does for an `outcome`
        of review: the same as having chosen Open in the chooser. Saved rather
        than copied, because that window edits a file.
        """
        if self.window.hiding.holds(self.open_and_close):
            return
        self.window.chooser.set_after("review")
        self._save_after_closing()

    def pin_and_close(self) -> None:
        """Hand the picture and its absolute rect to `app`, which builds the
        pin. The last region is kept, but it is no capture: reporting one would
        open whatever `outcome` says as well.
        """
        window = self.window
        if window.hiding.holds(self.pin_and_close):
            return
        image = self.rendered_image()
        rect = window.desk.to_absolute_rect(QRectF(window.selection.rect)).toRect()
        window.last_region.remember()
        if self.on_pin_requested is not None:
            self.on_pin_requested(image, rect)
        window.close()


def _report_written(
    image: QImage, on_captured: Callable | None, outcome: str, copied: bool
) -> Callable[[Path | None, OSError | None], None]:
    """What a later write calls. It holds nothing of the window, which has
    closed by then."""

    def report(path: Path | None, error: OSError | None) -> None:
        if error is not None:
            output.copy_image_to_clipboard(image)
        if on_captured is not None:
            on_captured(
                image,
                None if error is not None else path,
                outcome=outcome,
                save_error=None if error is None else str(error),
                **({"copied": True} if copied and error is None else {}),
            )

    return report
