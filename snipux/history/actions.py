"""What can be done with something copied or saved."""

from __future__ import annotations

from enum import Enum

from ..i18n import tr
from .entries import Entry, file_of, is_recording, text_of


class Action(Enum):
    COPY = "Copy"
    SAVE = "Save"
    EDIT = "Edit"
    PIN = "Pin"
    FLOAT = "Float on screen"
    FOLDER = "Show in Folder"
    DELETE = "Delete"

    @property
    def label(self) -> str:
        """What its button says, in the language in use. Not the value:
        two translations alike would make two members one."""
        return _LABELS[self]

    @property
    def keys(self) -> str:
        """What does it from the keyboard, or nothing."""
        return _KEYS.get(self, "")


_LABELS = {
    Action.COPY: tr("Copy"),
    Action.SAVE: tr("Save"),
    Action.EDIT: tr("Edit"),
    Action.PIN: tr("Pin"),
    Action.FLOAT: tr("Float on screen"),
    Action.FOLDER: tr("Show in Folder"),
    Action.DELETE: tr("Delete"),
}

_KEYS = {
    Action.COPY: "Enter",
    Action.SAVE: "Ctrl S",
    Action.EDIT: "E",
    Action.PIN: "P",
    Action.DELETE: "Del",
}


def actions_for(entry: Entry, *, can_float: bool) -> list[Action]:
    """Words are only copied, kept or thrown away. A file that is already
    saved still takes Save, which says where it is."""
    if text_of(entry) is not None:
        return [Action.COPY, Action.PIN, Action.DELETE]
    path = file_of(entry)
    actions = [Action.COPY]
    # A copied recording is a temporary file: there is no saving it from here.
    if path is None or not _is_copy(entry):
        actions.append(Action.SAVE)
    actions += [Action.EDIT, Action.PIN]
    if can_float and not is_recording(entry):
        actions.append(Action.FLOAT)
    if path is not None:
        actions.append(Action.FOLDER)
    return [*actions, Action.DELETE]


def _is_copy(entry: Entry) -> bool:
    return hasattr(entry, "kind")
