"""A button's name and key, a quarter of a second after the pointer arrives.

Qt's own tooltips do not reliably appear over an always-on-top frameless
window, and cannot show a key apart from the name.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import style
from .screens import screen_of

_PAD_H, _PAD_V, _KEY_GAP = 8, 4, 8
_NAME = "snipux-rail-tip"


class Tip(QWidget):
    def __init__(self, parent: QWidget | None, top_level: bool):
        super().__init__(parent)
        if top_level:
            self.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setObjectName(_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.text = self.key = ""

    def set_content(self, text: str, key: str) -> None:
        self.text, self.key = text, key
        name = QFontMetricsF(style.font(12))
        wide = name.horizontalAdvance(text)
        if key:
            wide += _KEY_GAP + QFontMetricsF(style.font(11, mono=True)).horizontalAdvance(key)
        self.resize(round(wide) + 2 * _PAD_H + 1, round(name.height()) + 2 * _PAD_V)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour("tip"))
        painter.setPen(QPen(style.colour("menu_ring"), 1))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 6, 6)
        centred = Qt.AlignmentFlag.AlignVCenter
        inner = self.rect().adjusted(_PAD_H, 0, -_PAD_H, 0)
        painter.setFont(style.font(12))
        painter.setPen(style.colour("text"))
        painter.drawText(inner, centred, self.text)
        if self.key:
            painter.setFont(style.font(11, mono=True))
            painter.setPen(style.colour("tip_key"))
            painter.drawText(inner, centred | Qt.AlignmentFlag.AlignRight, self.key)
        painter.end()


def schedule(button: QWidget) -> None:
    """Show `button`'s tip after the delay, unless the pointer leaves first."""
    if not button.tip_text:
        return
    timer = getattr(button, "_tip_timer", None)
    if timer is None:
        timer = button._tip_timer = QTimer(button)
        timer.setSingleShot(True)
        timer.setInterval(style.Metric.TIP_DELAY_MS)
        # A slot on a child of the button, so nothing outlives it.
        timer.timeout.connect(_Show(button).run)
    timer.start()


def show_now(button: QWidget) -> Tip | None:
    """Put the tip up at once. None where there is nothing to say, or the
    button's own menu is where it would go."""
    if not button.tip_text or getattr(button, "is_open", False):
        return None
    tip = getattr(button, "_tip", None)
    if tip is None:
        host = button.window()
        # A bar that is a window of its own has no room inside it for a tip.
        top_level = host.height() < 4 * button.height()
        tip = button._tip = Tip(button if top_level else host, top_level)
    tip.set_content(button.tip_text, button.tip_key)
    tip.move(_position(button, tip))
    tip.show()
    tip.raise_()
    return tip


def hide(button: QWidget) -> None:
    timer = getattr(button, "_tip_timer", None)
    if timer is not None:
        timer.stop()
    tip = getattr(button, "_tip", None)
    if tip is not None:
        tip.hide()


def refresh(button: QWidget) -> None:
    """The words changed, perhaps with the pointer still on the button."""
    tip = getattr(button, "_tip", None)
    if tip is not None and not tip.isHidden():
        show_now(button)


class _Show(QWidget):
    """The timer's slot: a child of the button, so it goes when it does."""

    def __init__(self, button: QWidget):
        super().__init__(button)
        self.hide()

    def run(self) -> None:
        show_now(self.parentWidget())


def _side(button: QWidget) -> str:
    widget = button.parentWidget()
    while widget is not None:
        side = getattr(widget, "tip_side", None)
        if side is not None:
            return side
        widget = widget.parentWidget()
    return "above"


def _position(button: QWidget, tip: Tip) -> QPoint:
    """Centred above or below the button, flipped where there is no room, in
    the tip's own coordinates."""
    gap = style.Metric.TIP_GAP
    if tip.isWindow():
        area = screen_of(button).availableGeometry()
        anchor = QRect(button.mapToGlobal(QPoint(0, 0)), button.size())
    else:
        area = tip.parentWidget().rect()
        anchor = QRect(button.mapTo(tip.parentWidget(), QPoint(0, 0)), button.size())
    above = anchor.top() - gap - tip.height()
    below = anchor.bottom() + 1 + gap
    y = above if _side(button) == "above" else below
    if y < area.top():
        y = below
    elif y + tip.height() > area.bottom():
        y = above
    x = anchor.center().x() - tip.width() // 2
    x = max(area.left() + 2, min(x, area.right() - tip.width() - 2))
    return QPoint(x, y)
