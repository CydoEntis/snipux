"""The tools a picture is drawn on with, and what the one in hand offers."""

from __future__ import annotations

from ...design import tokens
from .drawing import draws
from .layouts import laid_out



@draws("popovers.options.panel.Panel")
def panel(widget, mirror) -> dict:
    return {**laid_out(widget.layout(), mirror), "kind": "panel"}


@draws("review.toolrail.rail.ToolRail")
def rail(widget, mirror) -> dict:
    tools = [tool(button, mirror) for button in widget.buttons.values() if not button.isHidden()]
    return {
        "kind": "rail", "name": "Tools",
        "groups": [
            tools, [tool(widget.eyedropper_button, mirror)],
            [tool(widget.undo_button, mirror), tool(widget.more_button, mirror)],
        ],
    }


@draws("popovers.options.panel.IconButton")
def tool(widget, mirror) -> dict:
    return {
        "kind": "tool", "id": mirror.known(widget), "name": widget.accessibleName(),
        "icon": widget.icon_name, "on": widget.is_on, "disabled": not widget.isEnabled(),
    }


@draws("review.toolrail.moremenu.MoreMenu")
def more_menu(widget, mirror) -> dict:
    rows = [
        {
            "id": mirror.known(row), "label": row.item.label, "icon": row.item.icon,
            "key": row.item.key, "on": row.ticked, "disabled": not row.isEnabled(),
        }
        for row in widget.rows.values()
    ]
    return {"kind": "openMenu", "rows": rows}


@draws("popovers.options.popup.ToolPopup")
def tool_options(widget, mirror) -> dict:
    state = widget.state
    return {
        "kind": "toolOptions", "caret": widget._caret_x, "side": widget.side,
        "name": tokens.TOOL_NAMES.get(state.tool, state.tool),
        "rows": mirror.nodes(widget._rows),
    }


@draws("popovers.options.shaperow.ShapeRow")
def shapes(widget, mirror) -> dict:
    def shown(buttons: dict) -> list[dict]:
        return [
            {
                "id": mirror.known(button), "name": button.accessibleName(), "on": button.is_on,
                "value": str(value), "icon": button.icon_name,
            }
            for value, button in buttons.items() if not button.isHidden()
        ]

    return {
        "kind": "shapeRow", "shapes": shown(widget.shapes), "fills": shown(widget.fills),
        "dashes": shown(widget.dashes), "heads": shown(widget.heads),
    }


@draws("popovers.options.moderow.ModeRow")
def modes(widget, mirror) -> dict:
    return {
        "kind": "modeRow", "faces": widget._mode == "font", "value": widget.current,
        "choices": [
            {"id": mirror.known(button), "text": button.accessibleName(), "value": value}
            for value, button in widget.buttons.items()
        ],
    }


@draws("popovers.options.swatches.ColourRows")
def colour_rows(widget, mirror) -> dict:
    offered = {
        colour: swatch for colour, swatch in widget.swatches.items()
        if swatch.parentWidget() is not widget.extra or not widget.extra.isHidden()
    }
    return {
        "kind": "colourRow",
        "colours": [
            {
                "id": mirror.known(swatch), "value": colour, "label": swatch.accessibleName(),
                "on": swatch.is_selected,
            }
            for colour, swatch in offered.items()
        ],
        "more": mirror.nodes(
            button for button in widget.findChildren(type(widget.more_button))
            if button.isVisibleTo(widget)
        ),
    }


@draws("popovers.options.stamprow.StampRow")
def stamps(widget, mirror) -> dict:
    return {
        "kind": "stampRow",
        "choices": [
            {
                "id": mirror.known(cell), "label": cell.accessibleName(), "on": cell.is_on,
                "picture": mirror.picture_of(cell),
            }
            for cell in widget.cells.values()
        ],
    }


@draws("popovers.options.sizerow.SizeRow")
def size(widget, mirror) -> dict:
    slider, preview = widget.slider, widget.preview
    return {
        "kind": "sizeRow", "name": slider.accessibleName(), "value": slider.value(),
        "from": slider.minimum(), "to": slider.maximum(), "readout": widget.readout.text(),
        "preview": preview._kind, "drawn": preview._value, "colour": preview._colour,
        "slider": mirror.known(slider),
    }


@draws("popovers.options.actionrow.ActionRow")
def actions(widget, mirror) -> dict:
    danger = {action.name for action in widget._actions if action.danger}
    return {
        "kind": "row", "gap": 6,
        "children": [
            {**mirror.node(button), "role": "danger" if name in danger else "", "grow": 1}
            for name, button in widget.buttons.items()
        ],
    }
