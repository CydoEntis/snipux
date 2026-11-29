"""The canvas itself: where the picture is, and what a press on it does."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QMouseEvent, QPainter
from PyQt6.QtWidgets import QWidget

from ...annotate import InkCanvas, paint_workspace
from ...design import tokens
from ...marks import MarkStore
from ...shapes import Shape
from . import paint
from .crop import Crop

_M = tokens.PlayerMetric

# Between the picture and the edges of the canvas, at its largest.
_CANVAS_MARGIN = 48


class VideoCanvas(InkCanvas):
    """The workspace, the video frame on it with its ink, and the paused
    overlay.

    Paints the frame itself out of a `QVideoSink` rather than hosting a
    `QVideoWidget`: see the package docstring. The practical consequence is
    that everything the design floats over the picture -- the two badges,
    the transport, the pause badge -- is an ordinary sibling or a later
    brush stroke, with no native surface to punch through.

    The frame treatment is deliberately the one `review.ImageCanvas` gives
    a screenshot: fit-to-canvas, zoom on top of that, 1px border, soft
    shadow, 7px ring. A recording and a screenshot are the same kind of
    object sitting on the same kind of table.

    Marks are in the video's own pixels, and on every frame the frames go by
    under them, or on those of their own `span`.
    """

    clicked = pyqtSignal()
    # What floats over it is placed by hand.
    resized = pyqtSignal()

    def __init__(self, store: MarkStore, parent: QWidget | None = None):
        # First, for a resize can arrive before the rest is built.
        self._frame: QImage | None = None
        # When in the file that frame is from, in seconds.
        self._shown_at = 0.0
        self._zoom = 100
        self._paused = True
        self._floor = _CANVAS_MARGIN
        self.crop = Crop()
        super().__init__(store, parent)
        self.crop.changed.connect(self._on_crop_changed)

    # -- state ----------------------------------------------------------

    def set_frame(self, image: QImage, at: float = 0.0) -> None:
        self._frame = image
        self._shown_at = at
        if image is not None and not image.isNull():
            self.crop.size = image.size()
        self.update()

    def set_source_size(self, size: QSize) -> None:
        self.crop.size = size
        self.update()

    def clear(self) -> None:
        """Back to no picture, ready for another file."""
        self.drop_document()
        self._frame = None
        self._zoom = 100
        self.crop.clear()
        self.update()

    @property
    def source_size(self) -> QSize:
        return self.crop.size

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.update()

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        low, high, _step = _M.ZOOM_STEPS
        self._zoom = max(low, min(percent, high))
        self.update()

    @property
    def shown_at(self) -> float:
        return self._shown_at

    def showing(self, mark: Shape) -> bool:
        return mark.shows_at(self._shown_at)

    def current_frame(self) -> QImage | None:
        """The frame under the playhead, without its ink."""
        return self._frame

    def marked_frame(self) -> QImage | None:
        """The frame under the playhead as it looks -- what "Current frame
        as PNG" saves."""
        if not self._has_frame():
            return self._frame
        picture = self.rendered_image()
        return picture if self.crop.kept is None else picture.copy(self.crop.kept)

    def set_floor(self, height: float) -> None:
        """Keep the picture `height` clear of the bottom of the canvas, so
        that the bars over it while drawing cover none of it."""
        self._floor = max(height, _CANVAS_MARGIN)
        self.update()

    def set_annotating(self, annotating: bool) -> None:
        super().set_annotating(annotating)
        if not annotating:
            self.end_drag()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    def _on_crop_changed(self) -> None:
        if not self.crop.is_active():
            self.set_tool_cursor()
        self.update()

    # -- geometry -------------------------------------------------------

    def _has_frame(self) -> bool:
        return self._frame is not None and not self._frame.isNull()

    def document(self) -> QImage:
        return self._frame if self._frame is not None else QImage()

    def document_rect(self) -> QRectF:
        # All of the picture, the cropped-off part too: marks are in pixels
        # of the whole of it.
        shown, scale = self.video_rect(), self.scale()
        return QRectF(
            shown.topLeft() - QPointF(self.crop.view.topLeft()) * scale,
            QSizeF(self.source_size) * scale,
        )

    def scale(self) -> float:
        if self.source_size.isEmpty():
            return 1.0
        view = self.crop.view
        available_w = max(1, self.width() - 2 * _CANVAS_MARGIN)
        available_h = max(1, self.height() - _CANVAS_MARGIN - self._floor)
        fit = min(available_w / view.width(), available_h / view.height(), 1.0)
        return fit * (self._zoom / 100)

    def video_rect(self) -> QRectF:
        """Where the picture is on the canvas: the part of it that shows."""
        if self.source_size.isEmpty():
            return QRectF()
        scale = self.scale()
        width = self.crop.view.width() * scale
        height = self.crop.view.height() * scale
        middle = (self.height() + _CANVAS_MARGIN - self._floor) / 2
        return QRectF((self.width() - width) / 2, middle - height / 2, width, height)

    # -- input ----------------------------------------------------------

    @property
    def _crop_reach(self) -> float:
        return self.from_screen(_M.CROP_REACH)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.crop.is_active():
            if event.button() == Qt.MouseButton.LeftButton:
                self.crop.grab(self.to_image(event.position()), self._crop_reach)
        # No frame on screen yet is nothing to draw on.
        elif self._has_frame() or not self._annotating:
            super().mousePressEvent(event)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self.crop.is_active():
            super().mouseMoveEvent(event)
            return
        position = self.to_image(event.position())
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self.crop.let_go()
            self.setCursor(self.crop.cursor_at(position, self._crop_reach))
        elif self.crop.is_held():
            self.crop.drag_to(position)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.crop.is_active():
            self.crop.let_go()
        elif self._annotating:
            super().mouseReleaseEvent(event)
        elif self.video_rect().contains(event.position()):
            self.clicked.emit()
        event.accept()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint_workspace(painter, self.rect())
        rect = self.video_rect()
        if not rect.isEmpty():
            paint.frame_under(painter, rect)
            self._paint_picture(painter, rect)
            paint.frame_over(painter, rect)
            self._paint_over(painter, rect)
        painter.end()

    def _paint_picture(self, painter: QPainter, rect: QRectF) -> None:
        if not self._has_frame():
            paint.no_picture(painter, rect)
            return
        painter.save()
        if self.crop.clips:
            painter.setClipRect(rect)
        self.paint_document(painter)
        painter.restore()

    def _paint_over(self, painter: QPainter, rect: QRectF) -> None:
        box = self.crop.box
        if box is not None:
            kept = QRectF(
                self.to_widget(box.topLeft()), self.to_widget(box.bottomRight())
            )
            paint.crop(painter, rect, kept)
        # Not while drawing: the dim and the badge are over what is drawn on.
        elif self._paused and not self._annotating:
            paint.paused(painter, rect)
