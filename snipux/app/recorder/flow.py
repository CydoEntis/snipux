"""A recording from start to finish, as the rest of the app sees it."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEventLoop, QRectF
from PySide6.QtWidgets import QApplication

from snipux import design, platform
from snipux.app.editors import EditorWindows
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder.arming import Arming
from snipux.app.recorder.audio import AudioChoice
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.camera import CameraBubbleHost
from snipux.app.recorder.chrome import RecordingChrome
from snipux.app.recorder.countdown import Countdown
from snipux.app.recorder.ending import Ending
from snipux.app.recorder.finished import FinishedBar
from snipux.app.recorder.gif import GifLander
from snipux.app.recorder.landing import RecordingLander
from snipux.app.recorder.live import LiveRecording
from snipux.app.recorder.menus import RailMenus
from snipux.app.recorder.parts import PartsKeeper
from snipux.app.recorder.ready import ReadyControls
from snipux.app.recorder.starting import Starting
from snipux.app.recorder.state import RecordingState
from snipux.app.recorder.termination import TerminationWatch
from snipux.app.screens import Screens
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.app.tray.recording_status import RecordingStatus
from snipux.i18n import tr
from snipux.recording import RecorderRegistry


class RecordingFlow:
    """Wires the steps together: arming, starting, running and ending, over
    one shared `RecordingState`."""

    def __init__(
        self,
        registry: RecorderRegistry | None,
        screens: Screens,
        overlay: OpenOverlay,
        tray: RecordingStatus,
        notices: Notices,
        saves: RecentSaves,
        editors: EditorWindows,
        *,
        disk_usage: Callable[[str], object],
        quit: Callable[[], None],
    ):
        self._notices = notices
        self._find_recorders(registry)
        self.state = RecordingState()
        self.audio = AudioChoice(self._mixes_sound)
        self.camera = CameraBubbleHost(screens, notices)
        self.bar = BarHost(screens, overlay, self.audio)
        self.chrome = RecordingChrome(self.bar, screens, notices, self.camera)
        self.finished = FinishedBar(self.bar, screens, notices)
        self.ready = ReadyControls(self.state, self.bar, overlay, self.audio, self.camera)
        self.menus = RailMenus(self.state, self.bar, self.ready)
        self.termination = TerminationWatch(quit)
        self.countdown = Countdown(overlay, self._on_countdown, self.start_armed)
        self.live = LiveRecording(
            self.state, self.bar, self.chrome, self.countdown, tray, notices,
            self.termination, screens, disk_usage=disk_usage, stop=self.stop,
        )
        self.lander = RecordingLander(notices, saves, editors, self.live.taps)
        self.gifs = GifLander(self.state, self.lander, saves, self.finished)
        self.ending = Ending(
            self.state, self.live, self.finished, self.lander, self.gifs,
            PartsKeeper(notices, saves), self.termination, notices,
        )
        self.starting = Starting(
            self.recorders, self.state, self.bar, self.chrome, self.live, overlay,
            self.audio, notices, on_pending=self.ending.carry_out,
        )
        self.arming = Arming(
            self.state, self.bar, self.countdown, self.live, overlay, notices,
            start=self.start_armed,
        )
        self._answer_the_bar()

    def _find_recorders(self, registry: RecorderRegistry | None) -> None:
        """A platform with nothing behind this seam yet (macOS today) must not
        stop the app from starting: the message is kept, and said when a
        recording is actually asked for."""
        self.recorders = registry
        self._no_recorders_because: str | None = None
        if registry is not None:
            return
        try:
            self.recorders = platform.current.build_recording_registry()
        except platform.UnimplementedPlatformError as exc:
            self._no_recorders_because = str(exc)

    def _mixes_sound(self) -> bool:
        """Whether the recorder that would run can take both sounds."""
        available = self.recorders.available() if self.recorders is not None else []
        return bool(available) and available[0].mixes_sound

    def _answer_the_bar(self) -> None:
        self.bar.railBuilt.connect(self.menus.dress)
        self.bar.railBuilt.connect(self.ready.dress)
        self.bar.startClicked.connect(self.begin)
        self.bar.countStopped.connect(self.stop_count)
        self.bar.stopClicked.connect(self.stop)
        self.bar.pauseClicked.connect(self.live.toggle_pause)
        self.bar.discardClicked.connect(self.on_discard_clicked)

    # -- what the overlay reports --

    def request(
        self,
        rect: QRectF | None,
        delay: str,
        after: str = design.tokens.RECORD_AFTER_DEFAULT,
    ) -> bool:
        """The record branch of a committed selection: arm it. See
        `Arming.arm` for the answer."""
        if self.recorders is None:
            self._notices.say(self._no_recorders_because)
            return False
        if not self.arming.arm(rect, delay, after):
            return False
        self.camera.show_for(rect)
        return True

    def begin(self) -> None:
        if self.bar.rail is not None:
            self.bar.rail.parentWidget().popups.close()
        self.arming.begin()

    def stop_count(self) -> None:
        self.arming.stop_count()
        self.ready.sync()

    def reframe(self, rect: QRectF) -> None:
        self.arming.reframe(rect)
        if self.state.armed is not None and self.state.armed.rect is not None:
            self.camera.follow(rect)

    def reselect(self) -> None:
        self.arming.reselect()

    def on_overlay_gone(self) -> None:
        """An armed recording goes with its overlay. That is what holds the
        region while a recording is being set up, so dismissing it -- Esc,
        most often -- is the user saying they do not want this one. Left
        armed, a bar went on offering to Record a region that was no longer
        on screen, and would have filmed it anyway.
        """
        if self.arming.in_progress:
            self.cancel()

    # -- what the shortcut means to it --

    def takes_snip_request(self) -> bool:
        """Whether a request for a snip was really for this recording: the
        capture shortcut doubles as the stop control while one is running,
        and while one that was asked for has yet to start -- the alternative
        is opening a fresh overlay over a recording about to film it."""
        if self.state.active is not None or self.state.starting:
            self.stop()
            return True
        return False

    def make_way_for_a_snip(self) -> None:
        """An armed or counting-down recording is abandoned, and a fresh snip
        opens.

        It used to *start* the recording, on the reasoning that the shortcut
        and the bar should always do the same thing. But the shortcut means
        "give me a new snip" everywhere else in the app, and a user who has
        drawn the wrong region reaches for it precisely to draw another one:
        "i tried to cancel and redraw where i wanted to record and i went
        to reopen the snipux so i can draw a new region and it just
        started recording". Starting is the Record button's job, and Enter's.
        """
        if self.arming.in_progress:
            self.cancel()
        # The summary of the last recording is a notification, and this is
        # the next thing the user asked for. Left up it is photographed
        # into the frozen frame and then sits on top of it as well.
        if self.finished.is_showing:
            self.finished.close()
            QApplication.processEvents(
                QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
            )

    # -- the steps --

    def start_armed(self) -> None:
        self.starting.start()

    def cancel(self) -> None:
        self.arming.cancel()

    def stop(self, *, reason: str | None = None) -> None:
        self.ending.stop(reason=reason)

    def discard(self) -> None:
        self.ending.discard()

    def on_discard_clicked(self) -> None:
        """Discard means two different things depending on when it is
        pressed, and the bar is the same widget for both: a running recording
        is thrown away, and a landed one's file is what there is to remove."""
        if self.state.active is not None:
            self.discard()
        else:
            self.finished.discard()

    # -- leaving --

    @property
    def is_converting(self) -> bool:
        return self.gifs.is_converting

    def save_before_quitting(self) -> None:
        self.ending.save_before_quitting()

    def finish_work(self) -> None:
        """Quitting is settled: a recording being converted to a GIF is saved
        as the video it is."""
        self.save_before_quitting()
        self.gifs.save_as_video(tr("Snipux closed before the GIF was made."))

    def _on_countdown(self, seconds: int) -> None:
        self.arming.show_count(seconds)
