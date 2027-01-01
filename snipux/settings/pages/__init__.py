"""The pages, in the sidebar's order. A package each, so that a page is
changed without touching another."""

from .ai import AiToolsPage
from .editing import EditingPage
from .general import GeneralPage
from .help import HelpPage
from .markup import MarkupPage
from .privacy import PrivacyPage
from .pro import ProPage
from .recording import RecordingPage
from .screenshots import ScreenshotsPage
from .shortcuts import ShortcutsPage
from .updates import UpdatesPage

PAGES = (
    GeneralPage, ShortcutsPage, ScreenshotsPage, RecordingPage, EditingPage, MarkupPage,
    PrivacyPage, AiToolsPage, HelpPage, UpdatesPage, ProPage,
)


def shown_pages() -> tuple:
    """The pages this run has: Pro only while it is enforced."""
    return tuple(page for page in PAGES if page.is_shown())


__all__ = ["PAGES", "shown_pages"]
