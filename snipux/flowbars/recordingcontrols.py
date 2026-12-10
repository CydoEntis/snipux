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
from .labelled import _DelayButton, _IconTextButton, _LabelledIcon, _TextButton
from .painting import paint_bar_glass
from .readout import _Readout


class RecordingControls(QWidget):
    """Every control any state of the bar shows, in its order, on the bar's
    own surface. Which are up, and what they say, is `RecordingBar`'s."""

    def __init__(self, parent: QWidget | None = None):
        # Parentless and always-on-top by default: this is a HUD standing in
        # for a window, the same shape `DelayCountdown` and the old
        # the pill this replaces used.
        super().__init__(parent)
        # `Tool`, not a plain top-level. Without it the window manager
        # treats this as an ordinary window and will not stage it above the
        # overlay's fullscreen one -- the bar is created, placed and shown,
        # and never seen. Measured: two bare windows with these flags do
        # stack correctly and two without the Tool flag do not, which is
        # why `RegionFrame`'s strips were visible all along and this was
        # not. It also keeps the bar out of the task switcher, which is
        # right for a HUD.
        #
        # A window of its own only without a parent. Where the compositor
        # will not let an app place its own window (Wayland), `app` puts
        # the ready bar inside the overlay instead, as the stills bar is.
        if parent is None:
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
        # Shown without stealing focus: the overlay underneath owns the
        # keyboard while a recording is armed (Enter starts it, Esc
        # cancels), and a bar that took focus would break both.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # A top-level window has no parent to find the frozen frame through,
        # so the caller names the overlay while one is up behind this bar
        # (`set_backdrop_host`).
        self.glass = glass.Glass(self)
        self._build_layout()
        self._build_head()
        self._action_divider = self._add_divider()
        self._build_settings()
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

    def _build_settings(self) -> None:
        # What Stop will do with the recording, named: the one decision on
        # this bar a glyph alone would leave the user guessing at. Its own
        # control rather than a caret on Record, so pressing Record never
        # risks landing on the menu instead.
        self._destination_chip = _LabelledIcon("copy", tr("Copy"), self)
        self._layout.addWidget(self._destination_chip)

        # A glyph and a notch, not the spec's labelled "System ⌄" chip. The
        # three sources have three glyphs -- speaker, mic, struck speaker --
        # so the glyph does answer "which", and the tooltip names it. The
        # label cost the bar its widest slot for a decision made now and
        # then, and on Linux, which has no audio route at all, it spent it
        # on a greyed word that could never change.
        self._audio = _IconButton("mute", self)
        self._audio.set_notch(True)
        self._layout.addWidget(self._audio)

        # The camera bubble, the same shape as audio: a glyph that says on
        # or off, a notch, and the camera's name in the tooltip.
        self._camera = _IconButton("camcorderOff", self)
        self._camera.set_notch(True)
        self._layout.addWidget(self._camera)

        self._delay = _DelayButton(self)
        self._delay.set_notch(True)
        self._layout.addWidget(self._delay)

        self._summary = _Readout(self, token="ROW_NOTE_FG")
        self._layout.addWidget(self._summary)

    def _build_ways_out(self) -> None:
        # A word, not a cross. The spec spells Cancel out, and at this
        # stage nothing has happened yet -- an X beside a Record button
        # reads as "close the bar", which is not what it does.
        self._cancel = _TextButton(tr("Cancel"), self)
        self._layout.addWidget(self._cancel)

        self._discard = _IconButton("trash", self)
        self._layout.addWidget(self._discard)

    def set_backdrop_host(self, host: QWidget | None) -> None:
        """Be glass over `host`'s frozen frame -- the overlay, while the
        ready stage keeps it up -- or, with None, over nothing this process
        painted: the live desktop, once the overlay has gone.
        """
        self.glass.set_host(host)
        self.update()

    def _show_only(self, names: Iterable[str]) -> None:
        shown = set(names)
        for group in self._groups().values():
            for name, widget in group.items():
                widget.setVisible(name in shown)

        # A divider earns its place only when there is something on both
        # sides of it; two dividers with nothing between them is how a bar
        # ends up looking broken in one state and fine in every other.
        head, middle, tail = (not shown.isdisjoint(group) for group in self._groups().values())
        # With the middle empty the two would meet -- the countdown's
        # "Starting in 3 | | Cancel" -- so the head's gives way to the tail's.
        self._action_divider.setVisible(head and middle)
        self._tail_divider.setVisible(tail and (head or middle))

        self.adjustSize()

    def _groups(self) -> dict[str, dict[str, QWidget]]:
        """The controls by name, in the groups the dividers part."""
        return {
            "head": {"action": self._action, "clock": self._clock, "pause": self._pause},
            "middle": {
                "destination": self._destination_chip,
                "audio": self._audio,
                "camera": self._camera,
                "delay": self._delay,
                "summary": self._summary,
            },
            "tail": {"cancel": self._cancel, "discard": self._discard},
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
