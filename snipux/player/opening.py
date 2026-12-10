"""Another recording for the window: picked, or dropped on it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import setup_desktop
from ..annotate import FooterStatus
from ..design import tokens
from ..winchrome import EmptyState, open_filter
from .edit import Edit
from .exporting import Exporting
from ..i18n import tr

if TYPE_CHECKING:
    from .window import PlayerWindow

RECORDING_FILTER = open_filter(tr("Recordings"), tokens.EDITOR_RECORDING_SUFFIXES)

_DISCARD = QMessageBox.StandardButton.Discard


def is_recording(path: Path) -> bool:
    return path.suffix.lower() in tokens.EDITOR_RECORDING_SUFFIXES


class Opening(QObject):
    """Of `window`, its dialogs' parent, this takes whether it is embedded
    and the signals for a file that is not its own to open."""

    # A recording, and nothing in the way of loading it.
    accepted = Signal(object)

    def __init__(
        self,
        window: PlayerWindow,
        empty: EmptyState,
        edit: Edit,
        exporting: Exporting,
        status: FooterStatus,
    ):
        super().__init__(window)
        self._window = window
        self._empty = empty
        self._edit = edit
        self._exporting = exporting
        self._status = status

    def choose(self) -> None:
        if self._window.embedded:
            self._window.openFileRequested.emit()
            return
        current = self._edit.path
        folder = (
            current.parent if current is not None
            else setup_desktop.load_recording_folder()
        )
        chosen, _ = QFileDialog.getOpenFileName(
            self._window, tr("Open a recording"), str(folder), RECORDING_FILTER
        )
        if chosen:
            self.open(Path(chosen))

    def open(self, path: Path) -> None:
        """Not while an export is running: it is writing the current file's
        clip, and its finish would mark the wrong recording saved. And not
        over an unsaved trim without asking -- the trim lives nowhere but
        the window.
        """
        if self._exporting.busy:
            self._status.say(tr("Wait for the export to finish first"), ok=False)
        elif not path.is_file() or not is_recording(path):
            QMessageBox.warning(
                self._window,
                tr("Could not open recording"),
                tr(
                    "{name}: Snipux opens .mp4, .webm, .mkv and .mov recordings.",
                    name=path.name,
                ),
            )
        elif self._edit.saved or self.confirm_discard():
            self.accepted.emit(path)

    def confirm_discard(self) -> bool:
        """The "Discard changes?" prompt Settings and the image editor show
        before throwing away unsaved work, here for an unexported trim.
        """
        title, question = (
            (
                tr("Stop exporting?"),
                tr("This recording is still being exported. Stop, and discard the export?"),
            )
            if self._exporting.busy
            else (
                tr("Discard changes?"),
                tr("This recording has edits that have not been exported. Discard them?"),
            )
        )
        answer = QMessageBox.question(
            self._window, title, question,
            _DISCARD | QMessageBox.StandardButton.Cancel,
        )
        return answer == _DISCARD

    # -- dropped on it -------------------------------------------------------

    def drag_enter(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._empty.set_drag_active(True)

    def drag_leave(self) -> None:
        self._empty.set_drag_active(False)

    def drop(self, event) -> None:
        self._empty.set_drag_active(False)
        urls = [url for url in event.mimeData().urls() if url.isLocalFile()]
        if not urls:
            return
        event.acceptProposedAction()
        path = Path(urls[0].toLocalFile())
        other = self._window.otherEditorRequested
        if not is_recording(path) and self._window.receivers(other) > 0:
            other.emit(path)
            return
        self.open(path)
