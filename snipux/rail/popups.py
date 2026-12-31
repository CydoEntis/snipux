"""The one menu that is open over a window."""

from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, Signal
from PySide6.QtWidgets import QWidget

from . import motion, style
from .button import RailButton


class MenuHost(QObject):
    """Opens menus as children of `host`, one at a time. The button a menu
    opened from is told, so its triangle or chevron shows it.

    Whoever owns the window closes it for Escape, for a press on the picture
    and for a tool picked; a press on the menu itself never gets there.
    """

    changed = Signal()

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._menu: QWidget | None = None
        self._button: RailButton | None = None
        self._motion = motion.MENU_UP

    @property
    def current(self) -> QWidget | None:
        """The open menu. One that something else hid is not open."""
        if self._menu is not None and self._menu.isHidden():
            self._release()
        return self._menu

    @property
    def is_open(self) -> bool:
        return self.current is not None

    def open(
        self, menu: QWidget, button: QWidget, *, side: str = "up", align: str = "left",
        area: QRect | None = None,
    ) -> None:
        """Put `menu` up on `side` ("up" or "down") of `button`, flipped where
        that side has no room. `align` is "left", "center" or "right";
        `area`, host-local, is where it must fit: the whole host if not
        given."""
        self.close()
        host = self.parent()
        menu.setParent(host)
        if hasattr(menu, "fit"):
            menu.fit()
        else:
            menu.adjustSize()
        anchor = QRect(button.mapTo(host, QPoint(0, 0)), button.size())
        position, side = _place(anchor, menu.size(), area or host.rect(), side, align)
        if hasattr(menu, "tip_side"):
            menu.tip_side = "above" if side == "up" else "below"
        menu.move(position)
        menu.show()
        menu.raise_()
        self._menu = menu
        self._button = button if isinstance(button, RailButton) else None
        if self._button is not None:
            self._button.set_open(True, side)
        self._motion = motion.MENU_UP if side == "up" else motion.MENU_DOWN
        # For whoever paints it to play again: a page's picture of it takes a
        # moment, and the menu had come in before there was anything to see.
        menu.comes_in = self._motion
        motion.appear(menu, self._motion)
        self.changed.emit()

    def toggle(
        self, menu: QWidget, button: QWidget, *, side: str = "up", align: str = "left"
    ) -> None:
        if self.current is menu:
            self.close()
        else:
            self.open(menu, button, side=side, align=align)

    def close(self, *, animate: bool = True) -> bool:
        """Close the open menu, and say whether there was one."""
        menu = self.current
        if menu is None:
            return False
        self._release()
        if animate:
            motion.vanish(menu, self._motion)
        else:
            menu.hide()
        self.changed.emit()
        return True

    def contains(self, pos: QPoint) -> bool:
        """Whether `pos`, in the host's coordinates, is on the open menu."""
        menu = self.current
        return menu is not None and menu.geometry().contains(pos)

    def _release(self) -> None:
        if self._button is not None:
            self._button.set_open(False)
        self._menu = self._button = None


def _place(anchor: QRect, size, area: QRect, side: str, align: str) -> tuple[QPoint, str]:
    gap, margin = style.Metric.MENU_GAP, style.Metric.EDGE_MARGIN
    up = anchor.top() - gap - size.height()
    down = anchor.bottom() + 1 + gap
    if side == "up" and up < area.top() + margin:
        side = "down"
    elif side == "down" and down + size.height() > area.bottom() - margin:
        side = "up"
    x = {
        "left": anchor.left(),
        "center": anchor.center().x() - size.width() // 2,
        "right": anchor.right() + 1 - size.width(),
    }[align]
    x = max(area.left() + margin, min(x, area.right() - margin - size.width()))
    return QPoint(x, up if side == "up" else down), side
