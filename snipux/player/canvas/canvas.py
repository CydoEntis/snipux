"""The canvas itself: which frame is on it, and what a press on it does."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ...annotate import PictureCanvas
from ...annotate.picture import MARGIN
from ...marks import MarkStore
from ...shapes import CloseUp, Shape
from . import paint


class VideoCanvas(PictureCanvas):
    """The video frame on the workspace with its ink, and the paused overlay.

    Paints the frame itself out of a `QVideoSink` rather than hosting a
    `QVideoWidget`: see the package docstring. The practical consequence is
    that everything the design floats over the picture -- the tools, the
    transport, the pause badge -- is an ordinary sibling or a later brush
    stroke, with no native surface to punch through.

    Marks are in the video's own pixels, and on every frame the frames go by
    under them, or on those of their own `span`.
    """

    # On the picture, and for nothing else there.
    clicked = Signal()
    # A drawing tool has been put to the picture.
    drawingStarted = Signal()

    def __init__(self, store: MarkStore, parent: QWidget | None = None):
        # First, for a resize can arrive before the rest is built.
        self._frame: QImage | None = None
        # A small copy of the recording, seen until there is a frame.
        self._meanwhile: QImage | None = None
        # When in the file that frame is from, in seconds.
        self._shown_at = 0.0
        self._paused = True
        self._press_is_a_click = False
        # Which part of the picture is on screen at a time, while it plays.
        self._view_at: Callable[[float], QRectF | None] = lambda _seconds: None
        self._closer: QRectF | None = None
        super().__init__(store, parent, crop_step=2)

    # -- state ----------------------------------------------------------

    def set_frame(self, image: QImage, at: float = 0.0) -> None:
        self._frame = image
        self._shown_at = at
        if image is not None and not image.isNull() and image.size() != self.crop.size:
            self.crop.size = image.size()
            self._rescaled()
        self._look()

    def show_meanwhile(self, picture: QImage | None) -> None:
        self._meanwhile = picture
        self.update()

    def follow(self, view_at: Callable[[float], QRectF | None]) -> None:
        self._view_at = view_at

    def _look(self) -> None:
        # All of it while it is still, to draw on and to see what a close-up
        # is of.
        still = self._paused or self.crop.is_active()
        self._closer = None if still else self._view_at(self._shown_at)
        self.update()

    def _view(self) -> QRectF:
        return super()._view() if self._closer is None else self._closer

    def scale(self) -> float:
        fitted = super().scale()
        if self._closer is None:
            return fitted
        return fitted * self.crop.view.width() / self._closer.width()

    def _clips(self) -> bool:
        return self._closer is not None or super()._clips()

    def set_source_size(self, size: QSize) -> None:
        self.crop.size = size
        self._rescaled()

    def clear(self) -> None:
        """Back to no picture, ready for another file."""
        self._frame = None
        self.forget_picture()

    @property
    def source_size(self) -> QSize:
        return self.crop.size

    def set_paused(self, paused: bool) -> None:
        if paused != self._paused:
            self._paused = paused
            self._look()

    @property
    def shown_at(self) -> float:
        return self._shown_at

    def showing(self, mark: Shape) -> bool:
        if isinstance(mark, CloseUp) and not self._paused:
            return False
        return mark.shows_at(self._shown_at)

    def document(self) -> QImage:
        return self._frame if self._frame is not None else QImage()

    def current_frame(self) -> QImage | None:
        """The frame under the playhead, without its ink."""
        return self._frame

    def marked_frame(self) -> QImage | None:
        """The frame under the playhead as it looks -- what "Current frame
        as PNG" saves."""
        return self.finished_image() if self.has_picture() else self._frame

    def set_annotating(self, annotating: bool) -> None:
        super().set_annotating(annotating)
        if not annotating:
            self.end_drag()

    # -- input ----------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._press_is_a_click = self._is_a_click(event)
        # No frame on screen yet is nothing to draw on.
        if not self.has_picture() and self._annotating:
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._annotating
            and not self.is_selecting()
        ):
            self.drawingStarted.emit()
        super().mousePressEvent(event)

    def _is_a_click(self, event: QMouseEvent) -> bool:
        """Whether this press has nothing to take hold of or let go of."""
        return (
            event.button() == Qt.MouseButton.LeftButton
            and not self.crop.is_active()
            and self.is_selecting()
            and self.selected is None
            and not self.labels.is_active()
            and self.selection.mark_at(self.to_image(event.position())) is None
            and self.picture_rect().contains(event.position())
        )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        clicked, self._press_is_a_click = self._press_is_a_click, False
        if clicked and self.picture_rect().contains(event.position()):
            self.clicked.emit()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._meanwhile is None or not self.picture_rect().isEmpty():
            return
        # How big the recording is has not been read yet; what shape, it shows.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint.fitted(painter, self._room(), self._meanwhile)
        painter.end()

    def _room(self) -> QRectF:
        return QRectF(self.rect()).adjusted(MARGIN, self._ceiling, -MARGIN, -self._floor)

    def paint_picture(self, painter: QPainter, rect: QRectF) -> None:
        if self.has_picture():
            super().paint_picture(painter, rect)
        elif self._meanwhile is not None:
            painter.drawImage(rect, self._meanwhile)
        else:
            paint.no_picture(painter, rect)

    def paint_over_picture(self, painter: QPainter, rect: QRectF) -> None:
        super().paint_over_picture(painter, rect)
        if self._paused and not self.crop.is_active():
            paint.close_ups(painter, [
                QRectF(self.to_widget(mark.start), self.to_widget(mark.end)).normalized()
                for mark in self.store.marks
                if isinstance(mark, CloseUp) and self.showing(mark)
                and mark is not self.selected
            ])
        # Over nothing that is drawn, or about to be: it dims the picture.
        if (
            self._paused
            and self.is_selecting()
            and not self.store
            and not self.crop.is_active()
        ):
            paint.paused(painter, rect)
