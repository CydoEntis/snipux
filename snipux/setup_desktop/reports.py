"""What binding a shortcut says happened, in a form that can be told apart
without reading it: the words are in the user's language."""

from __future__ import annotations

from ..i18n import tr

# Before a report of something that did not work. One translation, so the
# one place that takes it off again (`shortcut_problem`) finds it.
NOTE = tr("Note: ")


class Bound(str):
    """A report that the shortcut is bound and works -- just now, or by
    Snipux already. Anything else that binding reports is a problem."""
