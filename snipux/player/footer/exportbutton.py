"""The footer's primary action."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QMouseEvent, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from ... import design
from ...design import tokens
from ...winchrome import ui_font
from ...annotate.colours import rgba
from ...i18n import tr

_M = tokens.PlayerMetric

# What the face names each format by: the file it writes, in any language.
_FACES = {"webm": "WebM", "mp4": "MP4", "gif": "GIF", "frame": "PNG"}


class SplitExportButton(QWidget):
    """`Export MP4` with a caret for the other formats.

    Split rather than a plain button because the footer's primary action
    has to be one click for the common case and still reachable for the
    other three. Export is the primary here, unlike the image editor where
    Copy is: trimming re-encodes, so a file must be written, and a
    clipboard-only result would be a lie about what happened.
    """

    triggered = Signal()
    menu_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._face = tr("Export {format}", format=_FACES["mp4"])
        self._hover = ""
        self.setFixedHeight(tokens.WinMetric.FOOTER_BTN_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._fit_width()

    def set_format(self, format_id: str) -> None:
        if format_id in _FACES:
            self._face = tr("Export {format}", format=_FACES[format_id])
            self._fit_width()
            self.update()

    def _fit_width(self) -> None:
        metrics = QFontMetrics(ui_font(12.5, 600))
        self.setFixedWidth(
            30 + 15 + 7 + metrics.horizontalAdvance(self._face) + _M.SPLIT_CARET_W
        )

    def _caret_rect(self) -> QRectF:
        return QRectF(self.width() - _M.SPLIT_CARET_W, 0, _M.SPLIT_CARET_W, self.height())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        where = "caret" if self._caret_rect().contains(event.position()) else "face"
        if where != self._hover:
            self._hover = where
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = ""
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._caret_rect().contains(event.position()):
            self.menu_requested.emit()
        else:
            self.triggered.emit()
        event.accept()

    # -- paint ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor(
            tokens.Color.ACCENT_FG if self.isEnabled() else tokens.Win.TEXT_DISABLED
        )
        seam = self.width() - _M.SPLIT_CARET_W
        self._paint_body(painter, seam)
        self._paint_face(painter, seam, ink)
        caret = design.icon("chevron", ink).pixmap(QSize(13, 13))
        centre = self._caret_rect().center()
        painter.drawPixmap(QPointF(centre.x() - 6.5, centre.y() - 6.5), caret)
        painter.end()

    def _paint_body(self, painter: QPainter, seam: float) -> None:
        fill = QColor(tokens.Color.ACCENT if self.isEnabled() else tokens.Win.CONTROL_BG)
        if self._hover and self.isEnabled():
            fill = fill.lighter(106)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), _M.ACTION_RADIUS, _M.ACTION_RADIUS)
        painter.fillPath(path, fill)
        # The seam: the two halves are one colour, so without it the caret
        # is not visibly a separate target.
        painter.fillRect(QRectF(seam, 4, 1, self.height() - 8), rgba("#15170e", 0.22))

    def _paint_face(self, painter: QPainter, seam: float, ink: QColor) -> None:
        glyph = design.icon("save", ink).pixmap(QSize(15, 15))
        painter.drawPixmap(QPointF(15, (self.height() - 15) / 2), glyph)
        painter.setFont(ui_font(12.5, 600))
        painter.setPen(ink)
        painter.drawText(
            QRectF(15 + 15 + 7, 0, seam - 37, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._face,
        )
