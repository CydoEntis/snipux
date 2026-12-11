"""One file in the strip."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractButton, QPushButton, QSizePolicy, QWidget

from .. import design
from ..design import tokens
from ..winchrome import ui_font
from .metrics import GRID_TILE_W, TILE_W
from .thumbnail import fitted, paint_badge
from ..i18n import tr

# Logical pixels.
_PAD = 5
_RADIUS = 9
_LIST_THUMB = QSize(64, 36)
_GRID_THUMB = QSize(GRID_TILE_W - 2 * _PAD, 74)
_THUMB_RADIUS = 6
_GLYPH = 18
_DOT = 7
_CLOSE = 22

_LEFT_MIDDLE = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


class CloseButton(QPushButton):
    def __init__(self, name: str, parent: QWidget):
        super().__init__(parent)
        self.setIcon(design.icon("close", "#8b9099"))
        self.setIconSize(QSize(10, 10))
        self.setFixedSize(_CLOSE, _CLOSE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tr("Close (Ctrl+W)"))
        self.setAccessibleName(tr("Close {name}", name=name))

    def set_over_picture(self, over: bool) -> None:
        """In the grid it sits on the thumbnail, so it needs a ground."""
        ground = "rgba(17, 18, 21, 0.75)" if over else "transparent"
        self.setStyleSheet(
            f"QPushButton {{ background: {ground}; border: none; border-radius: 6px; }}"
            f"QPushButton:hover {{ background: {tokens.Win.CLOSE_HOVER}; }}"
        )


class FileTile(QAbstractButton):
    """Its picture, its name, and a line beneath: a row in the list, or a
    card in the grid.

    Painted rather than built from labels, because the name has to elide in
    the middle -- the end of a capture's name is its time, which is the
    part that tells two of them apart.
    """

    # Each carries the tile itself, so a listener can be a bound method. A
    # lambda holding the page the tile stands for, kept by the tile, is a
    # cycle Python cannot see into, and the page would never be freed.
    picked = Signal(object)
    closeRequested = Signal(object)

    def __init__(
        self,
        name: str,
        note: str,
        *,
        path: Path | None = None,
        image: QImage | None = None,
        recording: bool = False,
        duration: str = "",
        closable: bool = False,
        grid: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setText(name)
        self.setAccessibleName(name)
        self._behave_as_a_button()
        self.path = path
        self._note = note
        self.recording = recording
        self._duration = duration
        self._unsaved = False
        self._grid = grid
        self._source: QImage | None = None
        self._thumbnail: QImage | None = None
        self._name_font = ui_font(12.5, 500)
        self._note_font = ui_font(11.5, 400)
        self.close_button: CloseButton | None = None
        if closable:
            self.close_button = CloseButton(name, self)
            self.close_button.clicked.connect(self._emit_close)
        self.set_thumbnail(image)
        self.set_grid(grid)

    def _behave_as_a_button(self) -> None:
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Reached by Tab, but a click leaves the keyboard with the page:
        # its letters pick tools and its Space plays.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(self._emit_picked)

    def _emit_picked(self) -> None:
        self.picked.emit(self)

    def _emit_close(self) -> None:
        self.closeRequested.emit(self)

    # -- what it shows ----------------------------------------------------

    @property
    def unsaved(self) -> bool:
        return self._unsaved

    @property
    def has_picture(self) -> bool:
        return self._thumbnail is not None

    @property
    def note(self) -> str:
        return self._note

    @property
    def duration(self) -> str:
        return self._duration

    def set_unsaved(self, unsaved: bool) -> None:
        if unsaved != self._unsaved:
            self._unsaved = unsaved
            self.update()

    def set_name(self, name: str) -> None:
        if name != self.text():
            self.setText(name)
            self.setAccessibleName(name)
            self.update()

    def set_note(self, note: str, duration: str = "") -> None:
        if (note, duration) != (self._note, self._duration):
            self._note, self._duration = note, duration
            self.update()

    def set_thumbnail(self, image: QImage | None) -> None:
        self._source = None if image is None or image.isNull() else image
        self._fit_thumbnail()

    def set_grid(self, grid: bool) -> None:
        self._grid = grid
        self.setFixedSize(self.sizeHint())
        if self.close_button is not None:
            self.close_button.set_over_picture(grid)
            if grid:
                self.close_button.move(self.width() - _PAD - _CLOSE - 4, _PAD + 4)
            else:
                self.close_button.move(
                    self.width() - _CLOSE - 3, (self.height() - _CLOSE) // 2
                )
        self._fit_thumbnail()

    def _fit_thumbnail(self) -> None:
        box = _GRID_THUMB if self._grid else _LIST_THUMB
        self._thumbnail = (
            None if self._source is None
            else fitted(self._source, box, self.devicePixelRatioF())
        )
        self.update()

    def sizeHint(self) -> QSize:
        if not self._grid:
            return QSize(TILE_W, _LIST_THUMB.height() + 2 * _PAD + 2)
        text = QFontMetrics(self._name_font).height() + QFontMetrics(self._note_font).height()
        return QSize(GRID_TILE_W, 2 * _PAD + _GRID_THUMB.height() + 7 + text + 2)

    # -- paint --------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._paint_ground(painter)
        well = self._well()
        self._paint_picture(painter, well)
        line = self._name_line(well)
        self._paint_name(painter, line)
        self._paint_note(painter, line)

    def _well(self) -> QRect:
        if self._grid:
            return QRect(_PAD, _PAD, _GRID_THUMB.width(), _GRID_THUMB.height())
        return QRect(_PAD, (self.height() - _LIST_THUMB.height()) // 2, _LIST_THUMB.width(),
                     _LIST_THUMB.height())

    def _name_line(self, well: QRect) -> QRect:
        height = QFontMetrics(self._name_font).height()
        if self._grid:
            return QRect(_PAD, well.bottom() + 8, well.width(), height)
        note = QFontMetrics(self._note_font).height()
        left = well.right() + 10
        right = self.width() - (_CLOSE + 6 if self.close_button else 6)
        return QRect(left, (self.height() - height - note - 1) // 2, right - left, height)

    def _paint_ground(self, painter: QPainter) -> None:
        if self.isChecked():
            fill = QColor(255, 255, 255, 15)
        elif self.underMouse() or self.hasFocus():
            fill = QColor(255, 255, 255, 8)
        else:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()), _RADIUS, _RADIUS)

    def _paint_picture(self, painter: QPainter, well: QRect) -> None:
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(well), _THUMB_RADIUS, _THUMB_RADIUS)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(well, QColor("#0b0c0e"))
        if self._thumbnail is not None:
            size = self._thumbnail.deviceIndependentSize()
            picture = QRectF(0, 0, size.width(), size.height())
            picture.moveCenter(QRectF(well).center())
            painter.drawImage(picture.topLeft(), self._thumbnail)
        else:
            self._paint_glyph(painter, well)
        painter.restore()
        painter.setPen(QColor(255, 255, 255, 20))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)
        if self.recording:
            # A still of a recording otherwise looks like a screenshot.
            paint_badge(painter, well, self._duration)
        if self._unsaved:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#b6e34d"))
            painter.drawEllipse(QRectF(well.left() + 5, well.top() + 5, _DOT, _DOT))

    def _paint_glyph(self, painter: QPainter, well: QRect) -> None:
        box = QRect(0, 0, _GLYPH, _GLYPH)
        box.moveCenter(well.center())
        design.icon(
            "camcorder" if self.recording else "image", tokens.Win.TEXT_DISABLED
        ).paint(painter, box)

    def _paint_name(self, painter: QPainter, line: QRect) -> None:
        painter.setFont(self._name_font)
        painter.setPen(QColor("#f4f4f5" if self.isChecked() else "#e6e7e9"))
        painter.drawText(
            line,
            _LEFT_MIDDLE,
            QFontMetrics(self._name_font).elidedText(
                self.text(), Qt.TextElideMode.ElideMiddle, line.width()
            ),
        )

    def _paint_note(self, painter: QPainter, name: QRect) -> None:
        metrics = QFontMetrics(self._note_font)
        painter.setFont(self._note_font)
        painter.setPen(QColor("#8b9099"))
        painter.drawText(
            QRect(name.x(), name.y() + name.height() + 1, name.width(), metrics.height()),
            _LEFT_MIDDLE,
            metrics.elidedText(self._note, Qt.TextElideMode.ElideRight, name.width()),
        )
