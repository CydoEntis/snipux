"""An editor with no file open."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from .buttons import AccentButton
from .fonts import ui_font


def open_filter(label: str, suffixes: tuple[str, ...]) -> str:
    """A file dialog filter such as `Images (*.png *.jpg)`."""
    return f"{label} ({' '.join('*' + suffix for suffix in suffixes)})"


class _DropZone(QWidget):
    """The card in an empty editor: an accent outline over a faint
    accent wash while a file hovers over the window.
    """

    RADIUS = 14

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.active = False

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.active:
            wash = QColor(tokens.Color.ACCENT)
            wash.setAlphaF(0.06)
            edge = QColor(tokens.Color.ACCENT)
        else:
            wash = QColor(Qt.GlobalColor.transparent)
            edge = wash
        painter.setBrush(wash)
        painter.setPen(QPen(edge, 1.5) if self.active else Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.end()


class EmptyState(QWidget):
    """What an editor shows with no file open: what it is for, Open…, and
    a place to drop a file.

    It stands where the canvas would, on the same workspace gradient, so
    opening a file swaps one for the other rather than changing the
    window's shape. The window, not this widget, accepts the drop -- a
    file let go anywhere over it should open -- and tells this widget
    while one is hovering, so the drop zone can light up.
    """

    openRequested = Signal()

    _CARD_W = 440
    _PAD = 32
    _ICON = 30
    _ICON_WELL = 60

    def __init__(self, icon_name: str, heading: str, line: str, parent: QWidget | None = None):
        super().__init__(parent)
        win = tokens.Win
        self.card = _DropZone()
        self.card.setFixedWidth(self._CARD_W)
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.card, 0, Qt.AlignmentFlag.AlignCenter)

        self.heading = self._label(heading, ui_font(15, 600), win.TEXT_PRIMARY)
        self.line = self._label(line, ui_font(12.5, 400), win.TEXT_MUTED)
        self.open_button = AccentButton(tr("Open…"))
        self.open_button.clicked.connect(self.openRequested)
        shortcut = QKeySequence(QKeySequence.StandardKey.Open).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        self.hint = self._label(
            tr("or drop a file here  ·  {shortcut}", shortcut=shortcut), ui_font(11.5, 400), win.TEXT_FAINT
        )
        self._fill_card(self._icon_well(icon_name))

    def _fill_card(self, well: QLabel) -> None:
        centred = Qt.AlignmentFlag.AlignHCenter
        column = QVBoxLayout(self.card)
        column.setContentsMargins(self._PAD, 34, self._PAD, 30)
        column.setSpacing(0)
        column.setAlignment(centred)
        column.addWidget(well, 0, centred)
        column.addSpacing(18)
        column.addWidget(self.heading)
        column.addSpacing(6)
        column.addWidget(self.line)
        column.addSpacing(22)
        column.addWidget(self.open_button, 0, centred)
        column.addSpacing(12)
        column.addWidget(self.hint)

    def _icon_well(self, icon_name: str) -> QLabel:
        win = tokens.Win
        well = QLabel()
        well.setFixedSize(self._ICON_WELL, self._ICON_WELL)
        well.setAlignment(Qt.AlignmentFlag.AlignCenter)
        well.setPixmap(
            design.icon(icon_name, win.ICON_IDLE).pixmap(QSize(self._ICON, self._ICON))
        )
        well.setStyleSheet(
            f"background: {win.CONTROL_BG}; border: 1px solid {win.CONTROL_BORDER};"
            f" border-radius: {self._ICON_WELL // 2}px;"
        )
        return well

    @staticmethod
    def _label(text: str, font: QFont, colour: str) -> QLabel:
        label = QLabel(text)
        label.setFont(font)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        label.setStyleSheet(f"color: {colour}; background: transparent;")
        # Centred in its column a label that wraps is given one line's room,
        # and a heading that needs two lost the top of both.
        label.setFixedWidth(EmptyState._CARD_W - 2 * EmptyState._PAD)
        label.setMinimumHeight(label.heightForWidth(label.width()))
        return label

    @property
    def drag_active(self) -> bool:
        return self.card.active

    def set_drag_active(self, active: bool) -> None:
        self.card.active = active
        self.card.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        _kind, (cx, cy), radius, stops = tokens.Gradient.WORKSPACE
        gradient = QRadialGradient(self.width() * cx, self.height() * cy, self.width() * radius)
        for position, colour in stops:
            gradient.setColorAt(position, QColor(colour))
        painter.fillRect(self.rect(), gradient)
        painter.end()
