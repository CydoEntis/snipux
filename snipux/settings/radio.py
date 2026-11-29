"""One choice out of several, each on a card that says what it does."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..design import tokens
from ..winchrome import _ui_font


class _RadioRing(QWidget):
    """The 15px ring with its 7px dot.

    Painted rather than stylesheet'd: a ring with a centred dot is two
    concentric circles, and the qradialgradient needed to fake that in CSS
    renders as a soft blob at this size.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._selected = False
        self.setFixedSize(tokens.WinMetric.RADIO_D, tokens.WinMetric.RADIO_D)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        metric = tokens.WinMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QColor(tokens.Color.ACCENT if self._selected else tokens.Win.RADIO_RING)
        painter.setPen(ring)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75))
        if self._selected:
            inset = (metric.RADIO_D - metric.RADIO_DOT) / 2
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.Color.ACCENT))
            painter.drawEllipse(
                QRectF(inset, inset, metric.RADIO_DOT, metric.RADIO_DOT)
            )
        painter.end()


class RadioCard(QPushButton):
    """One of the three mutually exclusive "After capture" behaviours.

    Cards rather than a checkbox: opening a review window is one of three
    real behaviours, and a checkbox hid the other two entirely.

    A QPushButton hosting a layout does not size itself from that layout --
    its own sizeHint is for a text label it does not have -- so the height
    is taken from the layout explicitly, or the card collapses to a sliver
    with its contents clipped away.
    """

    def __init__(self, label: str, note: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(
            tokens.WinMetric.CARD_PAD[1], tokens.WinMetric.CARD_PAD[0],
            tokens.WinMetric.CARD_PAD[1], tokens.WinMetric.CARD_PAD[0],
        )
        row.setSpacing(11)

        self._ring = _RadioRing()
        row.addWidget(self._ring, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setSpacing(3)
        self._title = QLabel(label)
        self._title.setFont(_ui_font(12.5, 500))
        text.addWidget(self._title)
        self._sub = None
        if note:
            self._sub = QLabel(note)
            self._sub.setFont(_ui_font(11.5, 400))
            self._sub.setWordWrap(True)
            self._sub.setStyleSheet(f"color: {tokens.Win.TEXT_NOTE}; background: transparent;")
            text.addWidget(self._sub)
        row.addLayout(text, 1)

        self.setAccessibleName(label)
        self.setAccessibleDescription(note)
        self.setMinimumHeight(row.sizeHint().height())
        self.toggled.connect(lambda _checked: self._refresh())
        self._refresh()

    def _refresh(self) -> None:
        selected = self.isChecked()
        self._ring.set_selected(selected)
        title_colour = tokens.Win.TEXT_PRIMARY if selected else tokens.Win.TEXT_BODY
        self._title.setStyleSheet(f"color: {title_colour}; background: transparent;")
        background = "#1e2229" if selected else "transparent"
        border = tokens.Win.CONTROL_BORDER_HOVER if selected else tokens.Win.SEGMENT_BORDER
        self.setStyleSheet(
            f"QPushButton {{ text-align: left; border-radius: 9px;"
            f" background: {background}; border: 1px solid {border}; }}"
            f"QPushButton:hover {{ background: {tokens.Win.ROW_HOVER}; }}"
            f"QPushButton:focus {{ border-color: {tokens.Win.ICON_IDLE}; }}"
        )


class RadioGroup(QButtonGroup):
    """The cards for `options`, `(value, label, note)` each, with `current`
    picked. `changed` fires for every card that goes on or off."""

    changed = pyqtSignal()

    def __init__(self, options, current: str, parent: QObject):
        super().__init__(parent)
        self.setExclusive(True)
        self.cards: dict[str, RadioCard] = {}
        for index, (value, label, note) in enumerate(options):
            card = RadioCard(label, note)
            card.setChecked(value == current)
            card.toggled.connect(self.changed)
            self.addButton(card, index)
            self.cards[value] = card

    def value(self) -> str:
        return list(self.cards)[self.checkedId()]

    def choose(self, value: str) -> None:
        self.cards[value].setChecked(True)
