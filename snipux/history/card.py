"""One entry in the panel."""

from __future__ import annotations

import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QImage, QKeyEvent, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import output
from ..design import tokens
from ..winchrome import _mono_font, _ui_font
from .metrics import CARD_PAD, PREVIEW_MAX_H, PREVIEW_W, TEXT_PREVIEW_LINES
from .thumbnails import saved_thumbnail

_ACTIVATING_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)


def when(moment: datetime.datetime) -> str:
    if moment.date() == datetime.date.today():
        return moment.strftime("%H:%M")
    return moment.strftime("%b %d, %H:%M")


class Card(QFrame):
    """A preview, a caption, and (for saved files) Open. `entry` is what it
    is of."""

    clicked = pyqtSignal()
    open_clicked = pyqtSignal()

    def __init__(
        self,
        entry: output.CopiedItem | Path,
        caption: str,
        *,
        image: QImage | None = None,
        text: str | None = None,
        placeholder: str | None = None,
        can_open: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.entry = entry
        self.setAccessibleName(". ".join(filter(None, (text or placeholder, caption))))
        self._behave_as_a_button()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(CARD_PAD, CARD_PAD, CARD_PAD, CARD_PAD)
        layout.setSpacing(6)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if image is not None:
            self._preview_image(image)
        elif text is not None:
            self._preview_text(text)
        else:
            self._preview_name(placeholder or "")
        layout.addWidget(self.preview)
        layout.addLayout(self._build_caption_row(caption, can_open))

    def _behave_as_a_button(self) -> None:
        win = tokens.Win
        self.setObjectName("card")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleDescription("Copies it again")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to copy")
        self.setStyleSheet(
            f"QFrame#card {{ background: {win.CONTROL_BG};"
            f" border: 1px solid {win.CONTROL_BORDER}; border-radius: 9px; }}"
            f"QFrame#card:hover {{ background: {win.CONTROL_BG_HOVER};"
            f" border-color: {win.CONTROL_BORDER_HOVER}; }}"
            f"QFrame#card:focus {{ border-color: {win.ICON_IDLE}; }}"
        )

    # -- what is in it -----------------------------------------------------

    def _preview_image(self, image: QImage) -> None:
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap.fromImage(image.scaled(
            round(PREVIEW_W * ratio), round(PREVIEW_MAX_H * ratio),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))
        pixmap.setDevicePixelRatio(ratio)
        self.preview.setPixmap(pixmap)

    def _preview_text(self, text: str) -> None:
        preview = self.preview
        preview.setText(text)
        preview.setWordWrap(True)
        # One unbreakable run (a URL, a key) would otherwise be the card's
        # minimum width.
        policy = preview.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
        preview.setSizePolicy(policy)
        preview.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        preview.setFont(_ui_font(12.5, 400))
        preview.setStyleSheet(f"color: {tokens.Win.TEXT_BODY}; background: transparent;")
        # Measured from the font in use, not a fixed height: the line count
        # is what is meant, and fonts differ between machines.
        line = preview.fontMetrics().lineSpacing()
        preview.setMaximumHeight(line * TEXT_PREVIEW_LINES)

    def _preview_name(self, name: str) -> None:
        win = tokens.Win
        self.preview.setFont(_ui_font(12.5, 500))
        # A long file name would widen the card past the viewport.
        self.preview.setText(self.preview.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideMiddle, PREVIEW_W
        ))
        self.preview.setFixedHeight(64)
        self.preview.setStyleSheet(
            f"color: {win.TEXT_MUTED}; background: {win.WINDOW_BG}; border-radius: 6px;"
        )

    def _build_caption_row(self, caption: str, can_open: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.caption = QLabel(caption)
        self.caption.setFont(_mono_font(11.0))
        self.caption.setStyleSheet(
            f"color: {tokens.Win.TEXT_MUTED}; background: transparent;"
        )
        row.addWidget(self.caption, 1)
        self.open_button = _open_button() if can_open else None
        if self.open_button is not None:
            self.open_button.clicked.connect(self.open_clicked)
            row.addWidget(self.open_button)
        return row

    # -- events ------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _ACTIVATING_KEYS:
            event.accept()
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        # Last: a copy rebuilds the list this card is in.
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()


def _open_button() -> QPushButton:
    win = tokens.Win
    button = QPushButton("Open")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(_ui_font(11.5, 500))
    button.setToolTip("Open with the default app")
    button.setStyleSheet(
        f"QPushButton {{ background: transparent; border: none;"
        f" color: {win.TEXT_SECONDARY}; padding: 2px 6px; }}"
        f"QPushButton:hover, QPushButton:focus {{ color: {win.TEXT_PRIMARY}; }}"
        f"QPushButton:focus {{ text-decoration: underline; }}"
    )
    return button


def copied_card(item: output.CopiedItem) -> Card:
    at = when(item.copied_at)
    if item.kind == "image":
        size = f"{item.value.width()} × {item.value.height()}"
        return Card(item, f"{size}  ·  {at}", image=item.value)
    if item.kind == "text":
        return Card(item, f"Text  ·  {at}", text=item.value)
    return Card(item, f"Recording  ·  {at}", placeholder=item.value.name)


def saved_card(path: Path) -> Card:
    try:
        at = when(datetime.datetime.fromtimestamp(path.stat().st_mtime))
    except OSError:
        at = ""
    thumbnail = saved_thumbnail(path)
    if thumbnail is not None:
        return Card(path, at, image=thumbnail, can_open=True)
    return Card(path, f"Recording  ·  {at}", placeholder=path.name, can_open=True)
