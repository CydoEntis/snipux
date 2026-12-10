"""The pages, in the sidebar's order. A package each, so that a page is
changed without touching another."""

from .general import GeneralPage
from .markup import MarkupPage
from .privacy import PrivacyPage
from .recording import RecordingPage
from .screenshots import ScreenshotsPage
from .shortcuts import ShortcutsPage

PAGES = (
    GeneralPage, ShortcutsPage, ScreenshotsPage, RecordingPage, MarkupPage, PrivacyPage,
)

__all__ = ["PAGES"]
