"""Where on the studio's one page each part is drawn."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize

_GAP = 4
_WIDEST = 1400
# So that a part a pixel wider does not have the page made anew.
_STEP = 64


class Atlas:
    """A place for each part, which it keeps for as long as it keeps its
    size: the picture of it there now stays good until the next is drawn."""

    def __init__(self, corner: QSize):
        self._corner = QRect(0, 0, corner.width(), corner.height())
        self.places: dict[object, QRect] = {}

    def place(self, sizes: dict[object, QSize]) -> dict[object, QRect]:
        """Room for exactly these, by whatever names them."""
        kept = {
            name: rect for name, rect in self.places.items()
            if name in sizes and rect.size() == sizes[name]
        }
        self.places = kept
        for name, size in sizes.items():
            if name not in kept:
                kept[name] = self._free(size)
        return kept

    def size(self) -> QSize:
        """Of the page that holds them all."""
        whole = self._corner
        for rect in self.places.values():
            whole = whole.united(rect)
        return QSize(_rounded(whole.width()), _rounded(whole.height()))

    def _free(self, size: QSize) -> QRect:
        taken = [self._corner, *self.places.values()]
        rows = sorted({0, *(rect.bottom() + 1 + _GAP for rect in taken)})
        columns = sorted({0, *(rect.right() + 1 + _GAP for rect in taken)})
        for top in rows:
            for left in columns:
                rect = QRect(left, top, size.width(), size.height())
                fits = left == 0 or rect.right() < _WIDEST
                if fits and not any(rect.intersects(each) for each in taken):
                    return rect
        raise AssertionError("the row under everything is always free")


def _rounded(length: int) -> int:
    return -(-length // _STEP) * _STEP
