"""The tall picture as it grows: frames cut into strips of native pixels."""

from __future__ import annotations

from PySide6.QtGui import QImage

# A painter cannot address rows past 32767 and JPEG stops at 65535, so the
# picture ends while everything snipux can do with it still works.
MAX_ROWS = 30_000
# Four bytes a pixel, and Qt reads no image file over 256 MB back.
MAX_PIXELS = 60_000_000


def row_limit(width: int) -> int:
    return min(MAX_ROWS, MAX_PIXELS // max(width, 1))


class TallPicture:
    """Strips, top to bottom. The last frame is kept whole until the next one
    says where it is cut, so whatever is at its bottom edge can still go."""

    def __init__(self, first: QImage):
        self._strips: list[QImage] = []
        self._last = first
        # The row of `_last` its strip starts at.
        self._last_from = 0
        self._strip_rows = 0

    @property
    def rows(self) -> int:
        return self._strip_rows + self._last.height() - self._last_from

    @property
    def is_full(self) -> bool:
        return self.rows >= row_limit(self._last.width())

    def add(self, frame: QImage, offset: int, seam: int) -> None:
        """`frame` sits `offset` rows below the last one; take it from its row
        `seam` down, and the last one up to there."""
        self._keep(self._last, self._last_from, seam + offset)
        self._last, self._last_from = frame, seam

    def image(self) -> QImage:
        """Everything so far as one picture, cut at `row_limit`."""
        last = self._last
        rows = min(self.rows, row_limit(last.width()))
        whole = QImage(last.width(), rows, QImage.Format.Format_RGB32)
        if whole.isNull():
            return whole
        target = whole.bits()
        target = target[:whole.sizeInBytes()]
        filled = 0
        for strip in [*self._strips, _cut(last, self._last_from, last.height())]:
            part = strip.constBits()[:strip.sizeInBytes()].tobytes()
            part = part[: whole.sizeInBytes() - filled]
            target[filled : filled + len(part)] = part
            filled += len(part)
        return whole

    def _keep(self, frame: QImage, first: int, end: int) -> None:
        self._strips.append(_cut(frame, first, end))
        self._strip_rows += end - first


def _cut(frame: QImage, first: int, end: int) -> QImage:
    return frame.copy(0, first, frame.width(), end - first).convertToFormat(
        QImage.Format.Format_RGB32
    )
