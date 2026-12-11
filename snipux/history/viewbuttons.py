"""The row of buttons under the preview."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton, QWidget

from ..i18n import tr
from .actions import Action
from .buttons import go_button, text_button
from .pill import ICONS

# Said by their icon alone: the row has to fit under the picture.
_BARE = (Action.FOLDER, Action.DELETE)


def preview_button(action: Action, pinned: bool, parent: QWidget) -> QPushButton:
    label = tr("Unpin") if action is Action.PIN and pinned else action.label
    if action is Action.COPY:
        button = go_button(label, parent, icon=ICONS[action])
    else:
        button = text_button(label, parent, icon=ICONS[action])
    if action in _BARE:
        button.setText("")
        button.setToolTip(label)
    button.setAccessibleName(label)
    return button
