"""The capture-mode popover.

docs/design/overlay-redesign.md's "Capture-mode popover" section is the
authority here, cross-checked against the reference's own `renderVals()`
(`menuUp = barTop > 300`, `cycleDelay`, `modes.map`) for anything the prose
leaves implicit -- e.g. that the chip's own label follows `st.mode`, not just
its "Region" construction default. The chip is a mode selector, not an action:
picking a row only records `OverlayWindow._capture_mode` and updates the
chip's label; `_dispatch_capture_mode` is what actually reads it back to drive
Window/Full screen picking.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QVBoxLayout

from snipux import design, glass
from snipux.toolbar import BarChrome

from .capturerows import _CaptureModeRow, _DelayRow, _MenuSeparator


class CaptureModePopover(BarChrome):
    """The overlay redesign's capture-mode popover: `tokens.CAPTURE_MODES`
    as a list of rows, a separator, then the delay row -- per
    docs/design/overlay-redesign.md's "Capture-mode popover" section.

    A real child widget of `OverlayWindow`, built the same way
    `FloatingBar`/`StylePopover` are -- opened and positioned by
    `OverlayWindow._toggle_capture_popover`, never painted in its own
    `paintEvent`. Picking a row only records the choice and closes the
    popover; Window and Full screen don't do anything past that
    yet -- they're separate tickets in the same arc `_bar`'s tool buttons
    already follow (see `OverlayWindow._on_tool_selected`'s docstring).
    """

    modeSelected = Signal(str)
    delayChanged = Signal(str)

    # The README gives this literal directly ("if bar top > 300px") rather
    # than as a tokens.Metric entry -- same convention FloatingBar's own
    # _TOP_MAX_FROM_BOTTOM already follows for a prose-only constant.
    _UP_THRESHOLD = 300

    # Same #1a1c18 BAR_BG already names, at the popover's own 97% rather
    # than the bar's 93% -- no tokens.Color entry carries that exact alpha,
    # so it's a local literal rather than a one-off *_ALPHA sibling added
    # for a single caller.
    _BG_ALPHA = 0.97

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        metric = design.tokens.Metric
        # Fixed, not just flowed from its rows' natural width -- the spec
        # gives the popover an exact "262px wide," and `reposition` below
        # positions off that same literal rather than a sizeHint that could
        # drift from what actually gets painted.
        self.setFixedWidth(metric.MENU_W)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            metric.MENU_PAD, metric.MENU_PAD, metric.MENU_PAD, metric.MENU_PAD
        )
        layout.setSpacing(0)

        self._mode: str = design.tokens.CAPTURE_MODES[0][0]
        self._delay: str = design.tokens.DELAYS[0]

        self._rows: dict[str, _CaptureModeRow] = {}
        for label, icon_name, note in design.tokens.CAPTURE_MODES:
            row = _CaptureModeRow(design.tokens.mode_label(label), icon_name, note, self)
            row.clicked.connect(lambda checked=False, m=label: self._on_row_clicked(m))
            self._rows[label] = row
            layout.addWidget(row)

        layout.addWidget(_MenuSeparator(self))

        self._delay_row = _DelayRow(self)
        self._delay_row.clicked.connect(self._on_delay_clicked)
        layout.addWidget(self._delay_row)

        self._select_row(self._mode)
        self._delay_row.set_value(self._delay)
        # The spec's width, unless a longer language's notes need more.
        rows = [*self._rows.values(), self._delay_row]
        widest = max(row.sizeHint().width() for row in rows)
        self.setFixedWidth(max(metric.MENU_W, widest + 2 * metric.MENU_PAD))

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def delay(self) -> str:
        return self._delay

    def set_mode(self, mode: str) -> None:
        """Mark `mode`'s row checked without emitting `modeSelected` or
        closing the popover -- for a future caller seeding the popover from
        elsewhere, mirroring the split `FloatingBar.set_active_tool` keeps
        from its own `_on_tool_clicked`.
        """
        self._mode = mode
        self._select_row(mode)

    def set_delay(self, delay: str) -> None:
        """Show `delay` without emitting `delayChanged` -- the chooser row
        sets the same delay, and this popover has to agree with it (#73).
        """
        if delay not in design.tokens.DELAYS:
            return
        self._delay = delay
        self._delay_row.set_value(delay)

    def _select_row(self, mode: str) -> None:
        for label, row in self._rows.items():
            row.set_selected(label == mode)

    def _on_row_clicked(self, mode: str) -> None:
        """Record `mode` and close the popover, per the spec's "picking a
        row records that mode and closes the popover." Modes past Region
        are separate tickets -- this never itself starts a window hover-
        highlight, only the recording.
        """
        self.set_mode(mode)
        self.modeSelected.emit(mode)
        self.hide()

    def _on_delay_clicked(self) -> None:
        """Cycle to the next `tokens.DELAYS` value, wrapping past the last
        back to the first -- per the spec's "Clicking cycles Off -> 3s ->
        5s -> 10s -> Off." Unlike a mode row, this leaves the popover open,
        mirroring the reference's own `cycleDelay`, which never touches
        `modeOpen`.
        """
        delays = design.tokens.DELAYS
        index = delays.index(self._delay)
        self._delay = delays[(index + 1) % len(delays)]
        self._delay_row.set_value(self._delay)
        self.delayChanged.emit(self._delay)

    def reposition(self, bar_geometry: QRect, bounds: QRectF) -> None:
        """Position the popover against `bar_geometry` (`FloatingBar`'s own
        geometry, already in this widget's parent's coordinate space), per
        the spec's rule: "if bar top > 300px, place the popover at
        bar_top - popover_height - 8; otherwise place it below the bar."
        Horizontally centred on the bar and clamped inside `bounds`,
        mirroring `OverlayWindow._reposition_tool_hint`'s own centring.

        `bounds` is the selection's own monitor, in parent coordinates --
        see `FloatingBar.reposition`, which this deliberately mirrors. The
        spec's "300px" is a distance from the top of the *screen* the user
        is looking at, so it is measured from `bounds.top()` rather than
        read as an absolute parent coordinate: a monitor mounted 201px down
        the virtual desktop would otherwise flip the popover upward 201px
        too early, into a gap no monitor displays.
        """
        metric = design.tokens.Metric
        width = self.width()
        height = self.sizeHint().height()

        center_x = bar_geometry.center().x()
        left = center_x - width / 2
        left = max(bounds.left(), min(left, bounds.right() - width))

        # Above only when the bar is low enough and the menu fits above it:
        # a tall menu over a bar near the top would otherwise be clamped down
        # onto the bar itself.
        above = bar_geometry.top() - height - metric.MENU_OFFSET
        if bar_geometry.top() - bounds.top() > self._UP_THRESHOLD and above >= bounds.top():
            top = above
        else:
            top = bar_geometry.bottom() + metric.MENU_OFFSET
        top = max(bounds.top(), min(top, bounds.bottom() - height))

        self.setGeometry(round(left), round(top), width, height)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = design.tokens.Metric
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        bg = QColor(design.tokens.Color.BAR_BG)
        bg.setAlphaF(self._BG_ALPHA)
        self.glass.paint(painter, glass.rounded(rect, metric.MENU_RADIUS), bg)

        # DIVIDER is the same #ffffff/12% pair the spec's popover border
        # uses -- reused rather than re-typed, the same precedent
        # FloatingBar._build_save_button sets for BAR_BORDER.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.color("DIVIDER"))
        painter.drawRoundedRect(rect, metric.MENU_RADIUS, metric.MENU_RADIUS)
        painter.end()
