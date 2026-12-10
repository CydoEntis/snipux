"""The grid's filters, and which of the recents each lets through."""

from __future__ import annotations

from ...i18n import tr
from ..catalog import Catalog
from ..describing import RECORDING, SCREENSHOT, kind_of
from ..entries import Entry

ALL, SCREENSHOTS, RECORDINGS, PINNED = "all", "screenshots", "recordings", "pinned"
# In the order their chips are in.
FILTERS = {
    ALL: tr("All"),
    SCREENSHOTS: tr("Screenshots"),
    RECORDINGS: tr("Recordings"),
    PINNED: tr("Pinned"),
}


def keeps(name: str, entry: Entry, catalog: Catalog) -> bool:
    if name == SCREENSHOTS:
        return kind_of(entry) == SCREENSHOT
    if name == RECORDINGS:
        return kind_of(entry) == RECORDING
    if name == PINNED:
        return catalog.is_pinned(entry)
    return True
