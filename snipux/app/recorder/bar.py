"""What a recording has on screen to be driven by: the record rail inside the
overlay while it is being set up, then a bar of its own while it runs.

Positions are absolute logical virtual-desktop coordinates until the moment
they are handed to something that is a child of the overlay.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QEventLoop, QObject, QPoint, QPointF, QRect, QRectF, QSize, Signal
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.placement import (
    place_over_recording, place_recording_hud, screen_for,
)
from snipux.app.recorder.state import ArmedRecording
from snipux.app.screens import Screens
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.flowbars import RecordingBar
from snipux.rail import motion, rail_position
from snipux.recording import AUDIO_BOTH, AUDIO_MIC
from snipux.recordrail import RecordRail
from snipux.webui import paint_with_entis


def stop_shortcut() -> str:
    """The shortcut to name for stopping a recording. Either one stops it
    (`RecordingFlow.takes_snip_request`); the record shortcut is the one a
    user thinks of, where they have one."""
    return setup_desktop.load_record_shortcut() or setup_desktop.load_shortcut()


class BarHost(QObject):
    """Holds whichever is up, from arming to the bar's last summary, and
    passes its clicks on. `widget` is None when there is nothing."""

    railBuilt = Signal(object)
    startClicked = Signal()
    countStopped = Signal()
    stopClicked = Signal()
    pauseClicked = Signal()
    discardClicked = Signal()

    def __init__(self, screens: Screens, overlay: OpenOverlay, audio: AudioChoice):
        super().__init__()
        self._screens = screens
        self._overlay = overlay
        self._audio = audio
        self._widget: RecordRail | RecordingBar | None = None
        # Where the live bar's centre stays while its width changes.
        self.anchor: QPointF | None = None
        # What the rail is attached to; None for a whole screen.
        self._region: QRectF | None = None
        # True only when a whole-monitor recording's Hyprland bar was placed
        # on a different, therefore unrecorded, output.
        self.is_clear_of_full_screen = False
        # True while the OS keeps the live bar out of the recording, so it
        # may stand over what is filmed rather than beside it.
        self.is_kept_out = False
        # The bar and geometry last handed to the compositor.
        self._placed: tuple | None = None

    @property
    def widget(self) -> RecordRail | RecordingBar | None:
        # The rail goes with its overlay, which can be destroyed first.
        if self._widget is not None and not shiboken6.isValid(self._widget):
            self._widget = None
        return self._widget

    @property
    def rail(self) -> RecordRail | None:
        return self.widget if isinstance(self.widget, RecordRail) else None

    def show_ready(self, armed: ArmedRecording) -> None:
        """Put the rail on the overlay, which is up for as long as the
        region can still be reframed."""
        self.is_clear_of_full_screen = False
        overlay = self._overlay.window
        if overlay is None or not overlay.isVisible():
            return
        rail = RecordRail(overlay)
        paint_with_entis(rail, looks_the_same=True)
        rail.startClicked.connect(self.startClicked)
        rail.countStopped.connect(self.countStopped)
        rail.stillsRequested.connect(overlay.switching.to_stills)
        self._widget = rail
        self._region = armed.rect
        # The overlay's keys for it are the rail's.
        overlay.recording.rail = rail
        self.railBuilt.emit(rail)
        self.reposition()
        rail.show()
        rail.raise_()
        # The top bar was placed before there was a rail to keep clear of.
        overlay.choosing.sync()
        motion.appear(rail, motion.RISE)

    def follow(self, rect: QRectF) -> bool:
        """Go with a region that is now `rect`. The rail always can; the
        live bar says False, and stays put, where nothing clear of it fits."""
        if self.rail is not None:
            self._region = rect
            return True
        placement = self._spot_for(rect, self.widget.sizeHint())
        if placement is None:
            return False
        self.anchor = QRectF(placement).center()
        return True

    def reposition(self) -> None:
        if self.rail is not None:
            self._attach_rail()
        elif self.widget is not None and self.anchor is not None:
            self._centre_bar()
            if self.widget.isVisible():
                # A borderless full-screen game can be always-on-top too,
                # and the last one activated is in front.
                platform.current.keep_on_top(self.widget)

    def recorded_microphone(self) -> str | None:
        """The device being recorded, "" for the default, or None where no
        microphone is."""
        if self._audio.recordable() not in (AUDIO_MIC, AUDIO_BOTH):
            return None
        return self._audio.recordable_microphone()

    def go_live(self, rect: QRectF | None) -> None:
        """Replace the rail with the bar a running recording is stopped from.

        Called while the overlay is still up, so the two overlap for those
        few frames and there is always a visible Stop. Where snipux cannot
        place a window of its own (Wayland), the bar is only kept when the
        platform confirms it can place that exact window outside the
        recorded area. Where the OS keeps it out of the recording
        (Windows), it stays even where nothing beside the region is free.
        """
        self.close()
        places = platform.current.places_windows()
        bar = self._build_bar()
        # Asked before it is placed, since the answer decides where it may
        # go. Elsewhere this answers False and placement does the job.
        self.is_kept_out = places and platform.current.exclude_from_capture(bar)
        if rect is None and places and not self.is_kept_out:
            # A whole screen has no "outside" for it: it would be filmed.
            bar.deleteLater()
            return
        if not self._stand(bar, rect if places else self._clear_of(rect)):
            bar.deleteLater()
            return
        if not places and not platform.current.place_recording_controls(
            bar, QPoint(bar.x(), bar.y()), QSize(bar.size())
        ):
            self.close()
            return
        bar.show()
        bar.raise_()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if rect is None:
            # Placed clear of the focused monitor, so a successful result
            # is on another output -- or kept out of the recording.
            self.is_clear_of_full_screen = True
        # Again now it is shown, in case showing it made a new native window.
        platform.current.exclude_from_capture(bar)

    def close(self) -> None:
        if self.widget is None:
            return
        if self.rail is not None:
            self._drop_rail()
        else:
            self.widget.close()
        self._widget = None
        self.anchor = None
        self.is_kept_out = False

    def _drop_rail(self) -> None:
        overlay = self.widget.parentWidget()
        overlay.popups.close(animate=False)
        overlay.recording.rail = None
        self.widget.hide()
        self.widget.deleteLater()

    def _attach_rail(self) -> None:
        rail = self.rail
        overlay = rail.parentWidget()
        rail.fit()
        bounds = overlay.placement.bounds()
        region = bounds
        if self._region is not None:
            region = QRectF(overlay.to_local_point(self._region.topLeft()), self._region.size())
        position, side = rail_position(region, bounds, rail.size())
        rail.set_side(side)
        if position != rail.pos():
            rail.move(position)
            if not rail.isHidden():
                overlay.choosing.sync()

    def _centre_bar(self) -> None:
        """Keep the bar centred on its anchor as its width changes.

        Every state shows a different set of controls, so the bar is a
        different width in each. A bar must not shift sideways between
        them, and for a centred bar that means holding the *centre* while
        both edges move.
        """
        bar = self.widget
        bar.adjustSize()
        size = QSize(bar.size())
        top_left = QPoint(
            round(self.anchor.x() - size.width() / 2),
            round(self.anchor.y() - size.height() / 2),
        )
        bar.resize(size)
        bar.move(top_left)
        if bar.isVisible() and not platform.current.places_windows():
            self._ask_the_compositor(bar, top_left, size)

    def _build_bar(self) -> RecordingBar:
        """The live bar, neither shown nor placed."""
        bar = RecordingBar()
        paint_with_entis(bar)
        bar.set_audio(self._audio.recordable())
        if not platform.current.records_audio():
            bar.set_audio_unavailable(platform.current.audio_unavailable_reason())
        bar.set_stop_key(stop_shortcut().replace("Control", "Ctrl").replace("+", " "))
        bar.stopClicked.connect(self.stopClicked)
        bar.pauseClicked.connect(self.pauseClicked)
        bar.discardClicked.connect(self.discardClicked)
        bar.set_live("", size="")
        return bar

    def _stand(self, bar: RecordingBar, rect: QRectF | None) -> bool:
        """Take `bar` as the one on screen, where it is clear of `rect` or,
        kept out of the recording, over it."""
        placement = self._spot_for(rect, bar.sizeHint())
        if placement is None:
            return False
        self._widget = bar
        # Tips open away from what is being filmed.
        above = rect is not None and QRectF(placement).center().y() < rect.center().y()
        bar.tip_side = "above" if above else "below"
        # The centre of the spot found, not its top-left: the bar's width
        # changes with its state, and the centre is what must stay put.
        self.anchor = QRectF(placement).center()
        self.reposition()
        return True

    def _spot_for(self, rect: QRectF | None, size: QSize) -> QRect | None:
        place = place_over_recording if self.is_kept_out else place_recording_hud
        return place(rect, self._screens.geometries(), size)

    def _clear_of(self, rect: QRectF | None) -> QRectF | None:
        """What a live bar must stay off: the region, or the monitor a
        full-screen recording is of."""
        if rect is not None:
            return rect
        focused = platform.current.active_screen_geometry()
        if focused is not None:
            return QRectF(focused)
        return screen_for(None, self._screens.geometries())

    def _ask_the_compositor(
        self, bar: RecordingBar, top_left: QPoint, size: QSize
    ) -> None:
        # Only when it has somewhere new to go. This runs on every tick
        # of a recording, and asking the compositor is two processes
        # started from the UI thread each time.
        wanted = (id(bar), top_left.x(), top_left.y(), size.width(), size.height())
        if wanted == self._placed:
            return
        if platform.current.place_recording_controls(bar, top_left, size):
            self._placed = wanted
