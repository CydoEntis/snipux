"""The buttons of what floats over the desktop."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPainter, QPixmap

from .drawing import answers, draws
from .floating import glyph

_FLOW = "flowbars.buttons._IconButton"


def _named(widget, **more) -> dict:
    found = {"kind": "control", "name": widget.accessibleName() or widget.toolTip()}
    # Its tip is Snipux's own, and says the key too.
    found["tip"] = ""
    return {**found, **{key: value for key, value in more.items() if value}}


def _face(font: QFont) -> str:
    """A label's typeface, as CSS lists them."""
    generic = {
        QFont.StyleHint.Serif: "serif", QFont.StyleHint.Monospace: "monospace",
        QFont.StyleHint.Cursive: "cursive",
    }.get(font.styleHint(), "sans-serif")
    return ", ".join([*(f"'{name}'" for name in font.families()), generic])


@draws("rail.button.RailButton")
def rail_button(widget, mirror) -> dict:
    ink = widget.icon_colour
    return _named(
        widget, icon=glyph(widget.icon_name), size=widget._icon_size, text=widget.label,
        tone=widget._tone if widget._tone != "plain" else "", on=widget.is_on,
        open=widget.is_open, off=widget.is_off, menu=widget.has_menu, badge=widget.badge,
        chevron=widget._chevron, up=widget._menu_side == "up", glides=widget.glides,
        corners=widget._corners if widget._corners != "all" else "",
        ink=ink.name() if ink is not None else "",
    )


@draws("chooser.topbar._KindButton")
def kind_button(widget, mirror) -> dict:
    return {**rail_button(widget, mirror), "glides": True}


@draws("recordrail.recbutton.RecButton")
def record_button(widget, mirror) -> dict:
    return {**rail_button(widget, mirror), "mark": "circle"}


@draws("textbar.buttons.BoldButton")
def bold_button(widget, mirror) -> dict:
    return {**rail_button(widget, mirror), "text": "B", "bold": True}


@draws("textbar.buttons.BoxButton")
def box_button(widget, mirror) -> dict:
    return {**rail_button(widget, mirror), "mark": "label"}


@draws("textbar.buttons.ColourDot")
def colour_dot(widget, mirror) -> dict:
    return _named(widget, dot=widget.colour, on=widget.is_on)


@draws("rail.menu.MenuRow")
def menu_row(widget, mirror) -> dict:
    font = widget._label_font
    return {
        **_named(
            widget, icon=glyph(widget.icon_name), key=widget.key, danger=widget.danger,
            on=widget.is_checked, checks=widget._checked is not None,
            face=_face(font) if font is not None else "",
            px=font.pixelSize() if font is not None else 0,
        ),
        "kind": "menuRow", "text": widget.label,
    }


@draws("tooldrawer.parts.DrawerButton")
def drawer_button(widget, mirror) -> dict:
    choice = widget.choice
    return _named(
        widget, icon=glyph(choice.icon, dash=choice.dash, fill=choice.fill), text=choice.text,
        on=widget.lit, bold=choice.bold, glides=True,
        face=_face(widget.text_font()) if choice.font else "",
        filled=widget.ground is not None,
    )


@draws("tooldrawer.groups._WideButton")
def wide_button(widget, mirror) -> dict:
    tone = "go" if widget.lit else "soft"
    return {**drawer_button(widget, mirror), "tone": tone, "on": False, "size": 16}


@draws("tooldrawer.groups._ChipButton")
def colour_chip(widget, mirror) -> dict:
    return _named(widget, dot=widget.colour.name(), ring="hues", open=widget.lit)


@draws("tooldrawer.picker._RecentDot")
def recent_dot(widget, mirror) -> dict:
    return _named(widget, dot=widget.colour.name())


@draws(_FLOW)
def flow_button(widget, mirror) -> dict:
    return {**_flow(widget), "icon": glyph(widget._icon_name)}


@draws("flowbars.labelled._TextButton")
def text_button(widget, mirror) -> dict:
    return {**_flow(widget), "text": widget._label, "px": 12}


@draws("flowbars.labelled._IconTextButton")
def icon_text_button(widget, mirror) -> dict:
    return {**flow_button(widget, mirror), "text": widget._label, "px": 12, "size": 15}


@draws("flowbars.drawbar._Swatch")
def swatch(widget, mirror) -> dict:
    return {**_flow(widget), "dot": widget.hex_colour}


def _flow(widget) -> dict:
    return {
        **_named(widget, on=widget._active), "disabled": not widget._enabled,
        "name": getattr(widget, "_label", "") or widget.toolTip(),
    }


@draws("flowbars.actionbutton._ActionButton")
def action_button(widget, mirror) -> dict:
    return {
        "kind": "control", "tone": "stop" if widget._tone == "rec" else "go",
        "text": widget._label, "name": widget._label, "key": widget._shortcut,
    }


@answers("press", _FLOW, "flowbars.actionbutton._ActionButton")
def press(widget, _value) -> None:
    if getattr(widget, "_enabled", True):
        widget.clicked.emit()


@draws("overlaychrome.CloseButton")
def close_button(widget, mirror) -> dict:
    return _named(widget, icon="close", floats=True, name=widget.toolTip())


@draws("watermark._CornerButton")
def corner(widget, mirror) -> dict:
    return _named(widget, corner=widget.corner, on=widget.is_selected, name=widget.toolTip())


@draws("popovers.stampmenu._StampCell")
def stamp(widget, mirror) -> dict:
    ratio = widget.devicePixelRatioF()
    drawn = QPixmap(widget.size() * ratio)
    drawn.setDevicePixelRatio(ratio)
    drawn.fill(Qt.GlobalColor.transparent)
    painter = QPainter(drawn)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    widget.stamp().draw(painter)
    painter.end()
    return _named(
        widget, picture=mirror.pictures.add_drawn(drawn), on=widget.is_selected,
        name=widget.toolTip(),
    )
