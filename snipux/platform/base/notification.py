"""A desktop notification with things to do about it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QImage

# The action a click on the notification itself asks for. The name is the
# freedesktop one, so it is never shown as a button.
CLICKED = "default"


@dataclass(frozen=True)
class ActionNotification:
    title: str
    body: str
    # Shown beside the words.
    picture: QImage
    # (key, label) for each button, in order, with `CLICKED` among them.
    actions: tuple[tuple[str, str], ...]
