"""What is on screen while a region is scrolled: its outline and its bar.

Rectangles here are absolute logical virtual-desktop coordinates.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Signal

from snipux import platform
from snipux.app.recorder.placement import place_recording_hud, screen_for, usable_area_for
from snipux.app.screens import Screens
from snipux.flowbars import RegionFrame, ScrollingBar
from snipux.webui import paint_with_entis

# Between the region and its outline, so that no rounding on a scaled
# display puts an edge of it into the picture.
_GAP = 1
# From the top of the screen, for a bar that has no room beside the region.
_MARGIN = 12


class ScrollChrome(QObject):
    doneClicked = Signal()
    cancelClicked = Signal()

    def __init__(self, screens: Screens, messages: list[str]):
        super().__init__()
        self._screens = screens
        self._messages = messages
        self.bar: ScrollingBar | None = None
        self.outline = RegionFrame(colour="ACCENT")

    def show_bar(self, region: QRectF) -> bool:
        """False where no bar can be kept out of the picture: there would be
        nothing to end it with, and nothing to say it is going too fast."""
        bar = ScrollingBar(self._messages)
        paint_with_entis(bar, looks_the_same=True)
        spot = place_recording_hud(region, self._screens.geometries(), bar.sizeHint())
        stood = self._stand_beside(bar, spot) if spot else self._stand_inside(bar, region)
        if not stood:
            bar.close()
            bar.deleteLater()
            return False
        bar.doneClicked.connect(self.doneClicked)
        bar.cancelClicked.connect(self.cancelClicked)
        self.bar = bar
        return True

    def show_outline(self, region: QRectF) -> None:
        """A help, not a need: where it cannot be shown there is none."""
        self.outline.prepare_around(
            region.adjusted(-_GAP, -_GAP, _GAP, _GAP),
            single_window=platform.current.uses_single_recording_frame_window(),
        )
        if not platform.current.show_recording_frame(self.outline.widgets()):
            self.outline.close()
            return
        for strip in self.outline.widgets():
            platform.current.exclude_from_capture(strip)
        self.outline.reveal()

    def say(self, message: str, *, warning: bool = False) -> None:
        if self.bar is not None:
            self.bar.say(message, warning=warning)

    def close(self) -> None:
        self.outline.close()
        if self.bar is not None:
            self.bar.close()
            self.bar.deleteLater()
            self.bar = None

    def _stand_beside(self, bar: ScrollingBar, spot: QRect) -> bool:
        bar.resize(spot.size())
        bar.move(spot.topLeft())
        if not platform.current.places_windows() and not (
            platform.current.place_recording_controls(
                bar, QPoint(spot.topLeft()), QSize(spot.size())
            )
        ):
            return False
        bar.show()
        bar.raise_()
        platform.current.exclude_from_capture(bar)
        return True

    def _stand_inside(self, bar: ScrollingBar, region: QRectF) -> bool:
        """Over the region, where the screen grabs leave the bar out."""
        screen = screen_for(region, self._screens.geometries())
        if screen is None or not platform.current.places_windows():
            return False
        usable = usable_area_for(screen)
        bar.move(
            round(usable.center().x() - bar.width() / 2), round(usable.top() + _MARGIN)
        )
        bar.show()
        bar.raise_()
        return platform.current.exclude_from_capture(bar)
