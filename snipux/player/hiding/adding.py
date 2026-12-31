"""The command: check the recording, and black out what is found."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Signal
from PySide6.QtGui import QColor

from ... import platform
from ...annotate import FooterStatus, RowButton
from ...design import tokens
from ...shapes import Redact
from ..canvas import VideoCanvas
from ..edit import Edit
from ..times import FOREVER_S
from .places import hide_list, reader
from .scan import SensitiveScan
from .spans import Covered
from ...i18n import ntr, tr
from ...pro import gate
from ...pro.badges import attach_badge

_TIP = tr("Black out passwords, keys and card numbers while they are on screen")
_START = tr("Hide sensitive")
_STOP = tr("Stop checking")
# A box found again where one already is, this much inside it, is not
# added twice -- checking a second time adds only what is new.
_ALREADY_HIDDEN = 0.9


class HidingSensitive(QObject):
    """One check at a time; the button stops the one running."""

    # A check has started, or is over.
    busyChanged = Signal(bool)

    def __init__(
        self,
        edit: Edit,
        canvas: VideoCanvas,
        button: RowButton,
        status: FooterStatus,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._canvas = canvas
        self._button = button
        self._status = status
        self._scan: SensitiveScan | None = None
        button.clicked.connect(self.toggle)
        attach_badge(button, "hide_sensitive_recordings")
        self.offer()

    @property
    def busy(self) -> bool:
        return self._scan is not None

    def unavailable_reason(self) -> str:
        """Why nothing can be checked here, or "" where it can: as it was
        when the recording was opened. To find out searches the disk, 45 ms
        of it on Windows, and this is asked whenever the window is drawn."""
        return self._reason

    def offer(self) -> None:
        """Greyed, saying why, where no text can be read here. Asked again
        for each recording: installing tesseract needs no restart."""
        self._reason = reason = _unavailable_reason()
        self._button.set_muted_look(bool(reason))
        self._button.setToolTip(reason or _TIP)

    def toggle(self) -> None:
        if self._scan is None:
            self.start()
            return
        self.cancel()
        self._status.report(tr("Stopped checking. Nothing was hidden"), ok=True)

    def start(self) -> None:
        if not gate.allow("hide_sensitive_recordings", self._button):
            return
        self.offer()
        reason = self._reason
        if reason:
            self._status.report(
                tr("Can't check for sensitive text: {reason}", reason=reason), ok=False
            )
            return
        if self._edit.path is None or self._edit.trim.duration <= 0:
            self._status.report(tr("Wait for the recording to open first"), ok=False)
            return
        read = reader(platform.current.recognize_text, hide_list(), self._canvas.source_size)
        self._scan = scan = SensitiveScan(self._edit.path, self._edit.trim, read, self)
        scan.progressed.connect(self._say_progress)
        scan.finished.connect(self._add)
        scan.failed.connect(self._fail)
        self._button.set_text(_STOP)
        self.busyChanged.emit(True)
        self._say_progress(0.0)
        scan.start()

    def cancel(self) -> None:
        """Whatever was found so far is dropped: half a check is not one."""
        scan = self._scan
        if scan is None:
            return
        self._drop_scan()
        scan.cancel()

    def _drop_scan(self) -> None:
        scan, self._scan = self._scan, None
        self._button.set_text(_START)
        self.busyChanged.emit(False)
        if scan is not None:
            scan.deleteLater()

    # -- what it comes back with ----------------------------------------------

    def _say_progress(self, fraction: float) -> None:
        percent = int(fraction * 100)
        self._status.say(
            tr("Checking for sensitive text… {percent}%", percent=percent), ok=True,
            progress=percent,
        )

    def _fail(self, why: str) -> None:
        self._drop_scan()
        self._status.report(tr("Sensitive text was not hidden: {why}", why=why), ok=False)

    def _add(self, found: list[Covered]) -> None:
        """Every box as one step of history: one Ctrl+Z takes the lot."""
        self._drop_scan()
        boxes = [_box(each) for each in found if not self._already_hidden(each)]
        self._edit.store.add_all(boxes)
        self._canvas.update()
        self._status.report(_outcome(len(found), len(boxes)), ok=True)

    def _already_hidden(self, found: Covered) -> bool:
        start, end = found.span or (0.0, FOREVER_S)
        for mark in self._edit.store.marks:
            if not isinstance(mark, Redact):
                continue
            mark_start, mark_end = mark.span or (0.0, FOREVER_S)
            if mark_start > start or mark_end < end:
                continue
            if _inside(found.rect, QRectF(mark.start, mark.end).normalized()) >= _ALREADY_HIDDEN:
                return True
        return False


def _inside(rect: QRectF, cover: QRectF) -> float:
    """How much of `rect` is under `cover`."""
    both = rect.intersected(cover)
    area = rect.width() * rect.height()
    return both.width() * both.height() / area if area > 0 else 1.0


def _unavailable_reason() -> str:
    if platform.current.recognizes_text():
        return ""
    return platform.current.text_recognition_unavailable_reason() or tr("text can't be read here")


def _box(found: Covered) -> Redact:
    """Solid, never blurred or pixelated: an average of the pixels it covers
    can be matched against candidates rendered the same way, and black
    carries nothing of what is under it. See `shapes.Redact`."""
    return Redact(
        colour=QColor("#000000"),
        stroke_width=tokens.Metric.STROKE_DEFAULT,
        start=found.rect.topLeft(),
        end=found.rect.bottomRight(),
        span=found.span,
    )


def _outcome(found: int, added: int) -> str:
    if not found:
        return tr("Nothing sensitive found")
    if not added:
        return tr("Nothing new to hide: what was found is hidden already")
    return ntr("Hid {n} item. Ctrl+Z undoes that.", "Hid {n} items. Ctrl+Z undoes that.", added)
