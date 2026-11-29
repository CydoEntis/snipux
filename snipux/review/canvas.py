"""The screenshot in the image editor's window, and its ink."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QWidget

from ..annotate import InkCanvas, paint_workspace
from ..design import tokens
from ..marks import MarkStore, ToolStyles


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

    def set_image(self, image: QImage, store: MarkStore) -> None:
        """Swap in a new document -- what a file dropped onto the review
        window does, in place of opening a second one.

        Every bit of state this canvas keeps about the old image resets
        with it, the zoom among it: a new image is fit to the canvas fresh,
        not left at whatever the last one was zoomed to.
        """
        self.drop_document()
        self._image = image
        self._zoom = 100
        self._tool = None
        self.adopt(store)
        self.update()

    # -- geometry --------------------------------------------------------

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        low, high, _step = tokens.WinMetric.ZOOM_STEPS
        self._zoom = max(low, min(percent, high))
        self.update()

    def scale(self) -> float:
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

    def document_rect(self) -> QRectF:
        """Where the screenshot sits in this widget, at the current zoom."""
        scale = self.scale()
        width = self._image.width() * scale
        height = self._image.height() * scale
        return QRectF(
            (self.width() - width) / 2, (self.height() - height) / 2, width, height
        )

    def document(self) -> QImage:
        return self._image

    # -- painting --------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint_workspace(painter, self.rect())
        rect = self.document_rect()
        if not rect.isEmpty():
            # Shadow first, then the faint ring, then the image: the ring
            # reads as a halo around the edge rather than a second border
            # only when it sits under the 1px stroke.
            self._paint_shadow(painter, rect)
            self._paint_ring(painter, rect)
            self.paint_document(painter)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor(tokens.Win.IMAGE_BORDER))
            painter.drawRect(rect)
        painter.end()

    @staticmethod
    def _paint_shadow(painter: QPainter, rect: QRectF) -> None:
        shadow = QColor(0, 0, 0, 90)
        for spread in range(18, 0, -3):
            shadow.setAlpha(max(4, 90 - spread * 4))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawRoundedRect(
                rect.adjusted(-spread, -spread + 4, spread, spread + 4), 6, 6
            )

    @staticmethod
    def _paint_ring(painter: QPainter, rect: QRectF) -> None:
        ring = QColor(255, 255, 255)
        ring.setAlphaF(0.02)
        painter.setBrush(ring)
        painter.setPen(Qt.PenStyle.NoPen)
        width = tokens.WinMetric.REVIEW_IMG_RING
        painter.drawRect(rect.adjusted(-width, -width, width, width))
