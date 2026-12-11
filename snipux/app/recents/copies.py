"""The last few things snipux copied. `output` holds the list, in memory."""

from __future__ import annotations

from pathlib import Path

from snipux import output
from snipux.app.notices import Notices
from snipux.app.recents.saves import gone
from snipux.i18n import tr

_LABEL_CHARS = 40


class RecentCopies:
    """What can be copied again, and copying it."""

    def __init__(self, notices: Notices):
        self._notices = notices

    def live(self) -> list:
        """What was copied and can be copied again: a copied recording is a
        reference to a file, and there is nothing to list once it is gone."""
        return [
            item for item in output.copy_history()
            if item.kind != "file" or item.value.exists()
        ]

    def still_there(self, path: Path) -> bool:
        """Whether `path` can be copied, saying so when it cannot. Copying a
        file puts a reference to it on the clipboard, so a missing one would
        copy without complaint and paste nothing."""
        if path.exists():
            return True
        self._notices.say(gone(path))
        return False

    def recopy(self, item) -> None:
        if item.kind == "file" and not self.still_there(item.value):
            return
        output.recopy(item)
        self._notices.confirm(tr("Copied to clipboard"))


def label(item) -> str:
    when = item.copied_at.strftime("%H:%M")
    if item.kind == "image":
        size = tr("Picture {width}×{height}", width=item.value.width(), height=item.value.height())
        return f"{size}  ·  {when}"
    if item.kind == "file":
        return f"{item.value.name}  ·  {when}"
    # The first line only, and not all of that: a menu row is not the
    # place to read a paragraph of recognised text.
    text = " ".join(item.value.split())
    if len(text) > _LABEL_CHARS:
        text = text[: _LABEL_CHARS - 1] + "…"
    return f"“{text}”  ·  {when}"
