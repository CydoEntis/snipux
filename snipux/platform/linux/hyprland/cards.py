"""The result cards' window: floating in a corner, never given the keyboard."""

from __future__ import annotations

import itertools
import json
from typing import Callable

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication

from .ctl import evaluates

_BeforeMap = Callable[[str], None]
_TITLE = "snipux-card-"
_numbers = itertools.count(1)


def _rule_code(screen, rect: QRect, title: str) -> str:
    geometry = screen.geometry()
    effects = (
        "float = true, pin = true, no_initial_focus = true, no_follow_mouse = true, "
        "border_size = 0, rounding = 0, decorate = false, "
        "no_anim = true, no_blur = true, no_shadow = true, "
        f"monitor = {json.dumps(screen.name() + ' silent')}, "
        f"move = {{ {rect.x() - geometry.x()}, {rect.y() - geometry.y()} }}, "
        f"size = {{ {rect.width()}, {rect.height()} }}"
    )
    # One rule, replaced each time: there is only ever one such window.
    return (
        "if _G.snipux_card then "
        "pcall(function() _G.snipux_card:set_enabled(false) end) end\n"
        "_G.snipux_card = hl.window_rule({ name = 'snipux-card', enabled = true, "
        f"match = {{ title = {json.dumps('^' + title + '$')} }}, {effects} }})"
    )


def prepare(widget, rect: QRect, before_map: _BeforeMap) -> bool:
    """Have Hyprland open `widget`, not yet shown, at `rect` (logical,
    virtual-desktop) without focusing it."""
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    if screen is None or not screen.name():
        return False
    title = f"{_TITLE}{next(_numbers)}"
    if not evaluates(_rule_code(screen, rect, title)):
        return False
    # A Qt `Tool` publishes no title, which is all the rule can match.
    flags = widget.windowFlags() & ~Qt.WindowType.Tool
    widget.setWindowFlags(flags | Qt.WindowType.Window)
    widget.setWindowTitle(title)
    before_map(title)
    return True
