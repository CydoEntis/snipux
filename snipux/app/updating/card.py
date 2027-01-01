"""The card that says there is an update."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from snipux import updates
from snipux.app.tray.artwork import load_app_icon
from snipux.i18n import tr
from snipux.resultcard import CardAction, CardContent, ResultCard, look

# Nobody was waiting for this one, so it is given longer to be noticed.
_STAYS_MS = 20_000
_RATIO = 2
_ICON_PX = 44


def update_card(version: str, on_update: Callable[[], None]) -> CardContent:
    return CardContent(
        tr("An update is ready"),
        _picture(),
        detail=f"Snipux {updates.shown(version)}",
        actions=(
            CardAction("save", tr("Update now"), lambda card: card.leave_for("save", on_update)),
            CardAction("timer", tr("Later"), ResultCard.close),
        ),
        news=True,
        stays_ms=_STAYS_MS,
        spoken=tr("Snipux {version} is available", version=updates.shown(version)),
    )


def _picture() -> QImage:
    """The app's icon in the middle of the thumbnail's box."""
    image = QImage(
        look.THUMB_W * _RATIO, look.THUMB_H * _RATIO, QImage.Format.Format_ARGB32_Premultiplied
    )
    image.fill(QColor("#24282d"))
    side = _ICON_PX * _RATIO
    box = QRect(0, 0, side, side)
    box.moveCenter(image.rect().center())
    painter = QPainter(image)
    load_app_icon().paint(painter, box, Qt.AlignmentFlag.AlignCenter)
    painter.end()
    return image
