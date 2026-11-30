"""The screenshot in the image editor's window, and its ink."""

from __future__ import annotations

from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QWidget

from ..annotate import PictureCanvas
from ..marks import MarkStore, ToolStyles


class ImageCanvas(PictureCanvas):
    def __init__(
        self,
        image: QImage,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
    ):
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

    def document(self) -> QImage:
        return self._image
