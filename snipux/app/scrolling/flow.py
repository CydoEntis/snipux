"""A scrolling screenshot, from its region being framed to its picture."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from snipux import log, platform
from snipux.app.notices import Notices
from snipux.app.screens import Screens
from snipux.app.scrolling import messages
from snipux.app.scrolling.chrome import ScrollChrome
from snipux.app.scrolling.delivery import ScrollDelivery
from snipux.app.snip.captured import CapturedSnips
from snipux.capture import BackendRegistry
from snipux.scrolling import Progress, RegionGrabber, ScrollRequest, ScrollWatch

# The overlay is asked to go as this starts, and a compositor may fade it
# out; a frame taken before it has gone would be the top of the picture.
_OVERLAY_GONE_MS = 450
# How long quitting waits for the picture.
_QUIT_SECONDS = 5.0
# Problems in a row before the bar says so. One frame that cannot be placed
# is nothing: the next one usually can.
_PATIENCE = 3


class ScrollFlow:
    """One at a time. The tall picture goes on to `ScrollDelivery`."""

    def __init__(
        self,
        registry: BackendRegistry,
        screens: Screens,
        captured: CapturedSnips,
        notices: Notices,
    ):
        self._registry = registry
        self._notices = notices
        self._captured = captured
        self.chrome = ScrollChrome(screens, messages.ALL)
        self.chrome.doneClicked.connect(self.done)
        self.chrome.cancelClicked.connect(self.cancel)
        self.delivery = ScrollDelivery(captured, notices)
        self.watch: ScrollWatch | None = None
        self._request: ScrollRequest | None = None
        self._problems = 0

    @property
    def is_running(self) -> bool:
        return self.watch is not None

    def request(self, request: ScrollRequest) -> str | None:
        """Start watching what was framed, or say why not. Called with the
        overlay still up; it closes as soon as this has answered None."""
        if self.is_running:
            return messages.ALREADY
        grabber = RegionGrabber(self._registry, request.region)
        if not platform.current.follows_scrolling() or not grabber.is_possible:
            return platform.current.scrolling_unavailable_reason() or messages.CANNOT
        if not self.chrome.show_bar(request.region):
            return messages.NO_ROOM
        self._request, self._problems = request, 0
        self._watch(grabber, request.region)
        return None

    def takes_snip_request(self) -> bool:
        """The snip shortcut means Done while one is being taken."""
        if not self.is_running:
            return False
        self.done()
        return True

    def done(self) -> None:
        watch = self._let_go()
        if watch is not None:
            watch.finish()

    def cancel(self) -> None:
        watch = self._let_go()
        if watch is not None:
            watch.drop()
        self._captured.asked.cancelled()

    def open_before_quitting(self) -> None:
        """Into the editor, which asks before it lets an unsaved picture go.
        Not saved: that may have been waiting on Hide sensitive."""
        watch = self._let_go()
        if watch is None:
            return
        picture = watch.finish_now(_QUIT_SECONDS)
        if not picture.isNull():
            self._captured.open_unsaved(picture)

    def _watch(self, grabber: RegionGrabber, region: QRectF) -> None:
        request = self._request
        self.watch = watch = ScrollWatch(grabber)
        watch.progressed.connect(self._on_progress)
        watch.failed.connect(self._on_failed)
        watch.finished.connect(lambda picture: self._on_finished(picture, request))
        self.chrome.say(messages.START)
        self.chrome.show_outline(region)
        watch.start(_OVERLAY_GONE_MS)

    def _let_go(self) -> ScrollWatch | None:
        watch, self.watch = self.watch, None
        self.chrome.close()
        return watch

    def _on_progress(self, progress: Progress, screens: float) -> None:
        if progress is Progress.FULL:
            self.chrome.say(messages.FULL, warning=True)
            return
        problem = messages.PROBLEMS.get(progress)
        self._problems = self._problems + 1 if problem else 0
        if self._problems >= _PATIENCE:
            self.chrome.say(problem, warning=True)
        elif not problem:
            self.chrome.say(messages.progress(screens))

    def _on_failed(self, reason: str) -> None:
        log.note(f"Note: a scrolling screenshot was cut short: {reason}")
        self._notices.warn(messages.CUT_SHORT)
        self.done()

    def _on_finished(self, picture: QImage, request: ScrollRequest) -> None:
        if picture.isNull():
            self._notices.warn(messages.NOTHING)
            self._captured.asked.cancelled()
            return
        self.delivery.deliver(picture, request)
