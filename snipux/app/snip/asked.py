"""Snips an AI tool asked the user for (`snipux mcp`'s ask_user_to_snip).

The snip is the user's own, and goes wherever their snips go. The AI tool is
answered as well: with a file, which a snip only copied is written to for
the purpose, or with the user having closed the overlay without one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtGui import QImage

from snipux import history, output, setup_desktop
from snipux.app.recents.saves import RecentSaves
from snipux.app.transport import SnipReply


class AskedSnips:
    def __init__(self, saves: RecentSaves):
        self._saves = saves
        self._waiting: list[SnipReply] = []

    @property
    def is_waiting(self) -> bool:
        return bool(self._waiting)

    def wait(self, reply: SnipReply) -> None:
        self._waiting.append(reply)

    def taken(self, image: QImage, path: Path | None) -> None:
        """A snip was taken: `path` is where it was saved, or None where it
        was only copied, or opened in the editor unsaved."""
        if not self._waiting:
            return
        if path is None:
            try:
                path = self._write(image)
            except OSError as exc:
                self.failed(f"The snip was taken but could not be saved: {exc}")
                return
        self._answer(lambda reply: reply.taken(path))

    def cancelled(self) -> None:
        """The user closed the overlay, or what it started, without a picture."""
        self._answer(lambda reply: reply.cancelled())

    def failed(self, reason: str) -> None:
        self._answer(lambda reply: reply.failed(reason))

    def _write(self, image: QImage) -> Path:
        """Where the AI tool can read it: beside the user's saved snips, and on
        Recent with them."""
        path = output.save_image(image, setup_desktop.load_save_folder())
        # The picture is in hand; the list would otherwise read it back.
        history.remember_thumbnail(path, image)
        self._saves.add(path)
        return path

    def _answer(self, answer: Callable[[SnipReply], None]) -> None:
        waiting, self._waiting = self._waiting, []
        for reply in waiting:
            answer(reply)
