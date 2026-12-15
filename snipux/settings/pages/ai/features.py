"""What an AI app can do through Snipux, a line each: the tools
`snipux mcp` offers (snipux/mcp/tools/), in words a person uses."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .... import design
from ....i18n import tr
from ... import kit
from ...kit import palette

_ICON = 18


def _features() -> list[tuple[str, str, str]]:
    return [
        ("camera", tr("Take screenshots"),
         tr("The whole desktop, one screen, one window or an area.")),
        ("select", tr("Ask you to show it"),
         tr("Snipux opens a snip with the AI's question across the top. "
            "Nothing reaches the AI unless you take the snip.")),
        ("record", tr("Record the screen"),
         tr("For a few seconds, or until it says stop, with or without sound.")),
        ("scissors", tr("Trim and export recordings"),
         tr("Cut the ends or the long pauses, and export MP4, WebM, GIF or the sound alone.")),
        ("text", tr("Read text"), tr("The words in a picture or on the screen.")),
        ("pen", tr("Mark up pictures"),
         tr("Arrows, boxes, words, blur and numbered steps, or a picture on a backdrop.")),
        ("copy", tr("Copy and open"),
         tr("Put a picture on your clipboard, or open it in the Snipux editor.")),
        ("monitor", tr("Know your screens and windows"),
         tr("Which screens you have, and which windows are open where.")),
    ]


def features_card() -> kit.Card:
    return kit.Card(*[_feature(*feature) for feature in _features()])


def _feature(icon: str, name: str, note: str) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(palette.ROW_PAD_H, 12, palette.ROW_PAD_H, 12)
    line.setSpacing(14)
    line.addWidget(_icon(icon), 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(2)
    words.addWidget(kit.label(name))
    words.addWidget(kit.description(note))
    line.addLayout(words, 1)
    return row


def _icon(name: str) -> QLabel:
    picture = QLabel()
    picture.setFixedSize(_ICON + 14, _ICON + 14)
    picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
    picture.setPixmap(design.icon(name, palette.TEXT).pixmap(QSize(_ICON, _ICON)))
    picture.setStyleSheet(f"background: {palette.BG_CHIP}; border-radius: 8px;")
    return picture
