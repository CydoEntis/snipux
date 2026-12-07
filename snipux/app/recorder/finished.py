"""The bar once its recording is over: saving, then what was produced."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QTimer

from snipux import design
from snipux.app.notices import Notices
from snipux.app.recorder.bar import BarHost
from snipux.app.recorder.placement import screen_for, usable_area_for
from snipux.app.screens import Screens
from snipux.i18n import tr


class FinishedBar:
    """A top-centred summary of what was produced, with a way to bin it.

    The handoff's stage 6 asks the user to confirm a destination here. This
    does not: the destination was chosen before recording started, and asking
    again is a click in the middle of record, stop, paste. What is worth
    keeping is the other half: seeing what you got, and being able to throw
    away a bad take without going to find the file.
    """

    def __init__(self, bar: BarHost, screens: Screens, notices: Notices):
        self._bar = bar
        self._screens = screens
        self._notices = notices
        # The file the bar is describing, so Discard has something to remove
        # once there is no recording left to stop.
        self.landed: Path | None = None
        self._linger: QTimer | None = None

    @property
    def is_showing(self) -> bool:
        return self._linger is not None

    def show_saving(self) -> None:
        """Put "Saving…" on the bar, on screen, before the backend's stop.

        An inline `stop()` blocks this thread until the file is finished,
        and nothing paints while it does, so whatever the bar reads when
        the call begins is what it reads until it ends -- and that was the
        running clock beside a Stop button that had already been pressed.
        That is tens of milliseconds on Windows (measured). The Linux
        recorders, which can take seconds, stop on a worker instead and this
        is what the bar reads throughout.
        """
        bar = self._bar.widget
        if bar is None:
            return
        bar.set_saving()
        self._bar.reposition()
        # repaint(), not update(): update() only schedules a paint for the
        # next turn of the event loop, and the next turn is after stop().
        # The layout is activated first for the same reason -- the controls
        # the new state shows are otherwise placed by a queued event.
        bar.layout().activate()
        bar.repaint()

    def show(self, landed: Path, elapsed: str, *, copied: bool = False) -> None:
        """Say what landed, for `DONE_LINGER_MS`.

        Copy leaves the file in the temp dir and puts a *reference* on the
        clipboard, so the summary says "copied" rather than naming a
        container the user cannot go and find. Discard still means what it
        says there: the clipboard entry it leaves behind pastes nothing.
        """
        bar = self._bar.widget
        if bar is None:
            return
        # Asked before the summary changes the bar's width.
        screen = screen_for(QRectF(bar.geometry()), self._screens.geometries())
        tail = tr("copied") if copied else landed.suffix.lstrip(".") or tr("video")
        size = _size_text(landed)
        self.landed = landed
        bar.set_done(f"{elapsed} · {size} · {tail}")
        bar.adjustSize()
        if screen is not None:
            # Away from the recorded region: once Stop has been pressed this
            # is a completion notification, not region controls.
            usable = usable_area_for(screen)
            self._bar.anchor = QPointF(
                usable.center().x(),
                usable.top() + 12 + bar.height() / 2,
            )
        self._bar.reposition()

        self._linger = QTimer()
        self._linger.setSingleShot(True)
        self._linger.timeout.connect(self.close)
        self._linger.start(design.tokens.FlowMetric.DONE_LINGER_MS)

    def discard(self) -> None:
        """Delete the file itself, rather than leave the user to find it."""
        landed = self.landed
        if landed is None:
            return
        try:
            landed.unlink(missing_ok=True)
        except OSError as exc:  # noqa: BLE001 - reported, not swallowed
            self._notices.say(tr("Could not discard the recording: {error}", error=exc))
        else:
            self._notices.say(tr("Recording discarded: {name}", name=landed.name))
        self.close()

    def close(self) -> None:
        """Take the bar down and forget what it was describing."""
        if self._linger is not None:
            self._linger.stop()
            self._linger = None
        self._bar.close()
        self.landed = None


def _size_text(path: Path) -> str:
    try:
        return tr("{size} MB", size=f"{path.stat().st_size / (1024 * 1024):.1f}")
    except OSError:
        # The file landed and then went; say so rather than showing a
        # size that would be a guess.
        return tr("size unknown")
