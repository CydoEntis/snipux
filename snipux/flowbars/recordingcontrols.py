"""What the recording bar is made of."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux import glass
from snipux.design import tokens
from snipux.i18n import tr

from .actionbutton import _ActionButton
from .buttons import _Divider, _IconButton
from .labelled import _IconTextButton
from .painting import paint_bar_glass
from .readout import _Readout


class RecordingControls(QWidget):
    """Every control any state of the bar shows, in its order, on the bar's
    own surface. Which are up, and what they say, is `RecordingBar`'s."""

    def __init__(self, parent: QWidget | None = None):
        # Parentless and always-on-top by default: this is a HUD standing in
        # for a window.
        super().__init__(parent)
        # `Tool`, not a plain top-level. Without it the window manager
        # treats this as an ordinary window and will not stage it above the
        # overlay's fullscreen one -- the bar is created, placed and shown,
        # and never seen. Measured: two bare windows with these flags do
        # stack correctly and two without the Tool flag do not, which is
        # why `RegionFrame`'s strips were visible all along and this was
        # not. It also keeps the bar out of the task switcher, which is
        # right for a HUD.
        if parent is None:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
        # Shown without stealing focus from what is being recorded.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.glass = glass.Glass(self)
        self._build_layout()
        self._build_head()
        self._action_divider = self._add_divider()
        self._build_readouts()
        self._tail_divider = self._add_divider()
        self._build_ways_out()

    def _build_layout(self) -> None:
        # ROW_H is "6 pad + 28 control + 6 pad + 2x1px border", so the
        # vertical margin carries the border's pixel as well as the pad --
        # otherwise the bar comes out 40 tall against a token that says 42,
        # and every placement measured from it is two pixels wrong.
        metric = tokens.FlowMetric
        border = (metric.ROW_H - metric.BTN - 2 * metric.PAD) // 2
        self._layout = layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.PAD, metric.PAD + border, metric.PAD, metric.PAD + border
        )
        layout.setSpacing(metric.GAP)
        self.setFixedHeight(metric.ROW_H)

    def _add_divider(self) -> _Divider:
        divider = _Divider(self)
        metric = tokens.FlowMetric
        self._layout.addSpacing(metric.GROUP_GAP - metric.GAP)
        self._layout.addWidget(divider)
        self._layout.addSpacing(metric.GROUP_GAP - metric.GAP)
        return divider

    def _build_head(self) -> None:
        # The clock is added first and so sits to the LEFT of the action,
        # which is the handoff's own layout for the live stage ("clock ->
        # Stop") and the one place the bar departs from the package's rule 3.
        # It is safe because the clock is mono: 0:09 -> 0:10 is the same
        # width, so Stop does not shuffle every second. It moves once, at
        # 9:59.
        self._clock = _Readout(self, token="REC_CLOCK")
        self._layout.addWidget(self._clock)

        self._action = _ActionButton(tr("Record"), glyph="circle", parent=self)
        self._layout.addWidget(self._action)

        # Beside Stop, live state only -- see `RecordingBar`'s Pause note.
        self._pause = _IconTextButton("pause", tr("Pause"), self)
        self._layout.addWidget(self._pause)

    def _build_readouts(self) -> None:
        # What is being recorded, not a choice: the source is read when the
        # recorder starts, so a menu here would change nothing it records.
        self._audio = _IconButton("mute", self)
        self._audio.set_readout(True)
        self._layout.addWidget(self._audio)

        self._summary = _Readout(self, token="ROW_NOTE_FG")
        self._layout.addWidget(self._summary)

    def _build_ways_out(self) -> None:
        self._discard = _IconButton("trash", self)
        self._layout.addWidget(self._discard)

    def _show_only(self, names: Iterable[str]) -> None:
        shown = set(names)
        for group in self._groups().values():
            for name, widget in group.items():
                widget.setVisible(name in shown)

        # A divider earns its place only when there is something on both
        # sides of it; two dividers with nothing between them is how a bar
        # ends up looking broken in one state and fine in every other.
        head, middle, tail = (not shown.isdisjoint(group) for group in self._groups().values())
        # With the middle empty the two would meet, so the head's gives way
        # to the tail's.
        self._action_divider.setVisible(head and middle)
        self._tail_divider.setVisible(tail and (head or middle))

        self.adjustSize()

    def _groups(self) -> dict[str, dict[str, QWidget]]:
        """The controls by name, in the groups the dividers part."""
        return {
            "head": {"action": self._action, "clock": self._clock, "pause": self._pause},
            "middle": {"audio": self._audio, "summary": self._summary},
            "tail": {"discard": self._discard},
        }

    def _is_filming(self) -> bool:
        raise NotImplementedError

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        paint_bar_glass(
            painter, self.glass, rect, tokens.FlowMetric.RADIUS,
            live=self._is_filming(),
        )
        painter.end()
