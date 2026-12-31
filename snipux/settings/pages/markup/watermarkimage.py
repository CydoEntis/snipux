"""The image the watermark stamps. Snipux keeps its own copy of it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ....shapes import Watermark
from ....winchrome import asking, ui_font
from ... import kit
from ...kit import palette
from ...page import Page

_THUMB = (96, 64)
_PAD = 6


class WatermarkImage(QWidget):
    """`restyled` says there is a different image, or none."""

    restyled = Signal()

    def __init__(self, page: Page):
        super().__init__()
        self.page = page
        self.image = QImage()
        self.name = ""
        self.thumb = _thumb_label()
        self.choose_button = kit.Button(tr("Choose image…"), icon="image")
        self.choose_button.clicked.connect(lambda _on=False: self.choose())
        self.remove_button = kit.Button(tr("Remove"), icon="trash")
        self.remove_button.clicked.connect(lambda _on=False: self.remove())
        self.note = kit.description("")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.problem = kit.warning()
        self.problem.setTextFormat(Qt.TextFormat.PlainText)
        self._lay_out()
        self._refresh()

    def _lay_out(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.thumb)
        row.addWidget(self.choose_button)
        row.addWidget(self.remove_button)
        row.addStretch()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addLayout(row)
        column.addWidget(self.note)
        column.addWidget(self.problem)

    def mark(self) -> Watermark | None:
        if self.image.isNull():
            return None
        return Watermark(corner="br", opacity=100, image=self.image)

    def choose(self, path: Path | str | None = None) -> None:
        """Pick the image and keep a copy of it. `path` is only passed by
        tests: the file dialog cannot be driven offscreen."""
        path = path or self._ask_for_path()
        if not path:
            return
        path = Path(path)
        if QImage(str(path)).isNull():
            # Refused while the user is looking at it, rather than kept and
            # found out on the next snip as a greyed button.
            asking.warning(
                self.window(),
                tr("Not an image"),
                tr(
                    "Snipux cannot read {name} as an image. Choose a PNG, a "
                    "JPEG or another picture file.",
                    name=path.name,
                ),
            )
            return
        config_dir = self.page.config_dir
        self.page.apply(
            "watermark_image", lambda: setup_desktop.save_watermark_image(path, config_dir)
        )
        self._refresh()

    def remove(self) -> None:
        config_dir = self.page.config_dir
        self.page.apply(
            "watermark_image", lambda: setup_desktop.clear_watermark_image(config_dir)
        )
        self._refresh()

    def _ask_for_path(self) -> str:
        formats = {bytes(fmt).decode() for fmt in QImageReader.supportedImageFormats()}
        patterns = " ".join(sorted(f"*.{fmt}" for fmt in formats))
        chosen, _ = QFileDialog.getOpenFileName(
            self.window(),
            tr("Choose a watermark image"),
            str(Path.home()),
            tr("Images ({patterns})", patterns=patterns),
        )
        return chosen

    def _refresh(self) -> None:
        """Show the kept image -- or that there is none, or that the copy is
        gone, which only this page can explain."""
        name = setup_desktop.load_watermark_image_name(self.page.config_dir)
        path = setup_desktop.load_watermark_image(self.page.config_dir)
        self.name = name or ""
        self.image = QImage() if path is None else QImage(str(path))
        self.remove_button.setVisible(name is not None)
        self.thumb.setPixmap(QPixmap())
        problem = ""
        if name is None:
            self.thumb.setText(tr("No image"))
            note = tr("A logo or any picture, drawn as it is. PNG keeps its transparency.")
        elif self.image.isNull():
            self.thumb.setText(tr("Missing"))
            note, problem = "", _unreadable(name, missing=path is None)
        else:
            self.thumb.setPixmap(_thumbnail(self.image, self.devicePixelRatioF()))
            note = tr(
                "{name} · {width} × {height} px. Snipux keeps its own copy, "
                "so moving or deleting the original does not lose it.",
                name=name, width=self.image.width(), height=self.image.height(),
            )
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.restyled.emit()


def _unreadable(name: str, *, missing: bool) -> str:
    if missing:
        return tr(
            "{name} is no longer in Snipux's settings folder, so the watermark "
            "button stays grayed while Image is chosen. Choose the image again.",
            name=name,
        )
    return tr(
        "{name} can no longer be read, so the watermark button stays grayed "
        "while Image is chosen. Choose the image again.",
        name=name,
    )


def _thumb_label() -> QLabel:
    thumb = QLabel()
    thumb.setFixedSize(*_THUMB)
    thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
    thumb.setFont(ui_font(12, 400))
    thumb.setStyleSheet(
        f"QLabel {{ border: 1px dashed {palette.TOGGLE_OFF}; color: {palette.TEXT_2};"
        f" border-radius: {tokens.WinMetric.CONTROL_RADIUS}px; }}"
    )
    return thumb


def _thumbnail(image: QImage, ratio: float) -> QPixmap:
    room_w, room_h = ((side - 2 * _PAD) * ratio for side in _THUMB)
    # Shrunk to fit and never enlarged: a small logo shown blown up would
    # promise a sharper mark than it can make.
    if image.width() > room_w or image.height() > room_h:
        image = image.scaled(
            round(room_w), round(room_h),
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        )
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
