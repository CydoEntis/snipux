"""Hide sensitive: reading what is selected, and covering what should not leave.

The one rule it cannot break: a picture never leaves with its check still
pending, because the boxes it would have carried are exactly what the check
is about to add. Copy, Save, Open, Pin and an instant snip all ask `holds`
first, and again when they are run afterwards.
"""

from __future__ import annotations

from functools import partial
from typing import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtWidgets import QMessageBox

from snipux import log, platform, setup_desktop
from snipux.capture import Frame
from snipux.i18n import ntr, tr
from snipux.overlay import sensitivecheck
from snipux.overlay.part import OverlayPart
from snipux.overlay.sensitivecheck import (
    SensitiveCheck,
    SensitiveCheckRelay,
    recognize_for_check,
)
from snipux.shapes import Redact
from snipux.winchrome import asking
from snipux.worker import start_thread


class Hiding(OverlayPart):
    _UNHIDDEN_NOTICE_MS = 8000
    _CHECKING_NOTICE = tr("Checking for sensitive text\u2026")

    def __init__(self, window):
        super().__init__(window)
        # The read still out with the recogniser, if any.
        self.check: SensitiveCheck | None = None
        # What the last read that came back covered, window-local: a copy of
        # anything inside it needs no other.
        self._checked: QRectF | None = None
        # What the last read that *failed* was for. Its notice has been
        # shown, so asking again for that much is the user's yes.
        self._waived: QRectF | None = None
        # A notice raised while the window was not on screen to show it.
        self._unsaid: str | None = None

    def reset(self) -> None:
        """A new frame: nothing known about the old one's pixels holds."""
        self._checked = None
        self._waived = None

    def on_shown(self) -> None:
        """Say what could not be said while the window was not on screen:
        Last region is read while it is still being built."""
        if self.awaiting():
            self._show_checking_notice()
        elif self._unsaid is not None:
            self._warn(self._unsaid)
        self._unsaid = None

    def close(self) -> None:
        """A read still out comes back to a window that has gone: its answer
        is dropped, and nothing it was holding runs."""
        self.discard()
        self._unsaid = None

    def _selection_crop(self) -> tuple[QRectF, Frame] | None:
        """The selection, window-local, and its own pixels out of the frozen frame
        at capture resolution -- never the live screen. None without one.
        """
        window = self.window
        if window.selection.rect is None:
            return None
        selection = QRectF(window.selection.rect)
        cropped = window.desk.frame.crop(selection.translated(window.desk.frame.logical_origin))
        size = cropped.logical_size
        if cropped.image.isNull() or size.width() <= 0 or size.height() <= 0:
            return None
        return selection, cropped

    def finish_unhidden_anyway(self, reason: str) -> bool:
        """Ask whether an instant snip should still be copied or saved when its
        text could not be read.
        """
        if setup_desktop.load_instant_saves() and setup_desktop.load_copy_on_save():
            question = tr(
                "Snipux could not check this snip for sensitive text: {reason}.\n\n"
                "Nothing in it has been hidden. Copy and save it anyway?", reason=reason,
            )
        elif setup_desktop.load_instant_saves():
            question = tr(
                "Snipux could not check this snip for sensitive text: {reason}.\n\n"
                "Nothing in it has been hidden. Save it anyway?", reason=reason,
            )
        else:
            question = tr(
                "Snipux could not check this snip for sensitive text: {reason}.\n\n"
                "Nothing in it has been hidden. Copy it anyway?", reason=reason,
            )
        answer = asking.warning(
            self.window,
            tr("Sensitive text was not hidden"),
            question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _say_nothing_was_hidden(self, reason: str) -> None:
        """Before anything is copied or saved."""
        log.note(f"Note: Sensitive text was not hidden: {reason}")
        notice = tr("Sensitive text was not hidden: {reason}", reason=reason)
        self._warn(notice)
        if not self.window.isVisible():
            # Still being built, or hidden for a delayed capture.
            self._unsaid = notice

    def _warn(self, notice: str) -> None:
        self.window.notices.say("blur", notice)
        # Longer than a confirmation stays up: this one has to be read and
        # acted on before the snip is copied.
        self.window.notices.toast._timer.start(self._UNHIDDEN_NOTICE_MS)

    def start(self) -> bool:
        """Start reading the selection, when Hide sensitive is on. True while
        a read is out for it.

        On a worker thread: on Windows this is a PowerShell process, about
        0.4 s when it is healthy and up to its 5 s timeout when it is not,
        and this window is fullscreen and topmost for all of it.
        """
        window = self.window
        if window.selection.rect is None or not window.chooser.hide_sensitive:
            return False
        if not platform.current.recognizes_text():
            return False
        crop = self._selection_crop()
        if crop is None:
            return False
        if self.check is not None:
            self._redirect(crop[0])
        else:
            self._begin_read(*crop)
        self._show_checking_notice()
        return True

    def _redirect(self, selection: QRectF) -> None:
        """One recognition at a time. A selection committed while a read for
        another is still out does not start a second; it marks the first to
        be thrown away and read again for whatever is selected then.
        """
        running = self.check
        if running.discarded or running.selection != selection:
            running.discarded = True
            running.recheck = True
            running.then = None

    def _begin_read(self, selection: QRectF, cropped: Frame) -> None:
        check = SensitiveCheck(
            selection=selection,
            scale_x=cropped.image.width() / cropped.logical_size.width(),
            scale_y=cropped.image.height() / cropped.logical_size.height(),
            custom=sensitivecheck.hide_list(),
        )
        self.check = check
        relay = SensitiveCheckRelay()
        # Queued on purpose: the worker emits from its own thread and the
        # result must land on this one.
        relay.finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)
        # A deep copy: the worker reads it while this thread goes on
        # painting from the frame it was cut out of.
        read = partial(
            recognize_for_check,
            platform.current.recognize_text, cropped.image.copy(), check, relay,
        )
        # A daemon: a PowerShell that never answers must not keep a quit waiting.
        start_thread(relay, read, "snipux-hide-sensitive")

    def awaiting(self) -> bool:
        """Whether the current selection is still waiting to be read."""
        check = self.check
        return check is not None and (not check.discarded or check.recheck)

    def _unchecked(self) -> bool:
        """Whether the selection holds anything no read has looked at, with
        Hide sensitive on. False at once with it off.

        A selection reframed or nudged after it was read can reach pixels
        the read never saw; one only moved inside what was read costs no
        second read.
        """
        window = self.window
        if window.selection.rect is None or not window.chooser.hide_sensitive:
            return False
        if window.chooser.kind == "record" or not platform.current.recognizes_text():
            return False
        selection = QRectF(window.selection.rect)
        return not any(
            read is not None and read.contains(selection)
            for read in (self._checked, self._waived)
        )

    def read_reframed(self) -> None:
        """Read the selection once a drag of its frame ends, when it now reaches
        past what has been read -- so the boxes are there to be seen before
        anything is copied. A Copy already waiting goes on waiting.
        """
        check = self.check
        if check is not None and not check.discarded:
            if check.selection.contains(QRectF(self.window.selection.rect)):
                return
        elif not self._unchecked():
            return
        held = None if check is None else check.then
        if self.start():
            self.check.then = held

    def on_switched(self, on: bool) -> None:
        """The row's Hide sensitive was clicked. With a selection already made this
        is the only thing that will read it; mid-pick or mid-drag there is none
        yet, and the commit will.
        """
        window = self.window
        if not on:
            check = self.check
            held = None if check is None else check.then
            self.discard()
            if held is not None:
                # Asked for while the read was out, and there is nothing
                # left to wait on.
                held()
            return
        if (
            window.picking.window_armed
            or window.picking.monitor_armed
            or window.region_drag.is_active
            or not self._unchecked()
        ):
            return
        self.start()

    def holds(self, finish: Callable[[], None]) -> bool:
        """Keep `finish` -- a Copy, Save, Open or Pin -- until the selection
        has been read, starting that read if nothing else has, and say
        whether it was kept.

        The one rule Hide sensitive cannot break: a picture never leaves
        with its check still pending, because the boxes it would have
        carried are exactly what the check is about to add. Everything kept
        here asks again when it is run, so a selection reframed while its
        read was out is read again before it goes.
        """
        if not self.awaiting():
            if not self._unchecked() or not self.start():
                return False
        self.check.then = finish
        self._show_checking_notice()
        return True

    def discard(self) -> None:
        """Stop waiting on the read that is out. Its thread cannot be
        stopped, so its answer is thrown away when it arrives."""
        check = self.check
        if check is None:
            return
        check.discarded = True
        check.recheck = False
        check.then = None
        self._hide_checking_notice()

    def _show_checking_notice(self) -> None:
        """Say a read is out, for as long as it is: the toast's own timer
        is stopped, and what the read comes back with replaces it."""
        window = self.window
        if not window.isVisible():
            return
        window.notices.say("blur", self._CHECKING_NOTICE)
        window.notices.toast._timer.stop()

    def _hide_checking_notice(self) -> None:
        if self.window.notices.toast._text_label.text() == self._CHECKING_NOTICE:
            self.window.notices.toast.hide()

    def _on_finished(
        self, check: SensitiveCheck, lines: list | None, reason: str | None
    ) -> None:
        """A read came back: `lines` of words, or the `reason` there are
        none. On the UI thread -- see `SensitiveCheckRelay`."""
        if check is not self.check:
            return
        self.check = None
        if check.discarded:
            self._drop(check)
        elif reason is not None:
            self._finish_unread(check, reason)
        else:
            self._hide_checking_notice()
            self._checked = QRectF(check.selection)
            self._add_boxes(check, lines)
            if check.then is not None:
                check.then()

    def _drop(self, check: SensitiveCheck) -> None:
        """Read for a selection that has gone. If another was committed
        since, it is that one's turn, and what was held waits on."""
        held = check.then
        if check.recheck and self.start():
            self.check.then = held
            return
        self._hide_checking_notice()
        if check.recheck and held is not None:
            held()

    def _finish_unread(self, check: SensitiveCheck, reason: str) -> None:
        self._waived = QRectF(check.selection)
        self._say_nothing_was_hidden(reason)
        if check.then is None:
            return
        if self.window.outcome != "instant":
            # The bar is still here and so is the notice: what was pressed
            # is dropped, and pressing it again is the yes.
            return
        # Instant finishes and closes in one step, with no bar and no time
        # to read a toast -- so a snip that could not be checked waits for a
        # yes rather than leaving unredacted and unseen.
        if not self.finish_unhidden_anyway(reason):
            self.window.set_selection(None)
            return
        check.then()

    def _add_boxes(self, check: SensitiveCheck, lines: list) -> None:
        """Put a solid `Redact` over each value found, as ordinary marks and one
        step of history: the user can erase any one, and one undo takes the whole
        batch. One taken off stays off.
        """
        window = self.window
        existing = [
            QRectF(mark.start, mark.end).normalized()
            for mark in window.ink.marks
            if isinstance(mark, Redact)
        ]
        removed = [
            QRectF(box.start, box.end).normalized()
            for box in window.ink.auto_boxes
            if not any(box is mark for mark in window.ink.marks)
        ]
        boxes = [
            sensitivecheck.solid_box(window_rect)
            for window_rect in sensitivecheck.rects_to_hide(check, lines, existing, removed)
        ]

        window.ink.auto_boxes.extend(boxes)
        window.ink.store.add_all(boxes)
        if boxes:
            count = len(boxes)
            window.notices.say("blur", ntr("Hid {n} item", "Hid {n} items", count))
