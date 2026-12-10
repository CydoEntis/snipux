"""What can be done with something copied or saved."""

from __future__ import annotations

from enum import Enum

from ..i18n import tr
from .entries import Entry, file_of, is_recording, text_of


class Action(Enum):
    COPY = "Copy"
    EDIT = "Edit"
    PIN = "Pin"
    SAVE = "Save"
    FOLDER = "Show in Folder"
    DELETE = "Delete"

    @property
    def label(self) -> str:
        """What its button says, in the language in use. Not the value:
        two translations alike would make two members one."""
        return _LABELS[self]


_LABELS = {
    Action.COPY: tr("Copy"),
    Action.EDIT: tr("Edit"),
    Action.PIN: tr("Pin"),
    Action.SAVE: tr("Save"),
    Action.FOLDER: tr("Show in Folder"),
    Action.DELETE: tr("Delete"),
}


def actions_for(entry: Entry, *, can_pin: bool) -> list[Action]:
    if text_of(entry) is not None:
        return [Action.COPY, Action.DELETE]
    actions = [Action.COPY, Action.EDIT]
    if can_pin and not is_recording(entry):
        actions.append(Action.PIN)
    actions.append(Action.SAVE if file_of(entry) is None else Action.FOLDER)
    return [*actions, Action.DELETE]
