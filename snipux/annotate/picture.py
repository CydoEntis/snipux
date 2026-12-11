"""A picture on the workspace: fitted, zoomed, cropped and marked up."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QWidget

from ..design import tokens
from ..marks import MarkStore, ToolStyles
from . import frame
from .canvas import InkCanvas
from .crop import Crop
from .workspace import paint_workspace

# Between the picture and the edges of the canvas, where nothing is in the way.
_MARGIN = 32


class PictureCanvas(InkCanvas):
    """What a screenshot and a frame of a recording are both shown on.

    The picture has a border, a soft shadow and a faint outer ring, because
    **the image has an edge**: on the overlay the capture bleeds into the
    desktop behind it and nobody can tell where it stops.

    Marks are in the picture's own pixels, the part a crop leaves out too, so
    that cropping and zooming move ink and picture together.
    """

    # What floats over it is placed by hand.
    resized = Signal()
    # What is behind the picture: the workspace's gradient where this is None.
    flat_ground: str | None = None

    def __init__(
        self,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
        crop_step: int = 1,
    ):
        # First, for a resize can arrive before the rest is built.
        self._zoom = 100
        self._ceiling = self._floor = _MARGIN
        self.crop = Crop(step=crop_step)
        super().__init__(store, parent, styles=styles)
        self.crop.changed.connect(self._on_crop_changed)

    # -- state -------------------------------------------------------------

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        low, high, _step = tokens.WinMetric.ZOOM_STEPS
        self._zoom = max(low, min(percent, high))
        self.update()

    def set_clearance(self, above: float, below: float) -> None:
        """Keep the picture this far clear of the top and of the bottom, so
        that what is over the canvas covers none of it."""
        self._ceiling, self._floor = max(above, _MARGIN), max(below, _MARGIN)
        self.update()

    @property
    def kept_size(self) -> QSize:
        """How big the picture is, as far as it is kept."""
        kept = self.crop.kept
        return self.crop.size if kept is None else kept.size()

    def finished_image(self) -> QImage:
        """The picture as it looks: marked, and cropped."""
        picture = self.rendered_image()
        return picture if self.crop.kept is None else picture.copy(self.crop.kept)

    def has_picture(self) -> bool:
        return not self.document().isNull()

    def forget_picture(self) -> None:
        """Back to none, ready for another."""
        self.drop_document()
        self._zoom = 100
        self.crop.clear()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    def _on_crop_changed(self) -> None:
        if not self.crop.is_active():
            self.set_tool_cursor()
        self.update()

    # -- geometry ----------------------------------------------------------

    def scale(self) -> float:
        return self._fitted_scale()

    def _view(self) -> QRectF:
        """The part of the document that is on screen."""
        return QRectF(self.crop.view)

    def _fitted_scale(self) -> float:
        """The zoom percentage applies on top of a fit-to-canvas scale, so
        100% means "as large as this window can show it" rather than 1:1."""
        if self.crop.size.isEmpty():
            return 1.0
        view = self.crop.view
        room = 2 * self.room_around()
        available_w = max(1, self.width() - 2 * _MARGIN)
        available_h = max(1, self.height() - self._ceiling - self._floor)
        fit = min(
            available_w / (view.width() + room), available_h / (view.height() + room), 1.0
        )
        return fit * (self._zoom / 100)

    def room_around(self) -> int:
        """In the picture's pixels, what is kept clear on each side of it."""
        return 0

    def picture_rect(self) -> QRectF:
        """Where the picture is on the canvas: the part of it that shows."""
        if self.crop.size.isEmpty():
            return QRectF()
        size = QSizeF(self.crop.view.size()) * self._fitted_scale()
        middle = (self.height() + self._ceiling - self._floor) / 2
        return QRectF(
            (self.width() - size.width()) / 2, middle - size.height() / 2,
            size.width(), size.height(),
        )

    def document_rect(self) -> QRectF:
        shown, scale = self.picture_rect(), self.scale()
        return QRectF(
            shown.topLeft() - self._view().topLeft() * scale,
            QSizeF(self.crop.size) * scale,
        )

    # -- input -------------------------------------------------------------

    @property
    def _crop_reach(self) -> float:
        return self.from_screen(tokens.PlayerMetric.CROP_REACH)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self.crop.is_active():
            super().mousePressEvent(event)
        elif event.button() == Qt.MouseButton.LeftButton:
            self.crop.grab(self.to_image(event.position()), self._crop_reach)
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
        else:
            super().mouseReleaseEvent(event)
        event.accept()

    # -- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.flat_ground is None:
            paint_workspace(painter, self.rect())
        else:
            painter.fillRect(self.rect(), QColor(self.flat_ground))
        rect = self.picture_rect()
        if not rect.isEmpty():
            self.paint_framed(painter, rect)
            self.paint_over_picture(painter, rect)
        painter.end()

    def paint_framed(self, painter: QPainter, rect: QRectF) -> None:
        frame.paint_under(painter, rect)
        painter.save()
        if self._clips():
            painter.setClipRect(rect)
        self.paint_picture(painter, rect)
        painter.restore()
        frame.paint_over(painter, rect)

    def _clips(self) -> bool:
        return self.crop.clips

    def paint_picture(self, painter: QPainter, rect: QRectF) -> None:
        self.paint_document(painter)

    def paint_over_picture(self, painter: QPainter, rect: QRectF) -> None:
        box = self.crop.box
        if box is not None:
            kept = QRectF(
                self.to_widget(box.topLeft()), self.to_widget(box.bottomRight())
            )
            frame.paint_crop(painter, rect, kept)
