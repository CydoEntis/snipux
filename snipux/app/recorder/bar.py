"""The recording bar on screen: building it, and where its centre stays.

Positions are absolute logical virtual-desktop coordinates until the moment
they are handed to a bar that is a child of the overlay.
"""

from __future__ import annotations

from PyQt6.QtCore import QEventLoop, QObject, QPoint, QPointF, QRectF, QSize, pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget

from snipux import platform
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.camera import CameraBubbleHost
from snipux.app.recorder.placement import place_recording_hud, screen_for
from snipux.app.recorder.state import ArmedRecording
from snipux.app.screens import Screens
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.flowbars import RecordingBar


class BarHost(QObject):
    """Holds the bar from arming to its last summary, and passes its clicks
    on. `widget` is None when there was no room for one."""

    startClicked = pyqtSignal()
    destinationMenuRequested = pyqtSignal()
    delayClicked = pyqtSignal()
    audioClicked = pyqtSignal()
    cameraClicked = pyqtSignal()
    cancelClicked = pyqtSignal()
    stopClicked = pyqtSignal()
    pauseClicked = pyqtSignal()
    discardClicked = pyqtSignal()

    def __init__(
        self,
        screens: Screens,
        overlay: OpenOverlay,
        audio: AudioChoice,
        camera: CameraBubbleHost,
    ):
        super().__init__()
        self._screens = screens
        self._overlay = overlay
        self._audio = audio
        self._camera = camera
        camera.changed.connect(self.show_camera)
        self.widget: RecordingBar | None = None
        # Where the bar's centre stays while its width changes with state.
        self.anchor: QPointF | None = None
        # True only when a whole-monitor recording's Hyprland bar was placed
        # on a different, therefore unrecorded, output.
        self.is_clear_of_full_screen = False
        # The bar and geometry last handed to the compositor.
        self._placed: tuple | None = None

    @property
    def is_embedded(self) -> bool:
        return self.widget is not None and self.widget.parentWidget() is not None

    def show_ready(self, armed: ArmedRecording) -> None:
        """Put the bar up in its armed state, if there is anywhere to put it.

        Where snipux cannot place a window of its own (Wayland), the ready
        bar lives inside the overlay, as the stills bar does, and goes
        with it when recording starts -- see `Platform.places_windows`.
        """
        self.is_clear_of_full_screen = False
        overlay = self._overlay.window
        embedded = (
            not platform.current.places_windows()
            and overlay is not None
            and overlay.isVisible()
        )
        # The last choice, shown on the icon before Record is pressed.
        self._audio.drop_if_unavailable()
        bar = self._build(overlay if embedded else None, armed)
        if not self._stand(bar, armed.rect):
            bar.deleteLater()
            return
        bar.show()
        # Above the overlay, which is now still up so the region can be
        # reframed -- and which is itself a full-virtual-desktop
        # always-on-top window. Two always-on-top windows are ordered by
        # who was raised last, and the overlay was shown first, so without
        # this the bar is created, positioned and shown *behind* it: armed
        # correctly, invisible entirely. Reported as "still dont see the
        # recording option when i drag to record a region".
        bar.raise_()
        # Windows can keep the bar out of the recording outright
        # (SetWindowDisplayAffinity); everywhere else this answers False and
        # the placement above is what does the job. Called here, after
        # show(), because it needs a realised native window.
        platform.current.exclude_from_capture(bar)

    def follow(self, rect: QRectF) -> bool:
        """Move with a region that is now `rect`, the way the stills bar
        follows its selection. Says False, and stays put, where nothing
        clear of it fits."""
        placement = place_recording_hud(
            rect, self._screens.geometries(), self.widget.sizeHint()
        )
        if placement is None:
            return False
        self.anchor = QRectF(placement).center()
        return True

    def reposition(self) -> None:
        """Keep the bar centred on its anchor as its width changes.

        Every state shows a different set of controls, so the bar is a
        different width in each. Rule 1 of the handoff is that a bar must
        not shift sideways between stages, and for a centred bar that means
        holding the *centre* while both edges move -- moving the top-left
        instead is what makes it look like it slid.
        """
        bar = self.widget
        if bar is None or self.anchor is None:
            return
        bar.adjustSize()
        desired_size = QSize(bar.size())
        centre = QPointF(self.anchor)
        host = bar.parentWidget()
        if host is not None:
            # Embedded in the overlay: its coordinates, not the desktop's.
            centre = host.to_local_point(centre)
        top_left = QPoint(
            round(centre.x() - desired_size.width() / 2),
            round(centre.y() - desired_size.height() / 2),
        )
        bar.resize(desired_size)
        bar.move(top_left)
        if host is None and bar.isVisible() and not platform.current.places_windows():
            self._ask_the_compositor(bar, top_left, desired_size)

    def promote(self, rect: QRectF | None) -> None:
        """Replace the overlay-owned ready bar with live Hyprland controls.

        The old widget cannot survive its parent overlay closing, so it is
        forgotten here, and the replacement mapped before the overlay goes:
        the two overlap at the same anchor for those few frames, so there is
        always a visible Stop. A new top-level bar is only retained when the
        platform confirms it can place that exact window outside the
        recorded area.
        """
        self.forget()
        bar = self._build(None, None)
        if not self._stand(bar, self._clear_of(rect)):
            bar.deleteLater()
            return
        if not platform.current.place_recording_controls(
            bar, QPoint(bar.x(), bar.y()), QSize(bar.size())
        ):
            self.close()
            return
        bar.show()
        bar.raise_()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        if rect is None:
            # It was placed clear of the focused monitor, so a successful
            # result is on another output.
            self.is_clear_of_full_screen = True
        platform.current.exclude_from_capture(bar)

    def show_camera(self) -> None:
        """Name the chosen camera on the bar, after it changed."""
        if self.widget is not None:
            self.widget.set_camera(self._camera.label(), on=bool(self._camera.chosen()))

    def forget(self) -> None:
        """Let go of a bar that is being destroyed with its parent."""
        self.widget = None
        self.anchor = None

    def close(self) -> None:
        if self.widget is not None:
            self.widget.close()
            self.forget()

    def show_live_desktop_behind(self) -> None:
        """The overlay has gone: whatever is behind the bar from here is the
        live desktop, not the frame it was blurring."""
        if self.widget is not None:
            self.widget.set_backdrop_host(None)

    def _build(self, parent: QWidget | None, armed: ArmedRecording | None) -> RecordingBar:
        """One recording bar, neither shown nor placed. Hyprland needs two
        across one recording flow, and this is what carries every control
        and the chosen destination and audio over."""
        bar = RecordingBar(parent)
        bar.set_ready()
        # Audio is the platform's answer, not the bar's: GNOME's screencast
        # has no audio option at all, so the control is offered inert with
        # the reason on it rather than hidden (divergences.md 2).
        bar.set_audio(self._audio.source)
        bar.set_audio_enabled(platform.current.records_audio())
        if not platform.current.records_audio():
            bar.audio_control().setToolTip(platform.current.audio_unavailable_reason())
        bar.set_camera(self._camera.label(), on=bool(self._camera.chosen()))
        bar.set_delay_available(True)
        if armed is not None:
            bar.set_destination(armed.after)
            bar.set_delay(armed.delay)
        # Glass over the frozen frame while the overlay holds the region up
        # for reframing.
        overlay = self._overlay.window
        if overlay is not None and overlay.isVisible():
            bar.set_backdrop_host(overlay)
        self._pass_on_clicks(bar)
        return bar

    def _pass_on_clicks(self, bar: RecordingBar) -> None:
        bar.startClicked.connect(self.startClicked)
        bar.destinationMenuRequested.connect(self.destinationMenuRequested)
        bar.delayClicked.connect(self.delayClicked)
        bar.audioClicked.connect(self.audioClicked)
        bar.cameraClicked.connect(self.cameraClicked)
        bar.cancelClicked.connect(self.cancelClicked)
        bar.stopClicked.connect(self.stopClicked)
        bar.pauseClicked.connect(self.pauseClicked)
        bar.discardClicked.connect(self.discardClicked)

    def _stand(self, bar: RecordingBar, rect: QRectF | None) -> bool:
        """Take `bar` as the one on screen, where it is clear of `rect`."""
        placement = place_recording_hud(
            rect, self._screens.geometries(), bar.sizeHint()
        )
        if placement is None:
            return False
        self.widget = bar
        # The anchor is the centre of the spot found for the bar, not its
        # top-left: the bar's width changes with its state, and rule 1 says
        # the centre is what must stay put.
        self.anchor = QRectF(placement).center()
        self.reposition()
        return True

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
