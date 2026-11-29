"""The review window: what a snip looks like once the overlay has closed.

`docs/design/handoff-windows.md` section 3 is the authority. 1020 x 700, the
same `Win` chrome as Settings, and a canvas that answers the two questions
the flow could not: **what did I capture**, and **where did it go**.

Annotate mode reveals *the overlay's own floating bar* over the image -- the
same widget, the same tools, the same `MarkStore` (`annotate.py`, which the
player has it from too). It is not a second editor and must not become one;
the only differences the design allows are that there is no capture-mode
chip (nothing left to capture) and the trailing action is `Done` rather than
Save (the footer already owns the
exports). The watermark slot goes with `Done`: the snip this window opens
was exported by the overlay, stamped already if the watermark was on, so its
exports stamp nothing more.

The one real divergence from the overlay is coordinates: marks live in
**image** space here, not screen space, because the image is the document.
`ImageCanvas` maps pointer positions through the current zoom, so drawing
stays correct at any magnification and an exported mark lands where it
looked.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFontMetrics,
    QImage,
    QImageReader,
    QImageWriter,
    QKeySequence,
    QPainter,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import output, setup_desktop
from .annotate import AnnotationTools, InkCanvas
from .design import tokens
from .marks import MarkStore, ToolStyles
from .winchrome import (
    AccentButton,
    Badge,
    EmptyState,
    SecondaryButton,
    WinWindow,
    ZoomBadge,
    _mono_font,
    _ui_font,
    open_filter,
)

IMAGE_FILTER = open_filter("Images", tokens.EDITOR_IMAGE_SUFFIXES)


class ImageCanvas(InkCanvas):
    """The radial workspace, the screenshot on it, and the ink over both.

    The screenshot is drawn with a border, a soft shadow and a faint outer
    ring, because the whole point of the redesign is that **the image has an
    edge** -- on the overlay the capture bleeds into the desktop behind it
    and the user cannot tell where it stops.

    Marks are stored in image coordinates and painted through the same
    transform the image is, so zooming moves ink and pixels together.
    """

    def __init__(
        self,
        image: QImage,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
    ):
        # First, for a resize can arrive before the rest is built.
        self._image = image
        self._zoom = 100
        super().__init__(store, parent, styles=styles)

    # -- geometry --------------------------------------------------------

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        low, high, _step = tokens.WinMetric.ZOOM_STEPS
        self._zoom = max(low, min(percent, high))
        self.update()

    def _scale(self) -> float:
        """Image pixels -> widget pixels.

        The zoom percentage applies on top of a fit-to-canvas scale, so 100%
        means "as large as this window can show it" rather than 1:1 -- a
        1377 x 936 snip in a 1020px window is otherwise clipped at every
        zoom level the design offers.
        """
        if self._image.isNull():
            return 1.0
        available_w = max(1, self.width() - 96)
        available_h = max(1, self.height() - 96)
        fit = min(available_w / self._image.width(), available_h / self._image.height(), 1.0)
        return fit * (self._zoom / 100)

    def image_rect(self) -> QRectF:
        """Where the screenshot sits in this widget, at the current zoom."""
        scale = self._scale()
        width = self._image.width() * scale
        height = self._image.height() * scale
        return QRectF(
            (self.width() - width) / 2, (self.height() - height) / 2, width, height
        )

    def document_rect(self) -> QRectF:
        return self.image_rect()

    def _document(self) -> QImage:
        return self._image

    # -- painting --------------------------------------------------------

    def paintEvent(self, event) -> None:
        metric = tokens.WinMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # Workspace: a radial, centred high and left of centre per the token.
        _kind, (cx, cy), radius, stops = tokens.Gradient.WORKSPACE
        gradient = QRadialGradient(
            self.width() * cx, self.height() * cy, self.width() * radius
        )
        for position, colour in stops:
            gradient.setColorAt(position, QColor(colour))
        painter.fillRect(self.rect(), gradient)

        rect = self.image_rect()
        if rect.isEmpty():
            painter.end()
            return

        # Shadow first, then the faint ring, then the image: the ring reads
        # as a halo around the edge rather than a second border only when it
        # sits under the 1px stroke.
        shadow = QColor(0, 0, 0, 90)
        for spread in range(18, 0, -3):
            shadow.setAlpha(max(4, 90 - spread * 4))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawRoundedRect(rect.adjusted(-spread, -spread + 4, spread, spread + 4), 6, 6)

        ring = QColor(255, 255, 255)
        ring.setAlphaF(0.02)
        painter.setBrush(ring)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(rect.adjusted(-metric.REVIEW_IMG_RING, -metric.REVIEW_IMG_RING,
                                       metric.REVIEW_IMG_RING, metric.REVIEW_IMG_RING))

        self.paint_document(painter)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
        painter.drawRect(rect)
        painter.end()

    def set_image(self, image: QImage, store: MarkStore) -> None:
        """Swap in a new document -- what a file dropped onto the review
        window does, in place of opening a second one.

        Every bit of state this canvas keeps about the old image resets
        with it, the zoom among it: a new image is fit to the canvas fresh,
        not left at whatever the last one was zoomed to.
        """
        self._drop_document()
        self._text_editor.setParent(None)
        self._text_editor.deleteLater()
        self._image = image
        self._zoom = 100
        self._tool = None
        self._adopt(store)
        self.update()


class ReviewWindow(AnnotationTools, WinWindow):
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
    otherEditorRequested = pyqtSignal(object)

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
        if image is None:
            # The canvas needs something to hold until a file arrives; it is
            # never on screen while this stands in.
            image = QImage(1, 1, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
        self._image = image
        self._saved_path = saved_path
        self._dirty = False
        self._store = MarkStore(self)

        if self._has_image:
            self.set_title(
                saved_path.name if saved_path is not None else "Unsaved snip"
            )
            self.set_detail(f"{image.width()} × {image.height()}")
        else:
            self.set_title("Image Editor")

        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        body.addWidget(self._pages)
        self._empty = EmptyState(
            "image",
            "Open an image to edit",
            "Mark up, blur or pixelate any screenshot, then copy it or save it.",
        )
        self._empty.openRequested.connect(self.choose_file)
        self._pages.addWidget(self._empty)

        self._canvas = ImageCanvas(image, self._store)
        self._canvas.marksChanged.connect(self._on_edited)
        self._pages.addWidget(self._canvas)

        self._dimension_badge = Badge(self._canvas)
        self._zoom_badge = ZoomBadge(self._canvas)
        self._zoom_badge.zoomChanged.connect(self._on_zoom_changed)
        self._refresh_badges()

        self._build_tools()
        self._store.changed.connect(self._on_edited)

        self._build_footer_contents()
        self._show_image_page(self._has_image)
        self._refresh_status()
        # A colleague's screenshot dropped onto this window opens it here,
        # the same as `snipux PATH` does over the socket -- see `open_path`.
        self.setAcceptDrops(True)

    # -- footer ----------------------------------------------------------

    def _build_footer_contents(self) -> None:
        stacked = QVBoxLayout()
        stacked.setSpacing(1)
        stacked.addStretch()
        self._status = QLabel()
        self._status.setFont(_ui_font(12, 500))
        stacked.addWidget(self._status)

        # Clickable, because users go looking for the file: the answer is in
        # the window and it is actionable.
        self._path_label = QPushButton()
        self._path_label.setFlat(True)
        self._path_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._path_label.setFont(_mono_font(11.5))
        self._path_label.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; text-align: left;"
            f" color: {tokens.Win.TEXT_MUTED}; padding: 0; }}"
            f"QPushButton:hover {{ color: {tokens.Win.TEXT_SECONDARY};"
            " text-decoration: underline; }"
        )
        self._path_label.clicked.connect(self.show_in_folder)
        # The text's own height: a push button's is twice that, which set
        # the two lines apart and the second against the window's edge.
        self._path_label.setFixedHeight(QFontMetrics(self._path_label.font()).height() + 2)
        # Cut to fit, so it is never what stops the window getting smaller.
        self._path_label.setMinimumWidth(1)
        stacked.addWidget(self._path_label)
        stacked.addStretch()
        self.footer_left.addLayout(stacked)

        self._open_button = SecondaryButton("Open…")
        self._open_button.setToolTip("Open another image in this window (Ctrl+O)")
        self._open_button.clicked.connect(self.choose_file)
        self.footer_right.addWidget(self._open_button)

        self._annotate_button = SecondaryButton("Edit")
        self._annotate_button.clicked.connect(self._toggle_annotating)
        self.footer_right.addWidget(self._annotate_button)

        self._folder_button = SecondaryButton("Show in Folder")
        self._folder_button.clicked.connect(self.show_in_folder)
        self._folder_button.setEnabled(self._saved_path is not None)
        self.footer_right.addWidget(self._folder_button)

        self._save_button = SecondaryButton("Save")
        self._save_button.clicked.connect(self.save)
        self.footer_right.addWidget(self._save_button)

        self._save_as_button = SecondaryButton("Save As…")
        self._save_as_button.clicked.connect(self.save_as)
        self.footer_right.addWidget(self._save_as_button)

        self._copy_button = AccentButton("Copy")
        self._copy_button.clicked.connect(self.copy)
        self.footer_right.addWidget(self._copy_button)

    @property
    def is_empty(self) -> bool:
        """Opened on its own, with no image loaded into it yet."""
        return not self._has_image

    def _show_image_page(self, has_image: bool) -> None:
        """The canvas and everything that acts on it, or the empty state
        with all of that greyed out -- there is nothing to copy or save
        until an image is open.
        """
        self._has_image = has_image
        self._pages.setCurrentWidget(self._canvas if has_image else self._empty)
        for button in (
            self._annotate_button,
            self._save_button,
            self._save_as_button,
            self._copy_button,
        ):
            button.setEnabled(has_image)
        self._folder_button.setEnabled(has_image and self._saved_path is not None)
        self._dimension_badge.setVisible(has_image)
        self._zoom_badge.setVisible(has_image)

    def _refresh_status(self) -> None:
        if not self._has_image:
            self._status.setText("No image open")
            self._status.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")
        elif self._dirty:
            self._status.setText("✎  Edited — not saved")
            self._status.setStyleSheet(f"color: {tokens.Win.WARN_FG};")
        elif self._saved_path is not None:
            self._status.setText("✓  Saved")
            self._status.setStyleSheet(f"color: {tokens.Win.OK_STRONG};")
        else:
            self._status.setText("Copied to the clipboard — not saved to disk.")
            self._status.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED};")
        self._elide_path()
        self._path_label.setEnabled(self._saved_path is not None)
        self.documentChanged.emit()

    def _elide_path(self) -> None:
        """Cut at the front: the end of a path is the filename."""
        full = self._display_path(self._saved_path) if self._has_image else ""
        self._path_label.setText(
            QFontMetrics(self._path_label.font()).elidedText(
                full, Qt.TextElideMode.ElideLeft, self.footer_text_width()
            )
        )
        self._path_label.setToolTip(full)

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

    def embed(self, parent: QWidget) -> None:
        super().embed(parent)
        # The host has the one Open….
        self._open_button.hide()

    def _on_edited(self) -> None:
        """Any change to the ink makes the window dirty -- the footer says
        so, and Copy or Save As is what clears it again.
        """
        self._dirty = True
        self._refresh_status()
        self._refresh_badges()

    # -- badges ----------------------------------------------------------

    def _refresh_badges(self) -> None:
        count = len(self._store)
        marks = "" if count == 0 else (
            "  ·  1 mark" if count == 1 else f"  ·  {count} marks"
        )
        self._dimension_badge.setText(
            f"{self._image.width()} × {self._image.height()}{marks}"
        )
        # The canvas is the authority on what the zoom clamped to, so the
        # badge follows it rather than the two keeping separate counts.
        self._zoom_badge.set_zoom(self._canvas.zoom)
        self._dimension_badge.adjustSize()
        self._place_overlays()

    def _on_zoom_changed(self, percent: int) -> None:
        self._canvas.set_zoom(percent)
        self._refresh_badges()

    def _place_overlays(self) -> None:
        inset_h, inset_v = tokens.WinMetric.REVIEW_BADGE_INSET
        self._dimension_badge.move(inset_h, inset_v)
        self._zoom_badge.move(
            self._canvas.width() - inset_h - self._zoom_badge.width(), inset_v
        )
        if hasattr(self, "_bar"):
            self._place_bar()

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Open) and not self._canvas.has_active_label():
            self.choose_file()
            return
        if not self._handle_tool_key(event):
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hide_menus()
        self._place_overlays()
        self._elide_path()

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

    # -- actions ---------------------------------------------------------

    def _copy_document(self) -> None:
        self.copy()

    @staticmethod
    def _display_path(path: Path | None) -> str:
        """`~`-relative where possible: most of a screenshot's path is the
        user's own home directory read back at them.

        Kept as a method because this window calls it in six places, but the
        rule itself now lives in `output.display_path` -- the player and the
        overlay show the same kind of path and each had grown their own
        copy of it.
        """
        return output.display_path(path)

    def copy(self) -> None:
        """Put the snip -- ink included -- on the clipboard, and clear the
        dirty state.

        Useful even for one copied on the way here: anything copied since
        has replaced it.
        """
        # `output.copy_image_to_clipboard`, not `QClipboard.setImage`
        # directly: that helper also settles the clipboard and hands the
        # image to `wl-copy`, which is what makes a copy outlive the process
        # on Wayland. Copying from here used to be the one Copy in the app
        # that vanished when Snipux quit.
        output.copy_image_to_clipboard(self._canvas.rendered_image())
        self._dirty = False
        self._refresh_status()
        self._show_toast("copy", "Copied to clipboard")

    def save(self) -> Path | None:
        """Write back to the file this snip already came from, in that
        file's own format -- what an opened image's `Save` does, as
        opposed to `Save As…`'s "pick somewhere new".

        Falls through to `save_as()` -- which always writes PNG -- when
        there is nowhere to write back to yet, or when the format at that
        path is one `QImageWriter` can only read: GIF, SVG, SVGZ, PDF and
        TGA, per `QImageWriter.supportedImageFormats()`, are never in the
        set this checks against. No format list of our own to drift out of
        step with Qt's.
        """
        if self._saved_path is None:
            return self.save_as()
        image_format = self._saved_path.suffix.lstrip(".").lower()
        writable = {bytes(f).decode() for f in QImageWriter.supportedImageFormats()}
        if image_format not in writable:
            return self.save_as()
        if not self._canvas.rendered_image().save(str(self._saved_path), image_format.upper()):
            self._status.setText(f"Could not write {self._display_path(self._saved_path)}")
            self._status.setStyleSheet(f"color: {tokens.Win.ERR_FG};")
            return None
        self._dirty = False
        self._refresh_status()
        self._show_toast("save", f"Saved to {self._display_path(self._saved_path)}")
        return self._saved_path

    def save_as(self, path: Path | str | None = None) -> Path | None:
        """Write the snip where the user picks. Returns the path, or None if
        cancelled.

        `path` is only ever passed by tests -- QFileDialog cannot be driven
        offscreen, and mocking Qt's own static method would test the mock.
        """
        if path is None:
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Save snip",
                str(self._suggested_path()),
                self._save_filters()
            )
            if not chosen:
                return None
            path = chosen
        path = Path(path)
        # An extension-less name typed into the dialog would be written as a
        # PNG that nothing opens by double-click.
        if path.suffix == "":
            path = path.with_suffix(".png")
        # The format is the one the name asks for. Always writing PNG put
        # PNG bytes in a file called .jpg, which the next Save then
        # rewrote as a real JPEG. A suffix Qt cannot write gets .png added
        # rather than a file that lies about what it is.
        image_format = path.suffix.lstrip(".").lower()
        writable = {bytes(f).decode() for f in QImageWriter.supportedImageFormats()}
        if image_format not in writable:
            path = path.with_name(path.name + ".png")
            image_format = "png"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not self._canvas.rendered_image().save(str(path), image_format.upper()):
            self._status.setText(f"Could not write {self._display_path(path)}")
            self._status.setStyleSheet(f"color: {tokens.Win.ERR_FG};")
            return None
        self._saved_path = path
        self._dirty = False
        self._folder_button.setEnabled(True)
        self.set_title(path.name)
        self._refresh_status()
        self._show_toast("save", f"Saved to {self._display_path(path)}")
        return path

    @staticmethod
    def _save_filters() -> str:
        """PNG, then whichever of JPEG and WebP this Qt build can write."""
        writable = {bytes(f).decode() for f in QImageWriter.supportedImageFormats()}
        filters = ["PNG image (*.png)"]
        if "jpg" in writable:
            filters.append("JPEG image (*.jpg *.jpeg)")
        if "webp" in writable:
            filters.append("WebP image (*.webp)")
        return ";;".join(filters)

    def _suggested_path(self) -> Path:
        # A `.png` `_saved_path` is always a real suggestion -- Save As
        # writes PNG, and an ordinary snip's own path already sits in the
        # snips folder. An opened image in some other format is not: its
        # own path is where Save just failed to write, in a format the
        # dialog's "PNG image" filter cannot save anyway, so the snips
        # folder is the suggestion that is actually still true.
        if self._saved_path is not None and self._saved_path.suffix.lower() == ".png":
            return self._saved_path
        return setup_desktop.load_save_folder() / "snip.png"

    def show_in_folder(self) -> None:
        """Open the containing directory in the file manager.

        The directory, not the file: opening a PNG launches an image viewer,
        which is not what "show in folder" means anywhere else.
        """
        if self._saved_path is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._saved_path.parent)))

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
            QMessageBox.warning(
                self, "Could not open image", f"{path.name}: {reader.errorString()}"
            )
            return
        self._set_annotating(False)
        self._image = image
        self._saved_path = path
        self._dirty = False
        self._store.setParent(None)
        self._store.deleteLater()
        self._store = MarkStore(self)
        self._store.changed.connect(self._on_edited)
        self._follow_store()
        self._canvas.set_image(image, self._store)
        self.set_title(path.name)
        self.set_detail(f"{image.width()} × {image.height()}")
        self._show_image_page(True)
        self._refresh_badges()
        self._refresh_status()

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
            self, "Open an image", str(folder), IMAGE_FILTER
        )
        if chosen:
            self.open_path(Path(chosen))

    def closeEvent(self, event) -> None:
        """Ask before closing takes unsaved ink with it. The close button
        and a second Esc both end here, and both used to drop every
        annotation without a word."""
        if self._dirty and not self._confirm_discard():
            event.ignore()
            return
        super().closeEvent(event)

    def _confirm_discard(self) -> bool:
        """The same "Discard changes?" prompt Settings' own Cancel shows
        over an edited-but-unsaved pane, asked here before a dropped file
        overwrites this window's unsaved ink.
        """
        answer = QMessageBox.question(
            self,
            "Discard changes?",
            "This snip has been edited but not saved. Discard the changes?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard
