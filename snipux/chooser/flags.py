"""The flag well's switches."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter

from snipux import design
from snipux.design import tokens

from .painting import chooser_font, draw_icon, text_advance
from .surface import _Surface


class _Flag(_Surface):
    """A switch in the flag well.

    Armed is the soft accent on an 18% accent wash, so the row's one bright
    thing is always a live state. Unavailable is greyed and inert, and still
    hoverable, so why it cannot be used has somewhere to be read.
    """

    def __init__(self, glyph: str, parent=None):
        super().__init__(parent)
        self._glyph = glyph
        self._armed = False
        self._available = True
        self.setFixedHeight(tokens.BarMetric.BTN)

    @property
    def hint_glyph(self) -> str:
        return self._glyph

    def is_armed(self) -> bool:
        return self._armed

    def set_armed(self, armed: bool) -> None:
        self._armed = bool(armed)
        self.update()

    def is_available(self) -> bool:
        return self._available

    def set_available(self, available: bool) -> None:
        self._available = bool(available)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self._available
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def _foreground(self) -> QColor:
        if not self._available:
            return design.bar_color("TOOL_DISABLED_FG")
        return design.bar_color("ACCENT_SOFT" if self._armed else "FLAG_OFF_FG")

    def _paint_ground(self, painter: QPainter) -> None:
        if not self._available:
            return
        if self._armed:
            fill = design.bar_color("ACCENT_WASH")
        elif self._hovered:
            fill = design.bar_color("CONTROL_HOVER_BG")
        else:
            return
        radius = tokens.BarMetric.WELL_BTN_RADIUS
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)


class _SwitchFlag(_Flag):
    """A flag that is on or off, and a click flips it."""

    toggled = pyqtSignal(bool)

    def __init__(self, glyph: str, hints: dict[bool, str], parent=None):
        super().__init__(glyph, parent)
        self._hints = hints
        self._reason = ""
        self.setFixedWidth(tokens.BarMetric.BTN)

    def set_unavailable_reason(self, reason: str) -> None:
        self._reason = reason

    def explanation(self) -> str:
        """What it does while it is set as it is, or why it cannot be used."""
        return self._hints[self._armed] if self._available else self._reason

    def mouseReleaseEvent(self, event) -> None:
        if self._available and self._released_inside(event):
            self._armed = not self._armed
            self.update()
            self.toggled.emit(self._armed)

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter)
        offset = (metric.BTN - metric.ICON) / 2
        draw_icon(painter, self._glyph, self._foreground(), offset, offset, metric.ICON)
        painter.end()


class _HideFlag(_SwitchFlag):
    """Hide sensitive: black out passwords, keys and card numbers.

    The eye with a strike, never the droplet. The droplet is the blur tool's
    glyph and says "I will smudge this by hand"; this says the app finds and
    masks it.
    """

    def __init__(self, parent=None):
        super().__init__(tokens.HIDE_SENSITIVE_GLYPH, tokens.HIDE_SENSITIVE_HINT, parent)


class _CursorFlag(_SwitchFlag):
    """Record the pointer, or leave it out. The record side's own flag,
    where Hide sensitive is the stills side's.

    On the row rather than only in Settings for the reason
    docs/design/pre-snip-chooser.md gives for the Last-region preference:
    "a preference nobody finds is a preference nobody has", and the row is
    where the decision is already being made. Settings keeps the switch --
    this writes the same stored value, so the two are never out of step.

    Greyed rather than hidden where the platform cannot honour it
    (`Platform.records_cursor`), carrying its reason: a control that
    silently does nothing is what Settings had, and it reads as the app
    being broken rather than the platform being limited.
    """

    def __init__(self, parent=None):
        super().__init__(tokens.RECORD_CURSOR_GLYPH, tokens.RECORD_CURSOR_HINT, parent)


class _DelayFlag(_Flag):
    """Delay: a click advances through `tokens.DELAYS`. It shows its value
    only when one is set -- a countdown is the thing here that can surprise
    you, so it earns width exactly when it is armed.
    """

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__("timer", parent)
        self._value = ""
        self.set_value("")

    @property
    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        metric = tokens.BarMetric
        self._value = value
        width = 2 * metric.FLAG_PAD_H + metric.ICON
        if value:
            width += metric.FLAG_GAP + text_advance(value, tokens.BarFont.DELAY, mono=True)
        self.setFixedWidth(width)
        self.set_armed(bool(value))

    def mouseReleaseEvent(self, event) -> None:
        if self._released_inside(event):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter)
        foreground = self._foreground()
        draw_icon(
            painter, self._glyph, foreground,
            metric.FLAG_PAD_H, (self.height() - metric.ICON) / 2, metric.ICON,
        )
        if self._value:
            x = metric.FLAG_PAD_H + metric.ICON + metric.FLAG_GAP
            painter.setFont(chooser_font(tokens.BarFont.DELAY, mono=True))
            painter.setPen(foreground)
            painter.drawText(
                QRectF(x, 0, self.width() - x, self.height()),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                self._value,
            )
        painter.end()
