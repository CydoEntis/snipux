"""One Hide sensitive read: the record of a read that is out, the worker
that does it off the UI thread, and which rectangles its answer says to
cover.

`OverlayWindow` owns the state machine -- when a read starts, what waits
on it, what the user is told -- because every step of that touches the
window: the selection, the toast, what Copy or Save was about to do. What
lives here is the part that does not: the `SensitiveCheck` a read is
tracked by, the relay and worker that carry recognition to another thread
and its answer back, and `rects_to_hide`, which turns recognised lines
into the boxes to add.

Separate from `sensitive`, which finds sensitive values in text and
knows nothing of threads, windows or where a selection is. Nothing in
this module imports the overlay's window.

Coordinates: recognition runs on a crop of the frozen frame and answers
in that crop's image pixels; `rects_to_hide` returns window-local logical
rects, the space marks live in.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, QRectF, Signal
from PySide6.QtGui import QColor, QImage

from snipux import design, log, sensitive, setup_desktop
from snipux.i18n import tr
from snipux.shapes import Redact


@dataclass(eq=False)
class SensitiveCheck:
    """One Hide sensitive read that is still out with the recogniser.

    Compared by identity: it is also the token its own result comes back
    with, which is how a late answer is told from the current one.
    """

    # The selection that was read, in window coordinates, and that crop's
    # image pixels per logical unit on each axis -- what turns a word's
    # rect in the recognised image back into a place on this window.
    selection: QRectF
    scale_x: float
    scale_y: float
    custom: sensitive.CustomList
    # What Copy, Save, Open, Pin or an instant snip asked for while this
    # was out. Run once the boxes are on, never before.
    then: Callable[[], None] | None = None
    # The selection this read was for is gone or was replaced: its answer
    # is thrown away...
    discarded: bool = False
    # ...and, when another selection was committed meanwhile, that one is
    # read as soon as this comes back. One recognition at a time.
    recheck: bool = False


class SensitiveCheckRelay(QObject):
    """Carries one recognition result from its worker thread to the UI thread.

    Its own object, one per read, not a signal on the overlay: a worker can
    outlive the window it read for, and emitting through a window Qt has
    already deleted raises in the worker. The application keeps this one
    until its read is over (`worker.start_thread`), and a connection to a
    deleted overlay is simply gone.
    """

    finished = Signal(object, object, object)  # check, lines | None, reason | None


def recognize_for_check(recognize, image: QImage, check: SensitiveCheck, relay) -> None:
    """The worker thread's whole job: read `image`, and say what came of it.

    `image` is this thread's own copy and nothing here touches a widget;
    the result goes back as a queued signal.
    """
    try:
        lines, reason = recognize(image), None
    except sensitive.RecognitionFailed as failure:
        lines, reason = None, str(failure)
    except Exception as exc:  # noqa: BLE001 -- the thread's outer boundary
        # Anything left uncaught would end the thread with no answer, and
        # the overlay would wait for one for ever with the snip held.
        log.note(f"Note: text recognition stopped unexpectedly: {exc!r}")
        lines, reason = None, tr("text recognition stopped unexpectedly")
    relay.finished.emit(check, lines, reason)


# Logical pixels added around each hidden value. OCR's word boxes sit
# tight on the glyphs, and the anti-aliased edges, descenders and
# accents that fall just outside them are exactly the slivers that
# make a covered value guessable.
HIDE_PADDING = 2.0

# A found value already this much covered by an existing solid box is
# not boxed again -- selecting a second region over the same text must
# not stack a duplicate of every box, each needing its own erase.
HIDE_ALREADY_COVERED = 0.9

# Two found boxes overlapping this much (of the smaller) are one value
# found twice -- recognition reads small selections at two sizes, and
# both reads usually find the same words -- and become one box.
HIDE_SAME_VALUE = 0.5


def rects_to_hide(
    check: SensitiveCheck,
    lines: list,
    existing: list[QRectF],
    removed: list[QRectF] | tuple = (),
) -> list[QRectF]:
    """Where a solid box should go for each value `sensitive.find_sensitive`
    flags in `lines` -- including whatever the user added to their own
    hide list -- as window-local logical rects. `existing` is the solid
    boxes already on the snip, in that same space; a value one of them
    covers gets no second box. `removed` is the boxes an earlier read put
    down and the user took off again: the same value is not boxed again,
    however many times the selection is read.

    Coordinates: recognition happened on `Frame.crop`'s image, so every
    rect comes back in *cropped-image pixels*. Marks live in window
    coordinates. The mapping is the exact inverse of the one
    `shapes.render_selection` applies at export -- divide by that crop's
    own per-axis image-pixels-per-logical-unit ratio, then add the
    selection's origin -- which is what keeps a box over its word on a
    scaled display, where the two spaces differ by that ratio.
    """
    selection, scale_x, scale_y = check.selection, check.scale_x, check.scale_y
    existing = list(existing)
    pad = HIDE_PADDING
    found = [
        QRectF(
            selection.x() + image_rect.x() / scale_x - pad,
            selection.y() + image_rect.y() / scale_y - pad,
            image_rect.width() / scale_x + 2 * pad,
            image_rect.height() / scale_y + 2 * pad,
        )
        for image_rect in (
            finding.image_rect for finding in sensitive.find_sensitive(lines, check.custom)
        )
    ]
    rects = []
    for window_rect in _merge_same_values(found):
        if _already_covered(window_rect, existing):
            continue
        # A looser match than "covered": two reads of one value land a
        # pixel or two apart, and a box taken off must not come back for it.
        if any(_same_value(window_rect, gone) for gone in removed):
            continue
        existing.append(window_rect)
        rects.append(window_rect)
    return rects


def _merge_same_values(rects: list[QRectF]) -> list[QRectF]:
    """`rects` with every pair that is the same value found twice
    replaced by their union. The union, not either one: the two reads
    rarely agree to the pixel, and covering both is what guarantees
    neither leaves an edge of the value showing."""
    merged: list[QRectF] = []
    for rect in rects:
        rect = QRectF(rect)
        joined = True
        while joined:
            joined = False
            for other in merged:
                if _same_value(rect, other):
                    merged.remove(other)
                    rect = rect.united(other)
                    joined = True
                    break
        merged.append(rect)
    return merged


def _same_value(a: QRectF, b: QRectF) -> bool:
    overlap = a.intersected(b)
    smaller = min(a.width() * a.height(), b.width() * b.height())
    return smaller > 0 and overlap.width() * overlap.height() >= smaller * HIDE_SAME_VALUE


def _already_covered(rect: QRectF, covers: list[QRectF]) -> bool:
    area = rect.width() * rect.height()
    if area <= 0:
        return True
    for cover in covers:
        overlap = rect.intersected(cover)
        if overlap.width() * overlap.height() >= area * HIDE_ALREADY_COVERED:
            return True
    return False


def hide_list() -> sensitive.CustomList:
    """Read per capture, not once at start-up: editing the list in Settings
    takes effect on the next one. Guarded because a capture must never fail
    over a settings file -- the worst a broken list may cost is the boxes it
    would have added.
    """
    try:
        return sensitive.custom_list(setup_desktop.load_hide_list())
    except OSError:
        return sensitive.custom_list(None)


def solid_box(rect: QRectF) -> Redact:
    """What covers one found value, in the space `rect` is in."""
    return Redact(
        colour=QColor("#000000"),
        stroke_width=design.tokens.Metric.STROKE_DEFAULT,
        start=rect.topLeft(),
        end=rect.bottomRight(),
    )
