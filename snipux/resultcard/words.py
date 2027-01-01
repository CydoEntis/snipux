"""The card's two lines: what happened, and what it happened to."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter
from PySide6.QtWidgets import QWidget

from snipux.rail import icons, style

from . import look

_CHECK = 15
_CHECK_GAP = 7


class Title(QWidget):
    """An accent check and what happened, or only the words for news."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.text = ""
        self.ticked = True
        # Short of the right edge, where the dismiss button comes up.
        self.setFixedSize(look.BODY_W - look.DISMISS, look.line_height(look.title_font()))

    def set_text(self, text: str, *, ticked: bool = True) -> None:
        self.text, self.ticked = text, ticked
        self.setAccessibleName(text)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        start = _CHECK + _CHECK_GAP if self.ticked else 0
        if self.ticked:
            check = QRectF(0, (self.height() - _CHECK) / 2, _CHECK, _CHECK)
            icons.paint(painter, "check", style.colour("accent"), check, weight=2.4)
        font = look.title_font()
        room = self.width() - start
        painter.setFont(font)
        painter.setPen(look.colour("title"))
        painter.drawText(
            self.rect().adjusted(start, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter,
            QFontMetricsF(font).elidedText(self.text, Qt.TextElideMode.ElideRight, room),
        )
        painter.end()


class Detail(QWidget):
    """One line of mono, cut short with "…". A path loses its middle, so the
    file's name stays."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.text = ""
        self.setFixedSize(look.BODY_W, look.line_height(look.detail_font()))

    def set_text(self, text: str) -> None:
        self.text = text
        self.setAccessibleName(text)
        self.update()

    def shown_text(self) -> str:
        path = self.text.startswith(("~", "/")) or self.text[1:3] == ":\\"
        mode = Qt.TextElideMode.ElideMiddle if path else Qt.TextElideMode.ElideRight
        # A window's title may run over several lines.
        line = " ".join(self.text.split())
        return QFontMetricsF(look.detail_font()).elidedText(line, mode, self.width())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setFont(look.detail_font())
        painter.setPen(look.colour("detail"))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter, self.shown_text())
        painter.end()
