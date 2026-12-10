"""Hide sensitive over a picture many screens tall.

Read a stretch at a time, off the UI thread: text recognition shrinks what is
too tall for it, and a page shrunk to fit is a page it cannot read.
Stretches are in the picture's physical pixels; the rects found are in
logical ones, from its top left corner.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from snipux import log, sensitive
from snipux.i18n import tr
from snipux.overlay.sensitivecheck import SensitiveCheck, hide_list, rects_to_hide
from snipux.worker import Worker

# Rows to a stretch, and how many of them the next repeats, so that a line or
# a label and its value is never only half in view.
_STRETCH, _REPEATED = 1600, 200


def stretches(rows: int) -> list[tuple[int, int]]:
    """(top, rows) of each, covering all of `rows`."""
    tops = [0]
    while tops[-1] + _STRETCH < rows:
        tops.append(tops[-1] + _STRETCH - _REPEATED)
    return [(top, min(_STRETCH, rows - top)) for top in tops]


def rects_in(
    picture: QImage, ratio: float, recognize, custom: sensitive.CustomList
) -> list[QRectF]:
    """Where to put a solid box, at `ratio` physical pixels to a logical one.

    Raises what `recognize` does: a stretch that could not be read is a
    picture that was not checked.
    """
    found: list[QRectF] = []
    for top, rows in stretches(picture.height()):
        part = picture.copy(0, top, picture.width(), rows)
        place = SensitiveCheck(
            selection=QRectF(0, top / ratio, picture.width() / ratio, rows / ratio),
            scale_x=ratio, scale_y=ratio, custom=custom,
        )
        found += rects_to_hide(place, recognize(part), found)
    return found


def read(
    picture: QImage,
    ratio: float,
    recognize,
    then: Callable[[list[QRectF] | None, str | None], None],
) -> None:
    """Find what to hide in the background, and call `then` on this thread
    with the rects, or with the reason there are none."""
    custom = hide_list()

    def answer(rects, error: Exception | None) -> None:
        worker.stop()
        if isinstance(error, sensitive.RecognitionFailed):
            then(None, str(error))
        elif error is not None:
            log.note(f"Note: text recognition stopped unexpectedly: {error!r}")
            then(None, tr("text recognition stopped unexpectedly"))
        else:
            then(rects, None)

    worker = Worker("snipux-hide-sensitive")
    worker.run(lambda: rects_in(picture, ratio, recognize, custom), answer)
