"""The image the watermark stamps."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, ui_font
from .text import note_label


class WatermarkImage(QObject):
    """The image, and choosing or removing it.

    Nothing is written before `save`: choosing one only shows it, and saving
    is what copies it in. `row` and `note` are for the page to place.
    """

    edited = Signal()
    # An image was picked, which is choosing to stamp one.
    chosen = Signal()

    def __init__(self, config_dir: Path | None, parent: QObject):
        super().__init__(parent)
        self._config_dir = config_dir
        # A file chosen on this visit, copied in by Save; or, once the kept
        # image is removed, the removal Save will make.
        self._source: Path | None = None
        self._removed = False
        self.thumb = _thumb_label()
        self.remove_button = SecondaryButton(tr("Remove"))
        self.remove_button.clicked.connect(lambda _checked=False: self.remove())
        self.row = self._build_row()
        self.note = note_label("", tokens.Win.TEXT_NOTE)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self._refresh()

    def _build_row(self) -> QWidget:
        metric = tokens.WinMetric
        choose = SecondaryButton(tr("Choose…"))
        choose.setAccessibleName(tr("Choose the watermark image"))
        choose.clicked.connect(lambda _checked=False: self.choose())
        buttons = QVBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(metric.ENTRY_ROW_GAP)
        buttons.addWidget(choose)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(metric.ENTRY_GAP)
        row.addWidget(self.thumb)
        row.addLayout(buttons)
        row.addStretch()
        return widget

    def choose(self, path: Path | str | None = None) -> None:
        """Pick the image. `path` is only ever passed by tests: QFileDialog
        cannot be driven offscreen, the reason `ReviewWindow.save_as` takes
        one too.
        """
        path = path or self._ask_for_path()
        if not path:
            return
        path = Path(path)
        if QImage(str(path)).isNull():
            # Refused here, while the user is looking at it, rather than
            # saved and found out on the next snip as a greyed button.
            QMessageBox.warning(
                self.row.window(),
                tr("Not an image"),
                tr(
                    "Snipux cannot read {name} as an image. Choose a PNG, a "
                    "JPEG or another picture file.",
                    name=path.name,
                ),
            )
            return
        self._source = path
        self._removed = False
        self.chosen.emit()
        self._refresh()
        self.edited.emit()

    def _ask_for_path(self) -> str:
        formats = {bytes(fmt).decode() for fmt in QImageReader.supportedImageFormats()}
        patterns = " ".join(sorted(f"*.{fmt}" for fmt in formats))
        chosen, _ = QFileDialog.getOpenFileName(
            self.row.window(),
            tr("Choose a watermark image"),
            str(Path.home()),
            tr("Images ({patterns})", patterns=patterns),
        )
        return chosen

    def remove(self) -> None:
        self._source = None
        self._removed = True
        self._refresh()
        self.edited.emit()

    def save(self) -> bool:
        """Copy in the one chosen, or delete the one removed. False when it
        could not be, and then it is still there to save again."""
        if self._source is not None:
            if not setup_desktop.save_watermark_image(self._source, self._config_dir):
                return False
            self._source = None
        elif self._removed:
            if not setup_desktop.clear_watermark_image(self._config_dir):
                return False
            self._removed = False
        return True

    def _current(self) -> tuple[str | None, QImage, bool]:
        """The image the page would save: the one chosen on this visit, else
        the kept copy. Its name, if there is one; what could be read of it;
        and whether the kept copy is gone.
        """
        if self._source is not None:
            return self._source.name, QImage(str(self._source)), False
        if self._removed:
            return None, QImage(), False
        name = setup_desktop.load_watermark_image_name(self._config_dir)
        path = setup_desktop.load_watermark_image(self._config_dir)
        image = QImage() if path is None else QImage(str(path))
        return name, image, name is not None and path is None

    def _refresh(self) -> None:
        """Show that image -- or say there is none, or that the kept copy is
        gone, which is the one case the overlay greys its button for that
        only this page can explain.
        """
        name, image, missing = self._current()
        self.remove_button.setEnabled(name is not None)
        self.thumb.setPixmap(QPixmap())
        if name is None:
            self.thumb.setText(tr("No image"))
            self._say(tr("No image chosen yet. Pick a logo, or any picture."))
        elif image.isNull():
            self.thumb.setText(tr("Missing"))
            self._say(_unreadable(name, missing), tokens.Win.ERR_FG)
        else:
            self.thumb.setText("")
            self.thumb.setPixmap(_thumbnail(image, self.thumb.window().devicePixelRatioF()))
            self._say(
                tr(
                    "{name} · {width} × {height} px. Snipux keeps its own copy, "
                    "so moving or deleting the original does not lose it.",
                    name=name, width=image.width(), height=image.height(),
                )
            )

    def _say(self, note: str, colour: str = tokens.Win.TEXT_NOTE) -> None:
        self.note.setText(note)
        self.note.setStyleSheet(f"color: {colour};")


def _unreadable(name: str, missing: bool) -> str:
    if missing:
        return tr(
            "{name} is no longer in Snipux's settings folder, so the watermark "
            "button stays greyed while Image is chosen. Choose the image again.",
            name=name,
        )
    return tr(
        "{name} can no longer be read, so the watermark button stays greyed "
        "while Image is chosen. Choose the image again.",
        name=name,
    )


def _thumb_label() -> QLabel:
    win, mark = tokens.Win, tokens.WatermarkMetric
    thumb = QLabel()
    thumb.setFixedSize(mark.THUMB_W, mark.THUMB_H)
    thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
    thumb.setFont(ui_font(11.5, 400))
    thumb.setStyleSheet(
        f"QLabel {{ background: {win.FIELD_BG}; border: 1px solid {win.FIELD_BORDER};"
        f" border-radius: {tokens.WinMetric.CONTROL_RADIUS}px; color: {win.TEXT_FAINT}; }}"
    )
    return thumb


def _thumbnail(image: QImage, ratio: float) -> QPixmap:
    mark = tokens.WatermarkMetric
    room_w = (mark.THUMB_W - 2 * mark.THUMB_PAD) * ratio
    room_h = (mark.THUMB_H - 2 * mark.THUMB_PAD) * ratio
    # Shrunk to fit and never enlarged: a small logo shown blown up
    # would promise a sharper mark than it can make.
    if image.width() > room_w or image.height() > room_h:
        image = image.scaled(
            round(room_w),
            round(room_h),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
