"""The first-run tour: a few pages that show a new user the shortcuts.

Opened by `app` -- once by itself, on the first launch, and again whenever
the tray or Settings asks. `app` finds which shortcuts are bound and hands
them to `tour_pages`; nothing here reads a setting.
"""

from .pages import RECENTS, RECORD, SNIP, TEXT, Page, tour_pages
from .window import TourWindow

__all__ = ["RECENTS", "RECORD", "SNIP", "TEXT", "Page", "TourWindow", "tour_pages"]
