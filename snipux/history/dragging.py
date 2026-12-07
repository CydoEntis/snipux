"""Dragging something out, into another program."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDrag, QImage, QPixmap
from PySide6.QtWidgets import QWidget

from .. import platform
from .entries import Entry, file_of, taken_at, text_of, thumbnail_of

_PREVIEW_W, _PREVIEW_H = 220, 160


def drag_out(entry: Entry, source: QWidget) -> bool:
    """Whether something took it. Returns once it has been let go of."""
    drag = QDrag(source)
    drag.setMimeData(mime_for(entry))
    preview = _preview(entry, source.devicePixelRatioF())
    if preview is not None:
        drag.setPixmap(preview)
        size = preview.deviceIndependentSize().toSize()
        drag.setHotSpot(QPoint(size.width() // 2, size.height() // 2))
    # Only ever a copy: one that moved a saved file would lose it from where
    # it was saved.
    return drag.exec(Qt.DropAction.CopyAction) != Qt.DropAction.IgnoreAction


def mime_for(entry: Entry) -> QMimeData:
    mime = QMimeData()
    path, words = file_of(entry), text_of(entry)
    if path is not None:
        mime.setUrls([QUrl.fromLocalFile(str(path))])
    elif words is not None:
        mime.setText(words)
    else:
        mime.setImageData(entry.value)
        name = taken_at(entry).strftime("Snip %Y-%m-%d %H-%M-%S.png")
        platform.current.offer_file(mime, name, _png(entry.value))
    return mime


def _png(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return buffer.data().data()


def _preview(entry: Entry, ratio: float) -> QPixmap | None:
    image = thumbnail_of(entry)
    if image is None:
        return None
    pixmap = QPixmap.fromImage(image.scaled(
        round(_PREVIEW_W * ratio), round(_PREVIEW_H * ratio),
        Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
    ))
    pixmap.setDevicePixelRatio(ratio)
    return pixmap
