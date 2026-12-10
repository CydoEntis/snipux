"""What is done to something copied or saved before."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Callable, NamedTuple

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage

from snipux import history, output, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.pins import Pins
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.deleting import PendingDeletes
from snipux.app.recents.floating import float_on_screen
from snipux.app.recents.pinned import PinnedCaptures
from snipux.app.recents.removing import remove
from snipux.app.recents.saves import RecentSaves
from snipux.history import Action, Entry
from snipux.i18n import tr


class Done(NamedTuple):
    """What Recents does once something has been asked of an entry."""

    close: bool = False
    said: str = ""              # for its toast
    undoable: bool = False
    select: Entry | None = None


class EntryActions(QObject):
    # Something to say that was not known at once, like where a save landed.
    said = Signal(str)

    def __init__(
        self,
        copies: RecentCopies,
        saves: RecentSaves,
        editors: EditorWindows,
        pins: Pins,
        notices: Notices,
    ):
        super().__init__()
        self._copies = copies
        self._saves = saves
        self._editors = editors
        self._pins = pins
        self._notices = notices
        self.pinned = PinnedCaptures(saves)
        self.deletes = PendingDeletes(partial(remove, saves=saves, pinned=self.pinned))
        self._doing: dict[Action, Callable[[Entry], Done]] = {
            Action.COPY: self._copy,
            Action.EDIT: self._edit,
            Action.PIN: self._pin,
            Action.FLOAT: self._float,
            Action.SAVE: self._save,
            Action.FOLDER: self._show_in_folder,
            Action.DELETE: self._delete,
        }

    def do(self, action: Action, entry: Entry) -> Done:
        path = history.file_of(entry)
        if action is not Action.DELETE and path is not None:
            if not self._copies.still_there(path):
                self._saves.changed.emit()
                return Done()
        return self._doing[action](entry)

    def undo(self) -> Done:
        entry = self.deletes.undo()
        return Done() if entry is None else Done(said=tr("Restored"), select=entry)

    def do_joined(self, action: Action, picture: QImage) -> None:
        """What was made of several."""
        if action is Action.EDIT:
            self._editors.open_picture(picture)
        else:
            self._copy_made(picture)

    def do_compared(self, action: Action, picture: QImage) -> None:
        """What comparing two made. It is in no file and was never copied,
        so the editor asks before closing it."""
        if action is Action.EDIT:
            self._editors.open_unsaved(picture)
        else:
            self._copy_made(picture)

    def _copy_made(self, picture: QImage) -> None:
        output.copy_image_to_clipboard(picture)
        self._notices.confirm(tr("Copied to clipboard"))

    def _copy(self, entry: Entry) -> Done:
        """A copy goes back as it was; a saved file as its picture, or as the
        file itself for a recording -- the same two shapes a fresh one would
        have had."""
        if not isinstance(entry, Path):
            output.recopy(entry)
        else:
            image = history.picture_of(entry)
            if image is None:
                output.copy_file_to_clipboard(entry)
            else:
                output.copy_image_to_clipboard(image, saved_as=entry)
        return Done(said=tr("Copied again"))

    def _edit(self, entry: Entry) -> Done:
        path = history.file_of(entry)
        # A pinned recording is snipux's own copy, and is not edited in place.
        if path is not None:
            self._editors.open_path(path)
        else:
            self._editors.open_picture(entry.value)
        # Out of the way: it is on top of everything, the editor included.
        return Done(close=True)

    def _pin(self, entry: Entry) -> Done:
        was_pinned = self.pinned.is_pinned(entry)
        try:
            now = self.pinned.unpin(entry) if was_pinned else self.pinned.pin(entry)
        except OSError as problem:
            self._notices.warn(
                tr("Could not unpin: {problem}", problem=problem) if was_pinned
                else tr("Could not pin: {problem}", problem=problem)
            )
            return Done()
        said = tr("Unpinned") if was_pinned else tr("Pinned — kept until you unpin it")
        return Done(said=said, select=now)

    def _float(self, entry: Entry) -> Done:
        float_on_screen(entry, self._pins)
        return Done(close=True)

    def _save(self, entry: Entry) -> Done:
        """The picture is on its way to its file when this answers; `said`
        follows once it is there."""
        path = history.file_of(entry)
        if path is not None:
            return Done(said=_saved_to(path.parent))
        try:
            output.save_image_later(
                entry.value, setup_desktop.load_save_folder(),
                on_written=partial(self._on_written, entry),
            )
        except OSError as problem:
            self._notices.warn(tr("Could not save: {problem}", problem=problem))
        return Done()

    def _on_written(
        self, entry: output.CopiedItem, path: Path, error: OSError | None
    ) -> None:
        if error is not None:
            self._notices.warn(tr("Could not save: {problem}", problem=error))
            return
        # The copy and the file are one capture from here on.
        if entry.pin_id:
            self.pinned.saved(entry, path)
        else:
            output.describe_copy(entry, saved_as=path)
        self._saves.describe(path, window=entry.window)
        self._saves.add(path)
        self.said.emit(_saved_to(path.parent))

    def _show_in_folder(self, entry: Entry) -> Done:
        folder = history.file_of(entry).parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        return Done(close=True)

    def _delete(self, entry: Entry) -> Done:
        self.deletes.add(entry)
        return Done(said=tr("Deleted"), undoable=True)


def _saved_to(folder: Path) -> str:
    return tr("Saved to {folder}", folder=output.display_path(folder))
