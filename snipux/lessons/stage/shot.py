"""A picture of one of the app's real widgets, and where its controls are.

The lessons show the bars and menus a snip really puts up, not drawings of
them, so a lesson never shows a button that has moved or been renamed. Each
is built, laid out without ever reaching the screen, painted into a pixmap
and thrown away.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, QRectF, QSizeF, Qt
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import QWidget


@dataclass
class Prop:
    """`targets` are in the picture's logical pixels."""

    picture: QPixmap
    targets: dict[str, QRectF] = field(default_factory=dict)

    @property
    def size(self) -> QSizeF:
        ratio = self.picture.devicePixelRatio()
        return QSizeF(self.picture.width() / ratio, self.picture.height() / ratio)


def shot(widget: QWidget, targets: dict[str, QWidget] | None = None) -> Prop:
    """Lay `widget` out off screen, paint it, and let it go."""
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    widget.show()
    if widget.layout() is not None:
        widget.layout().activate()
    widget.adjustSize()
    picture = _painted(widget)
    found = {
        name: QRectF(QPoint(child.mapTo(widget, QPoint(0, 0))), child.size().toSizeF())
        for name, child in (targets or {}).items()
    }
    widget.hide()
    widget.deleteLater()
    return Prop(picture, found)


def _painted(widget: QWidget) -> QPixmap:
    ratio = _pixel_ratio()
    picture = QPixmap(widget.size() * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    widget.render(picture)
    return picture


def _pixel_ratio() -> float:
    # The lesson is scaled down a little to fit; one step finer keeps the
    # bars' words sharp on an ordinary screen.
    screen = QGuiApplication.primaryScreen()
    return max(2.0, screen.devicePixelRatio() if screen is not None else 1.0)
