"""The screenshot in the image editor's window: its ink, and what it is on."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QWidget

from ..annotate import PictureCanvas
from ..backdrop import Backdrop, corner, gist, margin, paint_around, put_on, rounded
from ..marks import MarkStore, ToolStyles


class ImageCanvas(PictureCanvas):
    flat_ground = "#0b0c0e"

    def __init__(
        self,
        image: QImage,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
    ):
        self.backdrop: Backdrop | None = None
        self._gist: tuple[tuple, QImage] | None = None
        super().__init__(store, parent, styles=styles)
        self._image = image
        self.crop.size = image.size()

    def set_image(self, image: QImage, store: MarkStore) -> None:
        """Swap in a new document -- what a file dropped onto the review
        window does, in place of opening a second one."""
        self.forget_picture()
        self._image = image
        self._tool = None
        self.crop.size = image.size()
        self.adopt(store)
        self._rescaled()

    def document(self) -> QImage:
        return self._image

    # -- what it is on -----------------------------------------------------

    def set_backdrop(self, backdrop: Backdrop | None) -> None:
        self.backdrop = backdrop
        self._rescaled()

    @property
    def finished_size(self) -> QSize:
        size = self.kept_size
        if self.backdrop is None:
            return size
        room = 2 * margin(size, self.backdrop)
        return size + QSize(room, room)

    def finished_image(self) -> QImage:
        picture = super().finished_image()
        return picture if self.backdrop is None else put_on(picture, self.backdrop)

    def _shows_backdrop(self) -> bool:
        # All of the picture is what there is to see while it is cropped.
        return self.backdrop is not None and not self.crop.is_active()

    def room_around(self) -> int:
        return margin(self.kept_size, self.backdrop) if self._shows_backdrop() else 0

    def paint_framed(self, painter: QPainter, rect: QRectF) -> None:
        if not self._shows_backdrop():
            super().paint_framed(painter, rect)
            return
        size = self.kept_size
        paint_around(painter, rect, size, self.backdrop, self._gist_of_it())
        painter.save()
        painter.setClipPath(rounded(rect, corner(size, self.backdrop) * self.scale()))
        self.paint_picture(painter, rect)
        painter.restore()

    def _gist_of_it(self) -> QImage:
        key = (self._image.cacheKey(), self.crop.kept)
        if self._gist is None or self._gist[0] != key:
            kept = self._image if self.crop.kept is None else self._image.copy(self.crop.kept)
            self._gist = (key, gist(kept))
        return self._gist[1]
