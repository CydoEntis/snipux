"""The colour picker the drawer's colour button opens: a square of how
vivid and how light, a strip of hues, the colour as hex, a way to pick one
off the screen, and the colours used lately."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from snipux.i18n import tr
from snipux.rail import style

from . import parts
from .model import Choice
from .spectrum import HueStrip, ShadeSquare

_WIDTH = 236
_PAD = 10
_CARET = 7
_DOT = 18
_HEX_CHARS = set("0123456789abcdefABCDEF")


class ColourPicker(QWidget):
    """Opened by `MenuHost` off the drawer's colour button. `colourPicked`
    is (hex, done): done False while a drag is still going."""

    colourPicked = Signal(str, bool)
    eyedropRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._tip_side = "below"
        self.caret_x = 24.0
        self._colour = QColor("#ffffff")
        self._recent_shown: tuple[str, ...] | None = None
        column = QVBoxLayout(self)
        column.setSpacing(_PAD)
        self.square = ShadeSquare(self)
        self.hues = HueStrip(self)
        column.addWidget(self.square)
        column.addWidget(self.hues)
        column.addWidget(self._hex_row())
        self.recent_dots: list = []
        self.recent_row = QWidget(self)
        self._recent = QHBoxLayout(self.recent_row)
        self._recent.setContentsMargins(0, 0, 0, 0)
        self._recent.setSpacing(8)
        column.addWidget(self.recent_row)
        self.square.picked.connect(self._on_shade)
        self.hues.picked.connect(self._on_hue)
        self._set_margins()
        self.hide()

    def _hex_row(self) -> QWidget:
        row = QWidget(self)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        self.dropper = parts.DrawerButton(
            Choice("eyedrop", tr("Pick a colour from the screen"), "eyedropper"), parent=row
        )
        self.dropper.ground = QColor(255, 255, 255, 20)
        self.dropper.clicked.connect(self.eyedropRequested)
        self.hex = _HexField(row)
        self.hex.setMaxLength(6)
        self.hex.setFixedHeight(parts.ROW_H)
        self.hex.setAccessibleName(tr("Hex colour"))
        self.hex.setFont(style.font(13, 400, mono=True))
        self.hex.setStyleSheet(
            f"QLineEdit {{ border: none; border-radius: 7px; padding: 0 8px 0 18px;"
            f" background: {parts.TRACK.name()}; color: #e9edf3; }}"
        )
        self.hex.textEdited.connect(self._on_hex)
        hash_sign = QLabel("#", self.hex)
        hash_sign.setFont(style.font(13, 400, mono=True))
        hash_sign.setStyleSheet(f"color: {parts.MUTED.name()}; background: transparent;")
        hash_sign.move(8, 6)
        self.swatch = QWidget(row)
        self.swatch.setFixedSize(parts.ROW_H, parts.ROW_H)
        line.addWidget(self.dropper)
        line.addWidget(self.hex, 1)
        line.addWidget(self.swatch)
        return row

    @property
    def tip_side(self) -> str:
        """"below" its button, its caret along its top, or "above" it.
        `MenuHost` sets it."""
        return self._tip_side

    @tip_side.setter
    def tip_side(self, side: str) -> None:
        self._tip_side = side
        self._set_margins()
        self.update()

    # -- what it shows -------------------------------------------------------

    @property
    def colour(self) -> str:
        return self._colour.name()

    def show_colour(self, colour: str, recent: tuple[str, ...] | None = None) -> None:
        """`colour` as the one in use, unless it is the one shown already
        (a grey would lose the hue it was dragged from). `recent` None
        leaves the recent colours as they are."""
        if QColor(colour) != self._colour:
            self._colour = QColor(colour)
            hue, saturation, value, _alpha = self._colour.getHsvF()
            if hue >= 0:
                self.hues.set_hue(hue)
            self.square.set_shade(self.hues.hue, saturation, value)
        self._show_hex()
        if recent is not None and recent != self._recent_shown:
            self._recent_shown = recent
            self._fill_recent(recent)

    def _show_hex(self) -> None:
        if not self.hex.hasFocus():
            self.hex.setText(self._colour.name()[1:].upper())
        self.swatch.setStyleSheet(f"background: {self._colour.name()}; border-radius: 7px;")

    def _fill_recent(self, recent: tuple[str, ...]) -> None:
        while self._recent.count():
            widget = self._recent.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        label = QLabel(tr("Recent"), self.recent_row)
        label.setFont(style.font(11, 400))
        label.setFixedWidth(42)
        label.setStyleSheet(f"color: {parts.MUTED.name()}; background: transparent;")
        self._recent.addWidget(label)
        self.recent_dots = [_RecentDot(colour, self.recent_row, self._on_recent) for colour in recent]
        for dot in self.recent_dots:
            self._recent.addWidget(dot)
        self._recent.addStretch(1)

    # -- picking -------------------------------------------------------------

    def _on_shade(self, saturation: float, value: float, done: bool) -> None:
        self._pick(QColor.fromHsvF(self.hues.hue, saturation, value), done)

    def _on_hue(self, hue: float, done: bool) -> None:
        saturation, value = self.square.saturation, self.square.value
        # A hue picked over a grey shows it: a grey has none to show.
        if saturation < 0.05:
            saturation = 0.73
        if value < 0.2:
            value = 0.96
        self.square.set_shade(hue, saturation, value)
        self._pick(QColor.fromHsvF(hue, saturation, value), done)

    def _on_hex(self, text: str) -> None:
        digits = "".join(char for char in text if char in _HEX_CHARS)[:6]
        if len(digits) == 6:
            self.show_colour("#" + digits.lower())
            self.colourPicked.emit(self.colour, True)

    def _on_recent(self, colour: str) -> None:
        self.show_colour(colour)
        self.colourPicked.emit(self.colour, True)

    def _pick(self, colour: QColor, done: bool) -> None:
        self._colour = colour
        self._show_hex()
        self.colourPicked.emit(self.colour, done)

    # -- shape ---------------------------------------------------------------

    def fit(self) -> None:
        self._set_margins()
        self.setFixedWidth(_WIDTH)
        self.layout().activate()
        self.setFixedHeight(self.layout().totalSizeHint().height())

    def _set_margins(self) -> None:
        below = self.tip_side != "above"
        self.layout().setContentsMargins(
            _PAD, _PAD + (_CARET if below else 0), _PAD, _PAD + (0 if below else _CARET)
        )

    def outline(self) -> QPainterPath:
        below = self.tip_side != "above"
        body = QRectF(self.rect()).adjusted(
            0.5, 0.5 + (_CARET if below else 0), -0.5, -0.5 - (0 if below else _CARET)
        )
        path = QPainterPath()
        path.addRoundedRect(body, 12, 12)
        x = max(18.0, min(self.caret_x, self.width() - 18.0))
        base, tip = (body.top() + 1, body.top() - _CARET) if below else (
            body.bottom() - 1, body.bottom() + _CARET
        )
        caret = QPainterPath(QPointF(x - _CARET, base))
        caret.lineTo(x, tip)
        caret.lineTo(x + _CARET, base)
        caret.closeSubpath()
        return path.united(caret)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor("#1e2229"))
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
        painter.drawPath(self.outline())
        painter.end()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        event.accept()


class _HexField(QLineEdit):
    """Six hex digits. Clicked into, all of them are chosen, so what is
    typed replaces them; done, the keys go back to the window."""

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            self.window().setFocus()
            event.accept()
            return
        super().keyPressEvent(event)


class _RecentDot(parts.DrawerButton):
    def __init__(self, colour: str, parent, on_pick):
        super().__init__(Choice(colour, tr("Recent colour {colour}", colour=colour)),
                         _DOT, _DOT, parent)
        self.colour = QColor(colour)
        self.clicked.connect(lambda: on_pick(colour))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self.colour)
        ring = QColor(255, 255, 255, 64 if self._hover < 0.5 else 160)
        painter.setPen(QPen(ring, 1))
        painter.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()
