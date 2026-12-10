"""What is done to something copied or saved before."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QImage

from snipux import history, output, setup_desktop
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.pins import Pins
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.saves import RecentSaves
from snipux.history import Action, Entry
from snipux.i18n import tr

# How much of the screen a pin may take, of what was not cut from it just now.
_PIN_SHARE = 0.6


class EntryActions:
    """Each answers whether it is done with the overlay, which then goes."""

    def __init__(
        self,
        copies: RecentCopies,
        saves: RecentSaves,
        editors: EditorWindows,
        pins: Pins,
        notices: Notices,
    ):
        self._copies = copies
        self._saves = saves
        self._editors = editors
        self._pins = pins
        self._notices = notices
        self._doing = {
            Action.COPY: self._copy,
            Action.EDIT: self._edit,
            Action.PIN: self._pin,
            Action.SAVE: self._save,
            Action.FOLDER: self._show_in_folder,
            Action.DELETE: self._delete,
        }

    def do(self, action: Action, entry: Entry) -> bool:
        path = _file(entry)
        if action is not Action.DELETE and path is not None:
            if not self._copies.still_there(path):
                self._saves.changed.emit()
                return False
        return self._doing[action](entry)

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

    def _copy(self, entry: Entry) -> bool:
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
                output.copy_image_to_clipboard(image)
        self._notices.confirm(tr("Copied to clipboard"))
        return True

    def _edit(self, entry: Entry) -> bool:
        path = _file(entry)
        if path is not None:
            self._editors.open_path(path)
        else:
            self._editors.open_picture(entry.value)
        return True

    def _pin(self, entry: Entry) -> bool:
        image = history.picture_of(entry)
        if image is not None:
            self._pins.show(image, _pin_rect(image))
        return True

    def _save(self, entry: Entry) -> bool:
        """The picture is on its way to its file when this answers: the overlay
        shows it once it is there."""
        try:
            output.save_image_later(
                entry.value, setup_desktop.load_save_folder(), on_written=self._on_written
            )
        except OSError as problem:
            self._notices.warn(tr("Could not save: {problem}", problem=problem))
        return False

    def _on_written(self, path: Path, error: OSError | None) -> None:
        if error is not None:
            self._notices.warn(tr("Could not save: {problem}", problem=error))
            return
        self._saves.add(path)
        self._notices.confirm(tr("Saved to {file}", file=f"{path.parent.name}/{path.name}"))

    def _show_in_folder(self, entry: Entry) -> bool:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(_file(entry).parent)))
        return True

    def _delete(self, entry: Entry) -> bool:
        """A copy is only taken off the list: what it refers to is not its."""
        if isinstance(entry, Path):
            self._saves.throw_away(entry)
        else:
            output.forget_copy(entry)
        return False


def _file(entry: Entry) -> Path | None:
    if isinstance(entry, Path):
        return entry
    return entry.value if entry.kind == "file" else None


def _pin_rect(image: QImage) -> QRect:
    """In the middle of the screen in use, at its own size if that leaves
    room. Logical, virtual-desktop coordinates."""
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry()
    size = (image.size().toSizeF() / screen.devicePixelRatio()).toSize()
    most: QSize = area.size() * _PIN_SHARE
    if size.width() > most.width() or size.height() > most.height():
        size = size.scaled(most, Qt.AspectRatioMode.KeepAspectRatio)
    rect = QRect(area.topLeft(), size)
    rect.moveCenter(area.center())
    return rect
