"""The buttons: with words, with a glyph, a link, and a token chip."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QPushButton

from ... import design
from ...winchrome import mono_font, ui_font
from . import palette
from .focus import KeyboardFocus


class _KitButton(KeyboardFocus, QPushButton):
    def __init__(self, text: str, kind: str):
        super().__init__(text)
        self.setProperty("kit", kind)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class Button(_KitButton):
    """The neutral button. `small` is the one that fits a heading line;
    `primary` is filled with the accent, for the one thing a card is for."""

    def __init__(
        self, text: str, *, small: bool = False, name: str = "", primary: bool = False,
        icon: str = "",
    ):
        super().__init__(text, "primary" if primary else "button")
        if icon:
            self.setIcon(design.icon(icon, palette.TEXT_2))
            self.setIconSize(QSize(14, 14))
        self.setFont(ui_font(12 if small else 13, 500))
        self.setFixedHeight(30 if small else palette.CONTROL_H)
        if name:
            self.setAccessibleName(name)

    def set_busy(self, busy: bool) -> None:
        """Under way: it cannot be pressed, and the page shows it turning."""
        self.setProperty("busy", busy)
        self.setEnabled(not busy)

    def set_primary(self, primary: bool) -> None:
        kind = "primary" if primary else "button"
        if self.property("kit") != kind:
            self.setProperty("kit", kind)
            self.style().polish(self)


class IconButton(_KitButton):
    """A square button showing only a glyph, such as the × that clears;
    `name` is what it is called aloud and on hover."""

    def __init__(self, icon_name: str, name: str, *, size: int = 36):
        super().__init__("", "icon")
        self.setFixedSize(size, size)
        self.setIcon(design.icon(icon_name, palette.TEXT_2))
        self.setIconSize(QSize(min(16, size - 8), min(16, size - 8)))
        self.setAccessibleName(name)
        self.setToolTip(name)


class LinkButton(_KitButton):
    def __init__(self, text: str):
        super().__init__(text, "link")
        self.setFont(ui_font(12, 400))


class Chip(_KitButton):
    """A token and what it stands for, to put into a field."""

    def __init__(self, token: str, meaning: str):
        super().__init__(f"{token}  {meaning}", "chip")
        self.token = token
        self.setFont(mono_font(12))
        self.setFixedHeight(28)
        self.setAccessibleName(meaning)
