"""The result card for a saved replay: a frame of it, its length, and Edit,
Show in folder and Delete -- which can be taken back for a few seconds."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from snipux.app.recents.actions import EntryActions
from snipux.app.recorder.finished import TakeCard
from snipux.history import Action
from snipux.i18n import tr
from snipux.resultcard import CardAction, CardContent, ResultCard


class ReplayCard(TakeCard):
    """`entry_actions` is Recents' own, so a delete here is a delete there,
    with the same undo."""

    def __init__(self, cards, editors, saves, notices, entry_actions: EntryActions):
        super().__init__(cards, editors, saves, notices)
        self._entries = entry_actions

    def show_replay(self, landed: Path, length: str) -> bool:
        return self.show(landed, length, copied=False, near=None, title=tr("Replay saved"))

    def _actions(self, landed: Path, copied: bool) -> tuple[CardAction, ...]:
        return (
            CardAction("edit", tr("Edit"), partial(self._edit, landed)),
            CardAction("folder", tr("Show in folder"), partial(self._show_folder, landed)),
            CardAction("trash", tr("Delete"), partial(self.delete, landed), icon_only=True),
        )

    def _edit(self, landed: Path, card: ResultCard) -> None:
        card.leave_for("edit", partial(self._open, landed))

    def delete(self, landed: Path, card: ResultCard) -> None:
        """Off the list and the card at once; the file goes to the trash
        once the undo has run out."""
        if self._posters is not None:
            self._posters.stop()
        done = self._entries.do(Action.DELETE, landed)
        undo = CardAction("undo", tr("Undo"), self._undo)
        card.show_content(CardContent(
            done.said or tr("Deleted"), card.thumbnail.picture,
            detail=landed.name, duration=card.thumbnail.duration, actions=(undo,),
        ))

    def _undo(self, card: ResultCard) -> None:
        restored = self._entries.undo().select is not None
        card.done(tr("Restored") if restored else tr("It was already deleted"), "undo")
