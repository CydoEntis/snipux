"""The row itself."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QHBoxLayout

from snipux import design
from snipux.design import tokens

from .controls import _DestinationButton, _Divider, _KindButton, _ModeChip, _Well
from .docked import paint_docked
from .flags import _CursorFlag, _DelayFlag, _HideFlag
from .surface import _Surface


class ChooserRow(_Surface):
    """The row: kind, mode, a divider, destination, flags.

    Square top corners, 12px bottom corners and no top border, so it hangs
    from the monitor's edge -- the visual claim that it belongs to this
    monitor. The fill is 94% alpha over a blur of the frame behind it
    (`snipux.glass`), and every control on it is opaque.

    A press anywhere on it, gaps included, is still a press on the row
    (`_Surface`), and its background keeps an ordinary arrow while the
    frozen frame around it is a crosshair.
    """

    def __init__(self, parent=None):
        super().__init__(parent, clickable=False)
        metric = tokens.BarMetric
        # Only matters where the row is a window of its own -- a test's, with
        # no host -- so that what is under its translucent fill shows.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QHBoxLayout(self)
        edge = metric.BORDER + metric.PAD
        # Height is ROW_H and the controls centre in it. The wells are 32px,
        # which the handoff's 6 + 28 + 6 does not leave room for; centring
        # keeps the row at ROW_H and the 28px controls at its 6px padding.
        layout.setContentsMargins(edge, 0, edge, metric.BORDER)
        layout.setSpacing(metric.GAP)

        self.stills = _KindButton("stills")
        self.record = _KindButton("record")
        self.kind_well = _Well(self.stills, self.record, parent=self)
        self.mode_chip = _ModeChip(self)
        self.divider = _Divider(self)
        self.destination = _DestinationButton(self)
        self.hide_flag = _HideFlag()
        self.cursor_flag = _CursorFlag()
        self.delay_flag = _DelayFlag()
        self.flag_well = _Well(
            self.hide_flag, self.cursor_flag, self.delay_flag, parent=self
        )
        for widget in (
            self.kind_well, self.mode_chip, self.divider, self.destination, self.flag_well
        ):
            layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(metric.SHADOW_BLUR)
        shadow.setOffset(0, metric.SHADOW_DY)
        shadow.setColor(design.bar_color("SHADOW"))
        self.setGraphicsEffect(shadow)
        self.refit()

    def refit(self) -> None:
        """Size the row to its controls, now.

        Synchronous on purpose: a control that changes width (the chip's
        label, Delay's value, Hide sensitive leaving on the record side)
        would otherwise resize the row only on Qt's next layout pass, and the
        row would be centred on its old width until then.
        """
        for well in (self.kind_well, self.flag_well):
            well.layout().activate()
        layout = self.layout()
        layout.invalidate()
        self.setFixedSize(layout.sizeHint().width(), tokens.BarMetric.ROW_H)
        layout.activate()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_docked(
            painter, self, tokens.BarMetric.RADIUS_DOCKED,
            design.bar_color("BAR_BG"), design.bar_color("BAR_BORDER"),
        )
        painter.end()
