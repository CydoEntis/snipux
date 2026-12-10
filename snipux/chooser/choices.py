"""What has been chosen for the next snip, and what can be."""

from __future__ import annotations

from PySide6.QtCore import QSizeF

from snipux.design import tokens

from .destinations import after_display, destinations, is_destination
from .modes import MODE_GLYPHS

_FIRST_MODE = tokens.CAPTURE_MODES[0][0]


class Choices:
    """The chooser's answers -- kind, mode, destination, delay -- and what it
    has been told about this desk, which decides the modes that can be picked.

    Draws nothing and announces nothing: `Chooser` shows what is here and
    emits the changes.
    """

    def __init__(self):
        self.kind = "stills"
        self.mode = _FIRST_MODE
        self.after = tokens.AFTER_DEFAULT
        self.delay = tokens.DELAY_DEFAULT
        # What the record side falls back to when the chooser switches to
        # it. Seeded by `OverlayWindow` from Settings; a token default keeps a
        # Chooser built without one (every test that does) as it was.
        self.record_after_default = tokens.RECORD_AFTER_DEFAULT
        # Each side's own destination, remembered across flips of the kind.
        self._after_by_kind: dict[str, str] = {}
        # Whether there is a browser page to capture. False until told
        # otherwise, so a Chooser built without a seed greys the row rather
        # than promising a window nothing has found.
        self.browser_available = False
        # Why Active window cannot be picked, or None once `OverlayWindow`
        # has found the window the user was in.
        self.active_window_reason: str | None = tokens.ACTIVE_WINDOW_UNAVAILABLE
        # Why Scroll cannot be picked, or None once `OverlayWindow` has asked
        # the platform.
        self.scroll_reason: str | None = tokens.ACTIVE_WINDOW_UNSUPPORTED
        # How many monitors the host window covers. One until told
        # otherwise, so Full screen fires on the pick (#53).
        self.monitor_count = 1
        # What Last region would restore, or why it cannot. Nothing until
        # `OverlayWindow` says what was captured last.
        self.last_region_size: QSizeF | None = None
        self._last_region_reason: str | None = tokens.LAST_REGION_NONE

    # -- modes -----------------------------------------------------------

    @property
    def glyph(self) -> str:
        return MODE_GLYPHS[self.mode]

    @property
    def is_last_region(self) -> bool:
        return self.mode == tokens.LAST_REGION_MODE

    def can_pick(self, mode: str) -> bool:
        return mode in MODE_GLYPHS and self.unavailable_reason(mode) is None

    def unavailable_reason(self, mode: str) -> str | None:
        """Why `mode` cannot be picked right now, or None if it can.

        One place, so the menu's greyed rows and the shortcut keys' guard
        can never disagree about which modes are live.
        """
        if self.kind == "record" and mode in tokens.RECORD_DISABLED_MODES:
            return tokens.RECORD_DISABLED_MODES[mode]
        if mode == tokens.BROWSER_MODE and not self.browser_available:
            return tokens.BROWSER_UNAVAILABLE
        if mode == tokens.ACTIVE_WINDOW_MODE:
            return self.active_window_reason
        if mode == tokens.SCROLL_MODE:
            return self.scroll_reason
        if mode == tokens.LAST_REGION_MODE:
            return self._last_region_reason
        return None

    def fires_immediately(self, mode: str) -> bool:
        """Whether choosing `mode` *is* the capture.

        Only on the stills side: on the record side every mode announces as
        `modeChosen` and arms the ready stage, where nothing is filmed until
        Record. Last region always has its rectangle. A monitor mode has
        nothing left to aim at only while there is one monitor; with more,
        which one is still the choice, so it arms and follows the pointer
        (#53).
        """
        if self.kind != "stills":
            return False
        if mode == tokens.LAST_REGION_MODE:
            return True
        if mode not in tokens.IMMEDIATE_MODES:
            return False
        return not (mode in tokens.MONITOR_MODES and self.monitor_count > 1)

    def next_step(self) -> str:
        next_step = tokens.MODE_NEXT_STEP.get(self.mode, "")
        if self.monitor_count > 1:
            next_step = tokens.MULTI_MONITOR_NEXT_STEP.get(self.mode, next_step)
        if self.kind == "record":
            next_step = tokens.RECORD_MODE_NEXT_STEP.get(self.mode, next_step)
        return next_step

    def set_last_region(self, size: QSizeF | None, reason: str) -> None:
        """Adopt what Last region would restore, or why it cannot. Chosen and
        no longer possible, it falls back to Region."""
        self.last_region_size = None if size is None else QSizeF(size)
        self._last_region_reason = None if size is not None else reason
        if size is None:
            self.leave_last_region()

    def open_on_last_region(self) -> None:
        """Stills only, and only with something to restore -- see
        `Chooser.set_reuse_last_region`."""
        if self.kind == "stills" and self.can_pick(tokens.LAST_REGION_MODE):
            self.mode = tokens.LAST_REGION_MODE

    def leave_last_region(self) -> None:
        if self.is_last_region:
            self.mode = _FIRST_MODE

    # -- kind ------------------------------------------------------------

    def flip_to(self, kind: str) -> None:
        """Move to the other side, with the mode and the destination snapped
        to ones that mean something there -- see `Chooser.set_kind`."""
        leaving, self.kind = self.kind, kind
        if kind == "record" and self.mode in tokens.RECORD_DISABLED_MODES:
            self.mode = _FIRST_MODE
        # Remembered and restored unconditionally, never gated on the
        # current value being illegal on the new side.
        self._after_by_kind[leaving] = self.after
        remembered = self._after_by_kind.get(kind)
        if remembered is not None and is_destination(kind, remembered):
            self.after = remembered
        elif not is_destination(kind, self.after):
            self.after = (
                self.record_after_default if kind == "record" else tokens.AFTER_DEFAULT
            )

    # -- destination and delay -------------------------------------------

    def next_after(self) -> str:
        values = [value for value, *_rest in destinations(self.kind)]
        index = values.index(self.after) if self.after in values else -1
        return values[(index + 1) % len(values)]

    def next_delay(self) -> str:
        delays = tokens.DELAYS
        return delays[(delays.index(self.delay) + 1) % len(delays)]

    def after_display(self) -> tuple[str, str, str]:
        """The destination's (glyph, label, note)."""
        return after_display(self.after, self.kind)

    def destination_tooltip(self) -> str:
        _glyph, label, note = self.after_display()
        return tokens.DESTINATION_TOOLTIP.format(label=label, note=note)

    def delay_tooltip(self) -> str:
        if self.delay == tokens.DELAY_DEFAULT:
            return tokens.DELAY_TOOLTIP_OFF
        return tokens.DELAY_TOOLTIP_ON.format(delay=self.delay)
