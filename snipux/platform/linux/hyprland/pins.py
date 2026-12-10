"""A pinned snip: floating, on every workspace, where it was cut from."""

from __future__ import annotations

import itertools
import json
from typing import Callable

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication

from . import recording_windows
from .ctl import evaluates

_BeforeMap = Callable[[str], None]
_TITLE = "snipux-pin-"
_numbers = itertools.count(1)
def _rule(variable: str, name: str, title_pattern: str, effects: str) -> str:
    # `enabled`, because Hyprland keys a rule by name and the one being
    # replaced was just switched off.
    return (
        f"if _G.{variable} then "
        f"pcall(function() _G.{variable}:set_enabled(false) end) end\n"
        f"_G.{variable} = hl.window_rule({{ name = {json.dumps(name)}, enabled = true, "
        f"match = {{ title = {json.dumps(title_pattern)} }}, {effects} }})\n"
    )


def _rules_code(screen, rect: QRect, title: str) -> str:
    # Two rules. Where a window opens is only read as it maps, so the next pin
    # may replace that one; how it looks is re-read all its life, so that one
    # has to go on matching every pin.
    geometry = screen.geometry()
    look = "border_size = 0, rounding = 0, decorate = false, no_anim = true, no_blur = true"
    spot = (
        "float = true, pin = true, no_initial_focus = true, "
        f"monitor = {json.dumps(screen.name() + ' silent')}, "
        f"move = {{ {rect.x() - geometry.x()}, {rect.y() - geometry.y()} }}, "
        f"size = {{ {rect.width()}, {rect.height()} }}"
    )
    return (
        _rule("snipux_pin_look", "snipux-pin-look", f"^{_TITLE}", look)
        + _rule("snipux_pin_spot", "snipux-pin-spot", f"^{title}$", spot)
    )


def prepare(widget, rect: QRect, before_map: _BeforeMap) -> bool:
    """Have Hyprland open `widget`, not yet shown, at `rect` (logical,
    virtual-desktop) and keep it on top."""
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    if screen is None or not screen.name():
        return False
    title = f"{_TITLE}{next(_numbers)}"
    if not evaluates(_rules_code(screen, rect, title)):
        return False
    # A Qt `Tool` publishes no title, which is all the rules can match.
    flags = widget.windowFlags() & ~Qt.WindowType.Tool
    widget.setWindowFlags(flags | Qt.WindowType.Window)
    widget.setWindowTitle(title)
    before_map(title)
    return True


def strip_title_bar(widget) -> None:
    """Called once `widget` is shown. Omarchy puts a title bar on floating
    windows, and takes it off those it counts as picture-in-picture. The tag
    saying so has to be put on the open window: Hyprland ignores one added by a
    rule made while it runs. Elsewhere the tag means nothing."""
    # No size: `find` falls back to it, and an earlier pin of the same size
    # would be taken for this one before this one has mapped.
    selector = recording_windows.find(QSize(), title=widget.windowTitle())
    if selector is not None:
        evaluates(
            "hl.dispatch(hl.dsp.window.tag({ tag = '+pip', "
            f"window = {json.dumps(selector)} }}))"
        )
