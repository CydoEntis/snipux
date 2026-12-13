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
    # How big the picture is shown now, as `zoom` and `fitted` say.
    zoomShown = Signal(int, bool)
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
        # First, for a resize can arrive before the rest is built. A zoom
        # chosen by hand, in percent, or None while the picture is fitted.
        self._zoom: int | None = None
        self._said_zoom: tuple[int, bool] | None = None
        self._ceiling = self._floor = _MARGIN
        self.crop = Crop(step=crop_step)
        super().__init__(store, parent, styles=styles)
        self.crop.changed.connect(self._on_crop_changed)

    # -- state -------------------------------------------------------------

    @property
    def zoom(self) -> int:
        """How big the picture is shown, in percent: 100 is one of its own
        pixels to one logical pixel of this widget."""
        return round(self.picture_scale() * 100)

    @property
    def fitted(self) -> bool:
        """Whether the picture is sized to the canvas, and resized with it,
        rather than shown at a zoom chosen by hand."""
        return self._zoom is None

    def set_zoom(self, percent: int) -> None:
        stops = tokens.WinMetric.ZOOM_STOPS
        self._zoom = max(stops[0], min(percent, stops[-1]))
        self._rescaled()

    def fit(self) -> None:
        self._zoom = None
        self._rescaled()

    def _rescaled(self) -> None:
        """The picture may have changed size on screen: repaint it, and say
        so where the zoom it reads as has changed."""
        self.update()
        shown = (self.zoom, self.fitted)
        if shown != self._said_zoom:
            self._said_zoom = shown
            self.zoomShown.emit(*shown)

    def set_clearance(self, above: float, below: float) -> None:
        """Keep the picture this far clear of the top and of the bottom, so
        that what is over the canvas covers none of it."""
        self._ceiling, self._floor = max(above, _MARGIN), max(below, _MARGIN)
        self._rescaled()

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
        self._zoom = None
        self.crop.clear()
        self._rescaled()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescaled()
        self.resized.emit()

    def _on_crop_changed(self) -> None:
        if not self.crop.is_active():
            self.set_tool_cursor()
        self._rescaled()

    # -- geometry ----------------------------------------------------------

    def scale(self) -> float:
        return self.picture_scale()

    def _view(self) -> QRectF:
        """The part of the document that is on screen."""
        return QRectF(self.crop.view)

    def picture_scale(self) -> float:
        """The picture's own pixels -> this widget's logical pixels: the zoom
        chosen by hand, or while there is none, the fit."""
        return self.fit_scale() if self._zoom is None else self._zoom / 100

    def fit_scale(self) -> float:
        """What shows the part of the picture on screen whole, as large as
        the room between the margins lets it be -- smaller than its own
        pixels or larger -- up to `ZOOM_FIT_MAX`."""
        if self.crop.size.isEmpty():
            return 1.0
        view = self.crop.view
        room = 2 * self.room_around()
        available_w = max(1, self.width() - 2 * _MARGIN)
        available_h = max(1, self.height() - self._ceiling - self._floor)
        fit = min(available_w / (view.width() + room), available_h / (view.height() + room))
        return min(fit, tokens.WinMetric.ZOOM_FIT_MAX / 100)

    def room_around(self) -> int:
        """In the picture's pixels, what is kept clear on each side of it."""
        return 0

    def picture_rect(self) -> QRectF:
        """Where the picture is on the canvas: the part of it that shows."""
        if self.crop.size.isEmpty():
            return QRectF()
        size = QSizeF(self.crop.view.size()) * self.picture_scale()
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
