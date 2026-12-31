"""Recording steps, from being asked for to the guide being open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QTimer

from snipux import output, platform, setup_desktop
from snipux.app.notices import Notices
from snipux.app.recorder.placement import place_recording_hud
from snipux.app.screens import Screens
from snipux.app.steps.clicks import ClickWatch
from snipux.app.steps.taking import StepTaker
from snipux.app.windows import forget_when_closed, present, release_closed
from snipux.capture import BackendRegistry, CaptureError
from snipux.i18n import ntr, tr
from snipux.pro import gate
from snipux.webui import paint_with_entis, undress

if TYPE_CHECKING:
    from snipux.flowbars import StepsBar
    from snipux.guide import GuideWindow

# A compositor may take this long to fade the bar out of the picture.
_BAR_GONE_MS = 300
_QUIT_SECONDS = 5.0
_STARTED = tr("Recording steps. Each click is one. Press Finish when done.")
# Filled in with `.format(reason=...)` where it is said.
_BY_HAND = tr("Recording steps. {reason}, so press Take step for each one.")


class StepsFlow:
    """One at a time, and the guides that came of the others."""

    def __init__(self, registry: BackendRegistry, screens: Screens, notices: Notices):
        self._screens = screens
        self._notices = notices
        self._taker = StepTaker(registry, screens)
        self._clicks = ClickWatch()
        self._clicks.clicked.connect(self._take)
        self.bar: StepsBar | None = None
        self._is_kept_out = False
        self.windows: list[GuideWindow] = []

    @property
    def is_running(self) -> bool:
        return self.bar is not None

    def start_or_take(self) -> None:
        """What its shortcut means: a step, of what is under the pointer,
        once it has begun."""
        if not self.is_running:
            self._start()
        elif self._clicks.sees:
            self._take(platform.current.pointer_position())
        else:
            self._take_by_hand()

    def _start(self) -> None:
        if not gate.allow("record_steps"):
            return
        sees = self._clicks.start()
        self._show_bar()
        reason = platform.current.input_watch_unavailable_reason()
        self._notices.say(_STARTED if sees else _BY_HAND.format(reason=reason))

    def _show_bar(self) -> None:
        from snipux.flowbars import StepsBar

        self.bar = StepsBar()
        paint_with_entis(self.bar, looks_the_same=True)
        self.bar.finishClicked.connect(self.finish)
        self.bar.takeClicked.connect(self._take_by_hand)
        self.bar.undoClicked.connect(self._undo)
        self.bar.discardClicked.connect(self.discard)
        self._put_bar_up()

    def _put_bar_up(self) -> None:
        spot = place_recording_hud(None, self._screens.geometries(), self.bar.sizeHint())
        if spot is not None:
            self.bar.move(spot.topLeft())
            platform.current.place_recording_controls(
                self.bar, QPoint(spot.topLeft()), spot.size()
            )
        self.bar.show()
        self.bar.raise_()
        self._is_kept_out = platform.current.exclude_from_capture(self.bar)

    # -- taking them -------------------------------------------------------

    def _take_by_hand(self) -> None:
        """With the bar out of the way, where it would be in the picture."""
        if self._is_kept_out:
            self._take(None)
            return
        self.bar.hide()
        QTimer.singleShot(_BAR_GONE_MS, self._take_and_show_bar)

    def _take_and_show_bar(self) -> None:
        if self.is_running:
            self._take(None)
        if self.is_running:
            self._put_bar_up()

    def _take(self, at: QPoint | None) -> None:
        try:
            self._taker.take(at)
        except CaptureError as problem:
            self._notices.warn(tr("That step could not be taken: {problem}", problem=problem))
            return
        if self._taker.is_full:
            self._notices.say(ntr(
                "{n} step is the most a guide can have.",
                "{n} steps is the most a guide can have.",
                self._taker.count,
            ))
            self.finish()
        else:
            self.bar.show_count(self._taker.count)

    def _undo(self) -> None:
        self._taker.undo()
        self.bar.show_count(self._taker.count)

    # -- ending it -----------------------------------------------------------

    def finish(self) -> None:
        self._end()
        self._taker.finish(self._open)

    def discard(self) -> None:
        self._end()
        self._taker.drop()

    def open_before_quitting(self) -> None:
        """Its window asks before it lets the guide go."""
        if self.is_running:
            self._end()
            self._open(self._taker.finish_now(_QUIT_SECONDS))

    def _end(self) -> None:
        self._clicks.stop()
        bar, self.bar = self.bar, None
        if bar is not None:
            bar.close()
            bar.deleteLater()

    def _open(self, steps: list) -> None:
        from snipux.guide import Guide, GuideWindow
        from snipux.webui import dress

        if not steps:
            self._notices.say(tr("No steps were taken."))
            return
        window = GuideWindow(Guide(steps=steps), setup_desktop.load_save_folder())
        dress(window, "guide")
        window.copied.connect(self._on_copied)
        window.saved.connect(self._on_saved)
        forget_when_closed(window, self._forget)
        self.windows.append(window)
        present(window)

    def _on_copied(self, picture) -> None:
        output.copy_image_to_clipboard(picture)
        self._notices.confirm(tr("Copied to clipboard"))

    def _on_saved(self, path) -> None:
        self._notices.confirm(tr("Saved to {file}", file=f"{path.parent.name}/{path.name}"))

    def _forget(self, window: GuideWindow) -> None:
        if window in self.windows:
            self.windows.remove(window)
            undress(window)
            release_closed()
