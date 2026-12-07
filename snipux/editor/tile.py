"""One file in the strip."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QPushButton, QSizePolicy, QWidget

from .. import design
from ..design import tokens
from ..winchrome import mono_font, ui_font
from .metrics import TILE_W
from ..i18n import tr

# Logical pixels.
_PAD = 6
_RADIUS = 9
_THUMB_H = 96
_THUMB_RADIUS = 5
_GLYPH = 22
_DOT = 7
_CLOSE = 22

_LEFT_MIDDLE = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


class CloseButton(QPushButton):
    def __init__(self, name: str, parent: QWidget):
        super().__init__(parent)
        self.setIcon(design.icon("close", tokens.Win.TEXT_PRIMARY))
        self.setIconSize(QSize(11, 11))
        self.setFixedSize(_CLOSE, _CLOSE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tr("Close (Ctrl+W)"))
        self.setAccessibleName(tr("Close {name}", name=name))
        self.setStyleSheet(
            f"QPushButton {{ background: {tokens.Win.CHROME_BG}; border: none;"
            f" border-radius: {_CLOSE // 2}px; }}"
            f"QPushButton:hover {{ background: {tokens.Win.CLOSE_HOVER}; }}"
        )
        self.move(TILE_W - _PAD - _CLOSE - 5, _PAD + 5)
        self.hide()


class FileTile(QAbstractButton):
    """Its picture, its name, and a line beneath.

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
        closable: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setText(name)
        self.setAccessibleName(name)
        self._behave_as_a_button()
        self.path = path
        self._note = note
        self._recording = recording
        self._unsaved = False
        self._thumbnail: QImage | None = None
        self._name_font = ui_font(12, 500)
        self._note_font = mono_font(10.5)
        self.set_thumbnail(image)

        self.close_button: QPushButton | None = None
        if closable:
            self.close_button = CloseButton(name, self)
            self.close_button.clicked.connect(self._emit_close)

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

    def set_unsaved(self, unsaved: bool) -> None:
        if unsaved != self._unsaved:
            self._unsaved = unsaved
            self.update()

    def set_name(self, name: str) -> None:
        if name != self.text():
            self.setText(name)
            self.setAccessibleName(name)
            self.update()

    def set_thumbnail(self, image: QImage | None) -> None:
        none = image is None or image.isNull()
        self._thumbnail = None if none else self._fitted(image)
        self.update()

    def _fitted(self, image: QImage) -> QImage:
        # Device pixels: what the tile paints, times the screen's scale.
        ratio = self.devicePixelRatioF()
        box = QSize(round((TILE_W - 2 * _PAD) * ratio), round(_THUMB_H * ratio))
        if image.width() <= box.width() and image.height() <= box.height():
            # A small snip is shown at its own size, not blown up.
            fitted = image.copy()
        else:
            fitted = image.scaled(
                box,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        fitted.setDevicePixelRatio(ratio)
        return fitted

    def sizeHint(self) -> QSize:
        name = QFontMetrics(self._name_font).height()
        note = QFontMetrics(self._note_font).height()
        return QSize(TILE_W, _PAD + _THUMB_H + 6 + name + 1 + note + _PAD)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self.close_button is not None:
            self.close_button.show()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self.close_button is not None:
            self.close_button.hide()

    # -- paint --------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_frame(painter)
        well = QRect(_PAD, _PAD, self.width() - 2 * _PAD, _THUMB_H)
        self._paint_picture(painter, well)
        text = QRect(
            _PAD + 2, well.bottom() + 1 + 6,
            self.width() - 2 * _PAD - 4, QFontMetrics(self._name_font).height(),
        )
        self._paint_name(painter, text)
        self._paint_note(painter, text)

    def _paint_frame(self, painter: QPainter) -> None:
        win = tokens.Win
        if self.isChecked():
            edge, fill = tokens.Color.ACCENT, win.SELECTED_BG
        elif self.underMouse() or self.hasFocus():
            edge, fill = win.CONTROL_BORDER_HOVER, win.ROW_HOVER
        else:
            return
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(fill))
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(frame, _RADIUS, _RADIUS)

    def _paint_picture(self, painter: QPainter, well: QRect) -> None:
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(well), _THUMB_RADIUS, _THUMB_RADIUS)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(well, QColor(tokens.Win.WINDOW_BG))
        if self._thumbnail is not None:
            size = self._thumbnail.deviceIndependentSize()
            picture = QRectF(0, 0, size.width(), size.height())
            picture.moveCenter(QRectF(well).center())
            painter.drawImage(picture.topLeft(), self._thumbnail)
        else:
            self._paint_glyph(painter, well)
        painter.restore()
        if self._recording and self._thumbnail is not None:
            # A still of a recording otherwise looks like a screenshot.
            design.icon("camcorder", tokens.Win.TEXT_PRIMARY).paint(
                painter, QRect(well.left() + 7, well.bottom() - 20, 14, 14)
            )

    def _paint_glyph(self, painter: QPainter, well: QRect) -> None:
        box = QRect(0, 0, _GLYPH, _GLYPH)
        box.moveCenter(well.center())
        design.icon(
            "camcorder" if self._recording else "image", tokens.Win.TEXT_DISABLED
        ).paint(painter, box)

    def _paint_name(self, painter: QPainter, line: QRect) -> None:
        width = line.width() - (_DOT + 6 if self._unsaved else 0)
        painter.setFont(self._name_font)
        painter.setPen(
            QColor(
                tokens.Win.TEXT_PRIMARY if self.isChecked() else tokens.Win.TEXT_BODY
            )
        )
        painter.drawText(
            QRect(line.x(), line.y(), width, line.height()),
            _LEFT_MIDDLE,
            QFontMetrics(self._name_font).elidedText(
                self.text(), Qt.TextElideMode.ElideMiddle, width
            ),
        )
        if self._unsaved:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.Win.WARN_FG))
            painter.drawEllipse(
                QRectF(
                    line.x() + line.width() - _DOT,
                    line.y() + (line.height() - _DOT) / 2,
                    _DOT, _DOT,
                )
            )

    def _paint_note(self, painter: QPainter, name: QRect) -> None:
        metrics = QFontMetrics(self._note_font)
        painter.setFont(self._note_font)
        painter.setPen(QColor(tokens.Win.TEXT_FAINT))
        painter.drawText(
            QRect(name.x(), name.y() + name.height() + 1, name.width(), metrics.height()),
            _LEFT_MIDDLE,
            metrics.elidedText(self._note, Qt.TextElideMode.ElideRight, name.width()),
        )
