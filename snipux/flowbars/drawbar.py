"""The bar while drawing on the screen: done, the tools, the colours, whether
marks fade, and clear."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import design, glass
from snipux.design import tokens
from snipux.i18n import tr

from .actionbutton import _ActionButton
from .buttons import _Divider, _IconButton
from .labelled import _IconTextButton, _TextButton
from .painting import paint_bar_glass

_FADES = tr("Marks fade a few seconds after they are drawn. Click to keep them.")
_STAYS = tr("Marks stay until you clear them. Click to have them fade.")


class _Swatch(_IconButton):
    """One ink colour, ringed while it is the one drawn with."""

    def __init__(self, name: str, hex_colour: str, key: str, parent: QWidget):
        # An icon button for its click and its active state; the glyph is
        # never painted.
        super().__init__("close", parent)
        self.hex_colour = hex_colour
        self.setToolTip(f"{name} — {key}")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = tokens.BarMetric
        inset = (self.width() - metric.SWATCH_H) / 2
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        if self._active:
            painter.setPen(QPen(design.bar_color("SWATCH_RING"), metric.SWATCH_RING))
            radius = metric.SWATCH_RADIUS
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
            gap = metric.SWATCH_RING + metric.SWATCH_RING_GAP
            rect = rect.adjusted(gap, gap, -gap, -gap)
        painter.setPen(QPen(design.bar_color("SWATCH_BORDER"), 1))
        painter.setBrush(QColor(self.hex_colour))
        painter.drawRoundedRect(rect, metric.SWATCH_RADIUS - 2, metric.SWATCH_RADIUS - 2)
        painter.end()


class DrawBar(QWidget):
    """A child of one monitor's drawing window, not a window of its own:
    where a separate one went, and whether it stayed above a fullscreen
    window, is the compositor's to say on Wayland.

    Its controls take no focus, so the keyboard stays the drawing's.
    """

    doneClicked = Signal()
    toolChosen = Signal(str)
    colourChosen = Signal(str)
    fadeToggled = Signal(bool)
    clearClicked = Signal()

    def __init__(self, tools: tuple[str, ...], parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.glass = glass.Glass(self)
        self._fades = True
        self.tool_buttons: dict[str, _IconButton] = {}
        self.swatches: list[_Swatch] = []
        self._build(tools)

    def show_tool(self, tool: str) -> None:
        for name, button in self.tool_buttons.items():
            button.set_active(name == tool)

    def show_colour(self, hex_colour: str) -> None:
        for swatch in self.swatches:
            swatch.set_active(swatch.hex_colour == hex_colour)

    def show_fades(self, fades: bool) -> None:
        self._fades = fades
        self.fade_button.set_content("timer", tr("Fade: on") if fades else tr("Fade: off"))
        self.fade_button.setToolTip(_FADES if fades else _STAYS)
        self.adjustSize()

    def _build(self, tools: tuple[str, ...]) -> None:
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GAP)
        self.done_button = _ActionButton(tr("Done"), shortcut="Esc", parent=self)
        self.done_button.clicked.connect(self.doneClicked)
        self.fade_button = _IconTextButton("timer", tr("Fade: on"), self)
        self.fade_button.clicked.connect(lambda: self.fadeToggled.emit(not self._fades))
        self.clear_button = _TextButton(tr("Clear"), self)
        self.clear_button.clicked.connect(self.clearClicked)
        for widget in (
            self.done_button, _Divider(self), *self._tool_row(tools), _Divider(self),
            *self._swatch_row(), _Divider(self), self.fade_button, self.clear_button,
        ):
            layout.addWidget(widget)
        self.setFixedHeight(metric.ROW_H)
        self.show_fades(True)

    def _tool_row(self, tools: tuple[str, ...]) -> list[QWidget]:
        keys = {tool: key for key, tool in tokens.SHORTCUTS.items()}
        for tool in tools:
            button = _IconButton(tokens.TOOL_GLYPHS.get(tool, tool), self)
            button.setToolTip(f"{tokens.TOOL_NAMES[tool]} — {keys[tool]}")
            button.clicked.connect(lambda tool=tool: self.toolChosen.emit(tool))
            self.tool_buttons[tool] = button
        return list(self.tool_buttons.values())

    def _swatch_row(self) -> list[QWidget]:
        for number, (name, hex_colour) in enumerate(tokens.INK_SWATCHES, 1):
            swatch = _Swatch(tokens.colour_name(name), hex_colour, str(number), self)
            swatch.clicked.connect(
                lambda hex_colour=hex_colour: self.colourChosen.emit(hex_colour)
            )
            self.swatches.append(swatch)
        return list(self.swatches)

    def mousePressEvent(self, event) -> None:
        # Between its controls, or the drawing behind it would start a mark.
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_bar_glass(
            painter, self.glass, rect, tokens.FlowMetric.RADIUS, live=False
        )
        painter.end()
