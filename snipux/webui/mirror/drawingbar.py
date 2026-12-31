"""The bar of tools over a recording, and the menus and options off it."""

from __future__ import annotations

from ...design import tokens
from .drawing import answers, draws

_BAR = "toolbar.bar.FloatingBar"
_STYLE = "popovers.stylepopover.StylePopover"
_CYCLES = ("fill", "dash", "snap")


@draws(_BAR)
def bar(widget, mirror) -> dict:
    slots = [_slot(widget, slot, button, mirror) for slot, button in widget._slots.buttons.items()]
    history = [widget._undo_button, widget._redo_button, widget._clear_button]
    return {
        "kind": "drawBar", "side": "down",
        "groups": [
            [_button(widget._crop_button, mirror)], slots, [_style_dot(widget._style_dot, mirror)],
            [_button(button, mirror) for button in history],
        ],
    }


def _slot(bar, slot: str, button, mirror) -> dict:
    from ...toolbar.tools import tool_glyph, tool_key

    family = slot in tokens.FAMILIES
    tool = bar.family_choice(slot) if family else slot
    return {
        "id": mirror.known(button), "name": tokens.TOOL_NAMES.get(tool, tool),
        "keys": tool_key(tool), "icon": tool_glyph(tool), "on": bar.active_tool == tool,
        "disabled": not button.isEnabled(), "menu": slot if family or slot == "stamp" else None,
    }


def _button(button, mirror) -> dict:
    name, _dash, keys = button.toolTip().partition(" — ")
    return {
        "id": mirror.known(button), "name": name, "keys": keys if "+" in keys else "",
        "icon": button._icon_name, "disabled": not button.isEnabled(),
    }


def _style_dot(dot, mirror) -> dict:
    return {
        "id": mirror.known(dot), "name": dot.toolTip(), "colour": dot.style.colour,
        "ring": dot.is_ring, "open": dot.is_open, "disabled": not dot.is_stylable,
    }


@answers("press", "toolbar.styledot._StyleDot")
def open_style(widget, _value) -> None:
    widget.clicked.emit()


@answers("menu", _BAR)
def open_menu(widget, slot: str) -> None:
    widget.familyMenuRequested.emit(slot)


@draws("toolbar.hintstrip.ToolHintStrip")
def hint(widget, mirror) -> dict:
    named = not widget._pill.isHidden()
    return {
        "kind": "toolHint", "side": "down", "text": widget._hint.text(),
        "tool": widget._pill._text_label.text() if named else "",
        "key": widget._key.text() if named else "",
    }


@draws("popovers.familymenu.FamilyMenu")
def family(widget, mirror) -> dict:
    return {
        "kind": "familyMenu", "side": "down",
        "rows": [
            {
                "id": mirror.known(row), "label": row._label, "icon": row._glyph,
                "key": row._shortcut, "note": row._note, "on": row.is_selected,
            }
            for row in widget._rows.values()
        ],
    }


@draws("popovers.stampmenu.StampMenu")
def stamps(widget, mirror) -> dict:
    return {
        "kind": "stampMenu", "side": "down", "name": tokens.TOOL_NAMES["stamp"],
        "choices": [
            {
                "id": mirror.known(cell), "label": cell.toolTip(), "on": cell.is_selected,
                "picture": mirror.picture_of(cell),
            }
            for cell in widget.cells.values()
        ],
    }


# -- the style ---------------------------------------------------------------


@draws(_STYLE)
def style(widget, mirror) -> dict:
    now, sections = widget._styles.of(widget.tool), widget.sections()
    rows = [_colours(widget, now, mirror)] if "color" in sections else []
    cycles = [_cycle(part, now) for part in _CYCLES if part in sections]
    if cycles:
        rows.append({"kind": "styleChoices", "id": mirror.known(widget), "groups": cycles})
    rows += [
        _amount(widget, part, now, mirror) for part in ("strength", "size") if part in sections
    ]
    return {
        "kind": "styleOptions", "side": "down", "rows": rows,
        "name": tokens.TOOL_NAMES.get(widget.tool, ""),
    }


def _colours(widget, now, mirror) -> dict:
    own = widget._custom_button
    return {
        "kind": "colourRow",
        "colours": [
            {
                "id": mirror.known(swatch), "value": colour, "on": swatch.is_selected,
                "label": swatch.toolTip().partition(" — ")[0],
            }
            for colour, swatch in widget._swatch_buttons.items()
        ],
        "more": [{
            "kind": "tool", "id": mirror.known(own), "name": own.toolTip(), "icon": "plus",
        }],
    }


def _cycle(part: str, now) -> dict:
    from ...popovers.cyclesteps import cycle_of

    return {
        "part": part, "value": getattr(now, part),
        "choices": [{"value": entry[0], "label": entry[-1]} for entry in cycle_of(part)],
    }


def _amount(widget, part: str, now, mirror) -> dict:
    slider = getattr(widget, f"_{part}_slider")
    name, _dash, _keys = slider.toolTip().partition(" — ")
    preview = "blur" if part == "strength" else "text" if widget.tool == "text" else "stroke"
    return {
        "kind": "sizeRow", "name": name, "value": slider.value(), "from": slider.minimum(),
        "to": slider.maximum(), "readout": getattr(widget, f"_{part}_readout").text(),
        "preview": preview, "drawn": slider.value(), "colour": now.colour,
        "slider": mirror.known(slider),
    }


@answers("style", _STYLE)
def restyle(widget, changes: dict) -> None:
    widget._apply(**changes)
