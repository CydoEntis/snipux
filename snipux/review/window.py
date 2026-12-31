"""The review window: what a snip looks like once the overlay has closed.

`docs/design/handoff-windows.md` section 3 is the authority. 1020 x 700, the
same `Win` chrome as Settings, and a canvas that answers the two questions
the flow could not: **what did I capture**, and **where did it go**.

At the foot of the image is the tool rail (`toolrail`,
docs/design/editor-v2.md), over the same `MarkStore` and canvas the overlay
and the player draw with. The snip this window opens was exported by the
overlay, stamped already if the watermark was on, so its exports stamp
nothing more.

The one real divergence from the overlay is coordinates: marks live in
**image** space here, not screen space, because the image is the document.
The canvas maps pointer positions through the current zoom, so drawing
stays correct at any magnification and an exported mark lands where it
looked.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QKeyCombination, Qt, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QImageReader,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import output, setup_desktop
from ..design import tokens
from ..marks import MarkStore
from ..winchrome import EmptyState, WinWindow, ZoomBadge, asking, open_filter
from . import saving
from .backdropping import Backdropping
from .canvas import ImageCanvas
from .footer import ReviewFooter
from .toolrail import EditorTools, editor_styles
from ..i18n import tr

IMAGE_FILTER = open_filter(tr("Images"), tokens.EDITOR_IMAGE_SUFFIXES)
# The zoom control's distance from the canvas's left and bottom edges.
_ZOOM_INSET = (14, 12)
_SAVE_AS = QKeyCombination(
    Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier, Qt.Key.Key_S
)


def _no_image() -> QImage:
    """For the canvas to hold until a file arrives: never on screen while it
    stands in."""
    image = QImage(1, 1, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    return image


class ReviewWindow(Backdropping, EditorTools, WinWindow):
    """The window a finished snip opens in.

    `saved_path` is where it already went, when it was saved rather than
    copied. Its absence is why `Show in Folder` starts disabled rather than
    hidden -- the window should not change shape depending on how the snip
    arrived.

    With no `image` it is the image editor opened on its own (`snipux
    --image-editor`): an empty state where the canvas goes, until Open…
    or a dropped file gives it something to show.
    """

    # A recording dropped on this window: the controller decides where it
    # goes. Unconnected (a window built on its own), the drop is refused
    # here as any other file this window cannot open.
    otherEditorRequested = Signal(object)

    def __init__(
        self,
        image: QImage | None = None,
        *,
        saved_path: Path | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(
            "Snipux",
            size=(tokens.WinMetric.REVIEW_W, tokens.WinMetric.REVIEW_H),
            parent=parent,
        )
        self._has_image = image is not None
        self._image = image if image is not None else _no_image()
        self._saved_path = saved_path
        self._is_written = False
        self._dirty = False
        self._store = MarkStore(self)
        self._build_body()
        self._name_document()
        self._build_tools()
        self._store.changed.connect(self._on_edited)
        self.crop_mode.changed.connect(self._on_edited)
        self._build_footer_contents()
        self._build_backing()
        self._show_image_page(self._has_image)
        self._refresh_status()
        # A colleague's screenshot dropped onto this window opens it here,
        # the same as `snipux PATH` does over the socket -- see `open_path`.
        self.setAcceptDrops(True)

    # -- construction ----------------------------------------------------

    def _name_document(self) -> None:
        if not self._has_image:
            self.set_title(tr("Image Editor"))
            return
        self.set_title(
            self._saved_path.name if self._saved_path is not None else tr("Unsaved snip")
        )
        self._show_size()

    def _show_size(self) -> None:
        size = self._canvas.finished_size
        self.set_detail(f"{size.width()} × {size.height()}")

    def _build_body(self) -> None:
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        body.addWidget(self._pages)
        self._empty = EmptyState(
            "image",
            tr("Open an image to edit"),
            tr("Mark up, blur or pixelate any screenshot, then copy it or save it."),
        )
        self._empty.openRequested.connect(self.choose_file)
        self._pages.addWidget(self._empty)

        self._canvas = ImageCanvas(self._image, self._store, styles=editor_styles)
        self._canvas.marksChanged.connect(self._on_edited)
        self._pages.addWidget(self._canvas)

        self._canvas.resized.connect(self._place_overlays)
        self._zoom_badge = ZoomBadge(self._canvas)
        self._zoom_badge.zoomChanged.connect(self._canvas.set_zoom)
        self._zoom_badge.fitRequested.connect(self._canvas.fit)
        self._canvas.zoomShown.connect(self._zoom_badge.show_zoom)

    def _build_footer_contents(self) -> None:
        self.footer_bar = footer = ReviewFooter(self)
        self.status = footer.status
        footer.status.pathClicked.connect(self.show_in_folder)
        footer.status.expired.connect(self._refresh_status)
        footer.status.folderChangeWanted.connect(self._choose_save_path)
        footer.open_button.clicked.connect(self.choose_file)
        footer.folder_action.triggered.connect(self.show_in_folder)
        footer.copy_path_action.triggered.connect(self.copy_path)
        footer.save_button.clicked.connect(self._save_document)
        footer.save_as_action.triggered.connect(self._choose_save_path)
        footer.copy_button.clicked.connect(self.copy)

    # -- what it holds ---------------------------------------------------

    @property
    def is_empty(self) -> bool:
        """Opened on its own, with no image loaded into it yet."""
        return not self._has_image

    @property
    def has_unsaved_work(self) -> bool:
        return self._dirty

    def mark_unsaved(self) -> None:
        """This picture is nowhere else -- its save failed -- so closing the
        window asks first, as it does for unsaved ink."""
        self._dirty = True
        self._refresh_status()

    def discard_unsaved_work(self) -> None:
        self._dirty = False

    @property
    def document_path(self) -> Path | None:
        """The file this window holds, or None for a snip never saved."""
        return self._saved_path

    def document_thumbnail(self) -> QImage | None:
        return self._image if self._has_image else None

    def follow_rename(self, path: Path) -> None:
        """The file this window holds is at `path` now."""
        self._saved_path = path
        self.set_title(path.name)
        self._refresh_status()

    def embed(self, parent: QWidget) -> None:
        super().embed(parent)
        # The host has the one Open….
        self.footer_bar.open_button.hide()

    # -- saying so -------------------------------------------------------

    def _show_image_page(self, has_image: bool) -> None:
        """The canvas and everything that acts on it, or the empty state
        with all of that greyed out -- there is nothing to copy or save
        until an image is open.
        """
        self._has_image = has_image
        self._pages.setCurrentWidget(self._canvas if has_image else self._empty)
        self._offer()
        self._zoom_badge.setVisible(has_image)
        self._set_annotating(has_image)

    def _offer(self) -> None:
        self.footer_bar.offer(
            self._has_image, has_file=self._has_image and self._saved_path is not None
        )

    def _refresh_status(self) -> None:
        status = self.status
        if not self._has_image:
            status.say_plainly(tr("No image open"))
        elif self._dirty:
            status.say(tr("Unsaved changes"), ok=False)
        elif self._saved_path is not None:
            status.say(tr("Saved"), ok=True)
        else:
            status.say_plainly(tr("Copied to the clipboard — not saved to disk."))
        if self._has_image:
            self._say_where()
        status.show_path(self._saved_path if self._has_image else None)
        self.documentChanged.emit()

    def _say_where(self) -> None:
        path, changed = self._saved_path, ""
        if self._dirty:
            changed = tr("Unsaved changes")
        elif path is None:
            changed = tr("Not saved yet")
        saving.say_where(self.status, path, changed, is_written=self._is_written)

    def _on_edited(self) -> None:
        """Any change to the ink or the crop makes the window dirty -- the
        footer says so, and Copy or Save is what clears it again.
        """
        self._dirty = True
        self._show_backdrop()
        self._show_size()
        self._refresh_status()

    def _place_overlays(self) -> None:
        self._zoom_badge.adjustSize()
        left, foot = _ZOOM_INSET
        self._zoom_badge.move(
            left, self._canvas.height() - foot - self._zoom_badge.height()
        )
        # A resize can arrive before what is placed has been built.
        if hasattr(self, "backing"):
            self.backing.place()
            self._place_bar()

    # -- actions ---------------------------------------------------------

    def _copy_document(self) -> None:
        if self._has_image:
            self.copy()

    def _save_document(self) -> None:
        if self._has_image:
            self.save()

    def copy(self) -> None:
        """Put the snip -- ink included -- on the clipboard, and clear the
        dirty state.

        Useful even for one copied on the way here: anything copied since
        has replaced it.
        """
        # `output.copy_image_to_clipboard`, not `QClipboard.setImage`
        # directly: that helper also settles the clipboard and hands the
        # image to `wl-copy`, which is what makes a copy outlive the process
        # on Wayland.
        self._settle()
        self.backing.remember()
        output.copy_image_to_clipboard(self._canvas.finished_image())
        self._dirty = False
        self._refresh_status()
        self._show_toast(
            "copy",
            tr("Copied picture and backdrop") if self.backing.is_on
            else tr("Copied to clipboard"),
        )

    def copy_path(self) -> None:
        if self._saved_path is None:
            return
        output.copy_text_to_clipboard(str(self._saved_path))
        self._show_toast("copy", tr("Copied the file's path"))

    def _settle(self) -> None:
        """Whatever is half done to the picture is part of it."""
        self._canvas.labels.commit()
        self.crop_mode.apply()

    def save(self) -> Path | None:
        """Write back to the file this snip already came from, in that
        file's own format -- what an opened image's `Save` does, as
        opposed to `Save As…`'s "pick somewhere new".

        Falls through to `save_as()` when there is nowhere to write back to yet, or when the format at that
        path is one Qt can only read.
        """
        path = self._saved_path
        if path is None or saving.image_format(path) not in saving.writable_formats():
            return self.save_as()
        return self._write(path)

    def _choose_save_path(self) -> None:
        # `clicked` carries a bool, which `save_as` would take for a path.
        self.save_as()

    def save_as(self, path: Path | str | None = None) -> Path | None:
        """Write the snip where the user picks. Returns the path, or None if
        cancelled.

        `path` is only ever passed by tests -- QFileDialog cannot be driven
        offscreen, and mocking Qt's own static method would test the mock.
        """
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("Save snip"),
                str(saving.suggested_path(self._saved_path)),
                saving.save_filters(),
            )
            if not path:
                return None
        path = saving.writable_path(Path(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        return self._write(path)

    def _write(self, path: Path) -> Path | None:
        self._settle()
        self.backing.remember()
        image = self._canvas.finished_image()
        if not saving.write(image, path):
            self.status.report(
                tr("Could not write {path}", path=output.display_path(path)), ok=False
            )
            return None
        self._saved_path = path
        self._is_written = True
        self._dirty = False
        self._offer()
        self.set_title(path.name)
        self._refresh_status()
        self.status.report(
            tr("Saved to {path}", path=output.display_path(path)), ok=True, file=path
        )
        return path

    def show_in_folder(self) -> None:
        """Open the containing directory in the file manager.

        The directory, not the file: opening a PNG launches an image viewer,
        which is not what "show in folder" means anywhere else.
        """
        if self._saved_path is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._saved_path.parent)))

    # -- opening another -------------------------------------------------

    def open_path(self, path: Path) -> None:
        """Load `path` into this window in place of what it currently
        shows -- a file dropped onto the window, rather than a second one
        opening next to it.

        Guarded by `_confirm_discard` exactly like Settings' Cancel guards
        discarding an edited settings pane: unsaved ink is not thrown away
        silently just because a new file landed on the window.
        """
        if self._dirty and not self._confirm_discard():
            return
        reader = QImageReader(str(path))
        image = reader.read()
        if image.isNull():
            asking.warning(
                self, tr("Could not open image"), f"{path.name}: {reader.errorString()}"
            )
            return
        self._put_tools_away()
        self.backing.forget()
        self._show_backdrop()
        self._image = image
        self._saved_path = path
        self._is_written = False
        self._dirty = False
        self._replace_store()
        self._canvas.set_image(image, self._store)
        self._has_image = True
        self._name_document()
        self._show_image_page(True)
        self._bar.select_tool(tokens.SELECT_TOOL)
        self._refresh_status()

    def _replace_store(self) -> None:
        self._store.setParent(None)
        self._store.deleteLater()
        self._store = MarkStore(self)
        self._store.changed.connect(self._on_edited)
        self._follow_store()

    def choose_file(self) -> None:
        """Open… and Ctrl+O: pick an image and load it into this window."""
        if self.embedded:
            self.openFileRequested.emit()
            return
        folder = (
            self._saved_path.parent
            if self._saved_path is not None
            else setup_desktop.load_save_folder()
        )
        chosen, _ = QFileDialog.getOpenFileName(
            self, tr("Open an image"), str(folder), IMAGE_FILTER
        )
        if chosen:
            self.open_path(Path(chosen))

    def _confirm_discard(self) -> bool:
        """The same "Discard changes?" prompt Settings' own Cancel shows
        over an edited-but-unsaved pane, asked here before a dropped file
        overwrites this window's unsaved ink.
        """
        answer = asking.question(
            self,
            tr("Discard changes?"),
            tr("This snip has been edited but not saved. Discard the changes?"),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    # -- events ----------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        typing = self._canvas.labels.is_active()
        if event.matches(QKeySequence.StandardKey.Open) and not typing:
            self.choose_file()
        elif event.keyCombination() == _SAVE_AS:
            self._choose_save_path()
        elif event.key() == Qt.Key.Key_Escape and not typing and self.backing.close():
            event.accept()
        elif not self._handle_tool_key(event):
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hide_menus()
        self._place_overlays()
        self.status.fit()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self._empty.set_drag_active(True)

    def dragLeaveEvent(self, event) -> None:
        self._empty.set_drag_active(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._empty.set_drag_active(False)
        urls = [url for url in event.mimeData().urls() if url.isLocalFile()]
        if not urls:
            return
        event.acceptProposedAction()
        # The first, where several land at once: one window opens one image,
        # the same as `snipux PATH` only ever names one.
        path = Path(urls[0].toLocalFile())
        if (
            path.suffix.lower() in tokens.EDITOR_RECORDING_SUFFIXES
            and self.receivers(self.otherEditorRequested) > 0
        ):
            self.otherEditorRequested.emit(path)
            return
        self.open_path(path)

    def closeEvent(self, event) -> None:
        """Ask before closing takes unsaved ink with it. The close button
        and a second Esc both end here, and both used to drop every
        annotation without a word."""
        if self._dirty and not self._confirm_discard():
            event.ignore()
            return
        super().closeEvent(event)
