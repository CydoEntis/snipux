"""What can be done with something copied or saved."""

from __future__ import annotations

from enum import Enum

from .entries import Entry, file_of, is_recording, text_of


class Action(Enum):
    COPY = "Copy"
    EDIT = "Edit"
    PIN = "Pin"
    SAVE = "Save"
    FOLDER = "Show in Folder"
    DELETE = "Delete"


def actions_for(entry: Entry, *, can_pin: bool) -> list[Action]:
    if text_of(entry) is not None:
        return [Action.COPY, Action.DELETE]
    actions = [Action.COPY, Action.EDIT]
    if can_pin and not is_recording(entry):
        actions.append(Action.PIN)
    actions.append(Action.SAVE if file_of(entry) is None else Action.FOLDER)
    return [*actions, Action.DELETE]
