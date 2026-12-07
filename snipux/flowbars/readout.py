"""A bar's mono text: the clock, the size, the summary."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from snipux import design
from snipux.design import tokens

from .painting import flow_font


class _Readout(QLabel):
    """A mono readout: the clock, the size, the summary chip."""

    def __init__(self, parent: QWidget | None = None, *, token: str = "ROW_IDLE_FG"):
        super().__init__(parent)
        self._token = token
        self._wash: str | None = None
        self.setFont(flow_font(12.5, 600, mono=True))
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._apply()

    def set_token(self, token: str) -> None:
        self._token = token
        self._apply()

    def set_wash(self, token: str | None) -> None:
        """A tinted plate behind the text, or None for bare text.

        The live clock reads on a red wash because red is what says "live"
        in this design; the same readout with no wash is the finished
        recording's summary, which is over and should not.
        """
        self._wash = token
        self._apply()

    def _apply(self) -> None:
        rules = [f"color: {design.flow_color(self._token).name()};"]
        if self._wash:
            wash = design.flow_color(self._wash)
            rules.append(
                f"background: rgba({wash.red()}, {wash.green()}, "
                f"{wash.blue()}, {wash.alphaF():.2f});"
            )
            rules.append(f"border-radius: {tokens.FlowMetric.BTN_RADIUS}px;")
            rules.append("padding: 0px 8px;")
        self.setStyleSheet(" ".join(rules))
