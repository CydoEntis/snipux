"""A guide and its steps."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QSize
from PySide6.QtGui import QImage

from .spot import mark_spot

# A guide of more than this is several guides.
MOST_STEPS = 200


@dataclass(eq=False)
class Step:
    """`png` is its picture with the spot already on it: written small, as a
    screen's worth of pixels for each would be gigabytes by the end."""

    png: bytes
    size: QSize
    words: str = ""

    @property
    def picture(self) -> QImage:
        return QImage.fromData(self.png, "PNG")


@dataclass
class Guide:
    title: str = ""
    steps: list[Step] = field(default_factory=list)

    def move(self, step: Step, by: int) -> None:
        at = self.steps.index(step)
        to = max(0, min(len(self.steps) - 1, at + by))
        self.steps.insert(to, self.steps.pop(at))

    def remove(self, step: Step) -> None:
        self.steps.remove(step)


def make_step(picture: QImage, spot: QPointF | None, words: str = "") -> Step:
    """`spot`, in `picture`'s pixels, is where it was clicked. Any thread."""
    if spot is not None:
        picture = mark_spot(picture, spot)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    picture.save(buffer, "PNG")
    return Step(bytes(data), picture.size(), words)
