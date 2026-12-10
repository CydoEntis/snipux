"""Where the hide list is kept, and a button to open it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ....i18n import tr
from ....winchrome import mono_font
from ... import kit
from ...kit import palette

_FILL = "#1A1D21"


class FileRow(QWidget):
    def __init__(self, path: Path):
        super().__init__()
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addWidget(
            kit.description(
                tr("Kept as plain text, so you can edit it by hand or copy it to "
                   "another machine.")
            )
        )
        self.path = _path_label(str(path))
        words.addWidget(self.path)
        self.open_button = kit.Button(tr("Open file"))
        row = QHBoxLayout(self)
        row.setContentsMargins(
            palette.ROW_PAD_H, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
        )
        row.setSpacing(palette.ROW_GAP)
        row.addLayout(words, 1)
        row.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def card_fill(self) -> str:
        return _FILL


def _path_label(path: str) -> QLabel:
    label = QLabel(path)
    label.setProperty("kit", "description")
    label.setFont(mono_font(12))
    label.setToolTip(path)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setTextFormat(Qt.TextFormat.PlainText)
    # Wraps at its slashes rather than being cut off, and one long folder
    # name must still not widen the page.
    label.setWordWrap(True)
    policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    policy.setHeightForWidth(True)
    label.setSizePolicy(policy)
    return label
