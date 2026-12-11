"""The red outline round the region being recorded."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .panels import _OutlinePanel, _Panel


def _edges(region: QRect, t: int) -> list[tuple[int, int, int, int]]:
    """The four strips `t` thick that sit just outside `region`."""
    left, top = region.left(), region.top()
    width, height = region.width(), region.height()
    return [
        (left - t, top - t, width + 2 * t, t),           # above
        (left - t, top + height, width + 2 * t, t),      # below
        (left - t, top, t, height),                      # left
        (left + width, top, t, height),                  # right
    ]


class RegionFrame:
    """A red outline around the region being recorded.

    Usually four thin always-on-top strips, one per edge, sitting entirely
    outside the recorded rectangle.  Hyprland uses one transparent surface
    instead: four separately configured Wayland surfaces visibly jumped as
    their configure events arrived, even with compositor animation disabled.
    Its one surface paints only those same outside pixels; the centre remains
    transparent and click-through.

    It exists because taking the overlay down at the moment recording
    starts (docs/design/flow/divergences.md 4) took the scrim, the frame
    and the dimension chip with it, leaving nothing on screen that says
    what is being recorded. The report was exactly that: "i dragged to a
    region and now idk where its recording".

    Red, and the same red as the bar's border, because red means live here
    and appears nowhere else in the product. What frames a region without
    filming it passes another colour.
    """

    def __init__(self, thickness: int = 3, colour: str = "REC"):
        self._thickness = thickness
        self._colour = colour
        self._strips: list[QWidget] = []

    def is_exposed(self) -> bool:
        """Whether every strip is genuinely on screen, not merely shown.

        `show()` maps a window; the compositor puts it on screen a frame or
        so later. The caller starts a recording immediately afterwards and
        blocks the UI thread doing it, so "shown" is not the question worth
        asking -- "would the user see this yet" is.

        False for an empty frame: nothing shown is not everything shown.
        """
        if not self._strips:
            return False
        return all(
            strip.windowHandle() is not None and strip.windowHandle().isExposed()
            for strip in self._strips
        )

    def _strip(self, colour: str | None = None, alpha: float | None = None) -> QWidget:
        """One edge of the outline, or one panel of the scrim."""
        paint = design.flow_color(colour or self._colour)
        if alpha is not None:
            paint.setAlphaF(alpha)
        return _Panel(paint)

    def prepare_around(self, rect, within=None, *, single_window=False) -> None:
        """Build an outline around `rect` without mapping its windows.

        Separating construction from mapping lets a Wayland platform map one
        strip at a time and identify the compositor window it created before
        the next identically-sized strip appears.  ``show_around`` remains
        the portable convenience used where Qt can place its own windows.

        `rect` uses absolute logical coordinates and the outline is drawn
        outside it.

        `within` is the screen the recording is on. Given one, the rest of
        that screen is dimmed to `SCRIM_LIVE_ALPHA` -- the handoff's live
        scrim, which the overlay used to carry before it had to come down
        (divergences.md 4). It says what is *not* being filmed, which the
        outline alone only implies.

        Only that screen. Dimming the whole virtual desktop would grey out
        the monitor the bar was deliberately placed on, and every other
        window the user still has to work with while recording.

        `single_window` deliberately ignores `within`: Hyprland gets one
        border-only surface, never screen-sized dimming windows.
        """
        self.close()
        t = self._thickness
        left, top = round(rect.left()), round(rect.top())
        width, height = round(rect.width()), round(rect.height())
        region = QRect(left, top, width, height)
        if single_window:
            # Hyprland must configure one compositor surface, not a stack
            # of screen-sized dim panels.  Those panels can cover controls,
            # steal focus and make the selected region appear to move.
            outline = _OutlinePanel(design.flow_color(self._colour), t)
            outline.setGeometry(region.adjusted(-t, -t, t, t))
            self._strips.append(outline)
            return

        if within is not None:
            self._add_scrim(region, within)
        for edge in _edges(region, t):
            strip = self._strip()
            strip.setGeometry(*edge)
            self._strips.append(strip)

    def _add_scrim(self, region: QRect, within) -> None:
        """Four panels covering `within` minus `region`, so the recorded area
        is the one part of that screen at full brightness."""
        left, top = region.left(), region.top()
        width, height = region.width(), region.height()
        sl, st = round(within.left()), round(within.top())
        sr, sb = round(within.right()), round(within.bottom())
        for x, y, w, h in (
            (sl, st, sr - sl, top - st),                      # above
            (sl, top + height, sr - sl, sb - (top + height)),  # below
            (sl, top, left - sl, height),                     # left
            (left + width, top, sr - (left + width), height),  # right
        ):
            if w <= 0 or h <= 0:
                continue
            panel = self._strip("SCRIM", tokens.FlowColor.SCRIM_LIVE_ALPHA)
            panel.setGeometry(x, y, w, h)
            self._strips.append(panel)

    def show_around(self, rect, within=None) -> None:
        """Build and show the outline where Qt honours window placement."""
        self.prepare_around(rect, within=within)
        self.reveal()
        for strip in self._strips:
            strip.show()

    def reveal(self) -> None:
        """Paint every prepared edge after all its windows are in place."""
        for strip in self._strips:
            strip.reveal()

    def widgets(self) -> list[QWidget]:
        """The strips currently on screen.

        Exposed because a caller may need their native window handles --
        `platform.current.exclude_from_capture()` marks each one so the
        outline cannot film itself. This class stays a view: it hands over
        its widgets and does not know what is done with them.
        """
        return list(self._strips)

    def close(self) -> None:
        for strip in self._strips:
            strip.close()
        self._strips = []

    def is_showing(self) -> bool:
        return bool(self._strips)
