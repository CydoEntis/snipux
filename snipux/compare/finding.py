"""What changed between two pictures."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QImage

from snipux.i18n import ntr, tr

from .boxes import boxes
from .cells import changed_cells, columns
from .grouping import groups
from .mask import changed_pixels, overlap


@dataclass(frozen=True)
class Differences:
    older_size: QSize
    newer_size: QSize
    # In image pixels, the same place in both: they are compared from their
    # top left corners.
    boxes: list[QRect] = field(default_factory=list)

    @property
    def compared(self) -> QSize:
        return self.older_size.boundedTo(self.newer_size)

    @property
    def sizes_differ(self) -> bool:
        return self.older_size != self.newer_size

    def said(self) -> str:
        count = len(self.boxes)
        changes = ntr("{n} change", "{n} changes", count) if count else tr("No differences")
        if not self.sizes_differ:
            return changes
        size = self.compared
        return tr(
            "{changes}  ·  Sizes differ: compared the top left {width} × {height}",
            changes=changes, width=size.width(), height=size.height(),
        )


def compare(older: QImage, newer: QImage) -> Differences:
    """Safe off the UI thread: it paints on images, never on a widget."""
    found = Differences(older.size(), newer.size())
    if overlap(older, newer).isEmpty():
        return found
    mask = changed_pixels(older, newer)
    cell_groups = groups(changed_cells(mask), columns(mask))
    return Differences(found.older_size, found.newer_size, boxes(mask, cell_groups))
