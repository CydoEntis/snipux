"""What hangs under the bar while the style popover is closed: the active
tool's name and what it does. It used to lead the colour-and-stroke tray, and
it is the part of that tray that was always worth having up."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from snipux import design, glass

from .chrome import BarChrome
from .tools import FAMILY_TOOLTIP_TAILS, _tool_label, family_of, tool_glyph, tool_key


class _ToolPill(QWidget):
    """The tool hint strip's pill: a static (non-clickable) pill naming
    the active tool -- glyph + label, per the old tray spec's "Active-tool
    pill" bullet. A plain QWidget, not a QPushButton: nothing here is clickable,
    only its translucent fill and its two child QLabels change when the
    tool does.
    """

    # Not a tokens.Color entry -- no other control in the design uses this
    # exact 8% white fill, so it lives here as a class constant the same
    # way FloatingBar's own _TOP_MAX_FROM_BOTTOM keeps a README literal
    # that isn't a token.
    _BG_ALPHA = 0.08
    _RADIUS = 8
    _ICON_SIZE = 14

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Padding "3/9/3/6" per the spec -- CSS top/right/bottom/left --
        # asymmetric because the glyph sits close to the pill's own rounded
        # left edge while the label needs more room on the right.
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 3, 9, 3)
        layout.setSpacing(6)

        self._icon_label = QLabel(self)
        layout.addWidget(self._icon_label)

        self._text_label = QLabel(self)
        font = QFont(design.font_families().ui)
        size, weight = design.tokens.Font.TRAY_LABEL
        font.setPixelSize(round(size))
        font.setWeight(QFont.Weight(weight))
        self._text_label.setFont(font)
        self._text_label.setStyleSheet(f"color: {design.color('TEXT_PRIMARY').name()};")
        layout.addWidget(self._text_label)

    def set_tool(self, tool: str) -> None:
        pixmap = design.icon(tool_glyph(tool), design.color("TEXT_PRIMARY")).pixmap(
            self._ICON_SIZE, self._ICON_SIZE
        )
        self._icon_label.setPixmap(pixmap)
        self._text_label.setText(_tool_label(tool))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor("#ffffff")
        bg.setAlphaF(self._BG_ALPHA)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(self.rect()), self._RADIUS, self._RADIUS)
        painter.end()


class ToolHintStrip(BarChrome):
    """Names the active tool and says what it does.

    A glyph is not self-explanatory at 15px and a tooltip is a hover away
    at best: when only the old colour tray named a tool, the eraser -- with
    nothing to configure -- was the one tool nobody could identify. The
    strip is up for every tool whenever the bar is and the style popover is
    not: the pill, and the hint from `tokens.TOOL_HINTS`.
    """

    _BG_ALPHA = 0.93
    _RADIUS = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 12, 6)
        layout.setSpacing(9)

        self._pill = _ToolPill(self)
        layout.addWidget(self._pill)

        self._hint = QLabel(self)
        font = QFont(design.font_families().ui)
        size, weight = design.tokens.Font.TRAY_HINT
        font.setPixelSize(round(size))
        font.setWeight(QFont.Weight(weight))
        self._hint.setFont(font)
        self._hint.setStyleSheet(f"color: {design.color('TEXT_MUTED').name()};")
        layout.addWidget(self._hint)

        # The key that reaches the tool, as Qt's tooltip used to say.
        self._key = QLabel(self)
        self._key.setFont(font)
        self._key.setStyleSheet(f"color: {design.color('TEXT_PRIMARY').name()};")
        layout.addWidget(self._key)

    def set_tool(self, tool: str, *, hovered: bool = False) -> None:
        """Name `tool`. `hovered` is for a slot under the pointer, which also
        says what another click on it does."""
        self._pill.set_tool(tool)
        self._pill.show()
        hint = design.tokens.TOOL_HINTS.get(tool, "")
        family = family_of(tool)
        if hovered and family is not None:
            hint = f"{hint} · {FAMILY_TOOLTIP_TAILS[family]}"
        self._hint.setText(hint)
        self._key.setText(tool_key(tool))
        self._key.setVisible(bool(self._key.text()))
        # The pill's new width reaches this layout only on the next pass of
        # the event loop, and the host asks for `sizeHint` before that: the
        # hint lost its last letter to the previous tool's shorter name.
        self._pill.updateGeometry()
        self.layout().invalidate()

    def set_description(self, text: str) -> None:
        """Say what a control that is not a tool does."""
        self._pill.hide()
        self._key.hide()
        self._hint.setText(text)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = design.color("BAR_BG")
        bg.setAlphaF(self._BG_ALPHA)
        self.glass.paint(painter, glass.rounded(QRectF(self.rect()), self._RADIUS), bg)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.color("BAR_BORDER"))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self._RADIUS, self._RADIUS
        )
        painter.end()
