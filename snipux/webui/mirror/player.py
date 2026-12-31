"""A recording's page: the picture and what floats over it, the buttons over
the timeline, and the footer. The timeline itself is `timeline.py`'s."""

from __future__ import annotations

import re

from PySide6.QtCore import QPoint

from .chrome import frame
from .drawing import answers, draws

_FAR_AWAY = QPoint(-9999, -9999)
_TRANSPORT = "player.transport.bar.TransportBar"
_CLIP_BAR = "player.timeline.contextbar.ContextBar"
_SHELF = "player.effects.shelf.EffectsShelf"
_EXPORT = "player.footer.exportbutton.SplitExportButton"
_DIVIDER = "player.timeline.divider.SplitDivider"
_LABELLED = ("annotate.rowbutton.RowButton", "player.transport.button.BarButton")


def player_of(widget):
    """The page `widget` is somewhere in."""
    while not hasattr(widget, "effects_ui"):
        widget = widget.parentWidget()
    return widget


@draws("player.window.PlayerWindow")
def player(widget, mirror) -> dict:
    page = {**frame(widget, mirror), "kind": "reviewPage"}
    if widget.is_empty:
        return {**page, "body": mirror.node(widget._empty)}
    over, unseen = _over(widget)
    body = {
        "kind": "playerBody", "canvas": mirror.canvas(widget.canvas, over),
        "divider": mirror.node(widget.split.divider), "panel": mirror.node(widget.panel),
    }
    mirror.unseen += [each for each in unseen if not each.isHidden()]
    return {**page, "body": body}


def _over(page) -> tuple[list, list]:
    """What lies over the picture, and what of it the page leaves out: it has
    a ghost of its own, the zoom is among the buttons, and a menu would half
    cover the hint."""
    menus = list(page.bar_menus.families.values())
    zoom = page.overlays.zoom_badge
    over = [
        page.overlays.shelf, page._bar, page.crop_bar,
        page.styling.popover, page._toast, *menus,
    ]
    hint, ghost = page.hint.strip, page.effects_ui.ghost
    if any(not menu.isHidden() for menu in [*menus, page.styling.popover]):
        return over, [zoom, hint, ghost]
    return [*over, hint], [zoom, ghost]


@draws(_DIVIDER)
def divider(widget, mirror) -> dict:
    from ...player.timeline.panel import ROWS_MIN_H

    panel = widget.parentWidget().panel
    return {
        "kind": "splitHandle", "height": widget.height(), "value": panel.rows.height(),
        "from": ROWS_MIN_H, "to": panel.rows_height,
    }


@answers("hold", _DIVIDER)
def hold(widget, _value) -> None:
    widget.pressed.emit()


@answers("drag", _DIVIDER)
def drag(widget, down: float) -> None:
    widget.dragged.emit(down)


@answers("drop", _DIVIDER)
def drop(widget, _value) -> None:
    widget.released.emit()


@answers("reset", _DIVIDER)
def reset(widget, _value) -> None:
    widget.resetRequested.emit()


@draws("player.timeline.panel.TimelinePanel")
def panel(widget, mirror) -> dict:
    return {
        "kind": "playerPanel", "height": widget.height(), "rowsHeight": widget.rows.height(),
        "transport": mirror.node(widget.transport), "timeline": mirror.node(widget.rail),
        "bars": mirror.nodes([widget.context, widget.track_bar]),
    }


# -- the buttons -------------------------------------------------------------


@draws(*_LABELLED)
def labelled(widget, mirror) -> dict:
    return {
        "kind": "button", "text": widget._text, "icon": getattr(widget, "_glyph", None),
        "keys": getattr(widget, "_shortcut", ""), "faint": getattr(widget, "_muted", False),
    }


@answers("press", *_LABELLED)
def press(widget, _value) -> None:
    widget.clicked.emit()


@draws(_TRANSPORT)
def transport(widget, mirror) -> dict:
    page = player_of(widget)
    playback, making = page.playback, page.trimming.is_speeding()
    mirror.live(widget, time=widget.time_label.text())
    return {
        "kind": "transport", "playing": playback.is_playing(),
        "speeds": list(playback.SPEEDS), "speed": playback.speed,
        "play": mirror.node(widget.play_button), "speedTip": widget.speed_button.toolTip(),
        "loop": {**mirror.node(widget.loop_button), "on": playback.looping},
        "effects": {**mirror.node(widget.effects_button), "on": page.effects_ui.shelf_open},
        "draw": {**mirror.node(widget.draw_button), "on": page.drawing},
        "more": {
            **mirror.node(widget.more_button),
            "rows": None if making else menu_rows(page.shortening.rows()),
        },
        "started": mirror.nodes([widget.cut_button, widget.hide_button]),
        "final": _bold(widget.readout), "reset": mirror.node(widget.reset_button),
        "zoom": mirror.node(page.overlays.zoom_badge),
    }


def _bold(readout) -> str | None:
    """Qt's text with its colours left out of it."""
    if readout.isHidden():
        return None
    return re.sub(r"<span[^>]*>(.*?)</span>", r"<b>\1</b>", readout.text())


def menu_rows(rows) -> list[dict]:
    """A `FlowMenu`'s rows, which say why where they cannot be picked."""
    return [
        {
            "id": value, "label": label, "about": why or note, "keys": keys,
            "disabled": bool(why),
        }
        for value, label, note, keys, why in rows
    ]


@answers("speed", _TRANSPORT)
def set_speed(widget, speed: str) -> None:
    player_of(widget).playback.set_speed(speed)


@answers("more", _TRANSPORT)
def do_more(widget, what: str) -> None:
    player_of(widget).shortening.do(what)


# -- what is selected on the timeline ----------------------------------------


@draws(_CLIP_BAR)
def clip_bar(widget, mirror) -> dict:
    from ...player.effects.kinds import kind_of

    selected = player_of(widget).effects.selected
    return {
        "kind": "clipBar", "name": widget.name_label.text(), "note": widget.range_label.text(),
        "colour": kind_of(selected.kind).colour if selected is not None else None,
        "hint": "" if widget.hint_label.isHidden() else widget.hint_label.text(),
        "times": [
            {"value": times, "text": button._text, "on": not button._muted}
            for times, button in widget.times_buttons.items() if not button.isHidden()
        ],
        "actions": [
            {**node, "role": "ghost"} for node in mirror.nodes([
                widget.show_from_button, widget.show_to_button, widget.show_always_button,
            ])
        ],
        "remove": mirror.node(widget.remove_button),
    }


@answers("times", _CLIP_BAR)
def set_times(widget, times: int) -> None:
    widget.timesChosen.emit(float(times))


@draws("player.timeline.trackbar.TrackBar")
def track_bar(widget, mirror) -> dict:
    from ...player.rail.tracksrow import TINT

    selected = player_of(widget).tracks_ui.editing.selected
    volume = mirror.node(widget.slider)
    return {
        "kind": "clipBar", "name": widget.name_label.text(), "note": "", "times": [],
        "colour": TINT[selected.kind] if selected is not None else None,
        "hint": widget.hint_label.text(),
        "volume": volume and {
            **volume, "name": widget.volume_label.text(), "readout": widget.readout.text(),
        },
        "actions": mirror.nodes([widget.mute_button, widget.export_button]),
        "remove": mirror.node(widget.delete_button),
    }


# -- the shelf of effects ----------------------------------------------------


@draws(_SHELF)
def shelf(widget, mirror) -> dict:
    from ...player.effects.kinds import PRO_KINDS
    from ...pro import badge_text

    return {
        "kind": "shelf", "close": widget.close_button.toolTip(),
        "things": [
            {
                "id": name, "label": card.kind.name, "about": card.kind.hint, "hint": card.toolTip(),
                "icon": card.kind.icon, "colour": card.kind.colour,
                "badge": badge_text(PRO_KINDS[name]) if name in PRO_KINDS else "",
            }
            for name, card in widget.cards.items()
        ],
    }


@answers("pick", _SHELF)
def pick_effect(widget, name: str) -> None:
    widget.picked.emit(name)


@answers("carry", _SHELF)
def carry_effect(widget, value: list) -> None:
    widget.dragged.emit(value[0], _on_timeline(widget, value[1]))


@answers("drop", _SHELF)
def drop_effect(widget, value: list) -> None:
    widget.dropped.emit(value[0], _on_timeline(widget, value[1]))


@answers("close", _SHELF)
def close_shelf(widget, _value) -> None:
    widget.closed.emit()


def _on_timeline(widget, seconds: float | None) -> QPoint:
    """Where on the screen Qt's timeline has `seconds`, which is what the
    shelf reports: the page has a timeline of its own."""
    rail = player_of(widget).rail
    if seconds is None:
        return _FAR_AWAY
    return rail.mapToGlobal(QPoint(round(rail.geo.x_for(seconds)), 1))


# -- the footer --------------------------------------------------------------


@draws(_EXPORT)
def export(widget, mirror) -> dict:
    page = player_of(widget)
    return {
        "kind": "exportButton", "text": widget.face, "icon": "save", "more": widget.caret.accessibleName(),
        "main": mirror.node(widget.main),
        "rows": [] if page.is_empty else menu_rows(page.menus.export_rows()),
    }


@answers("pick", _EXPORT)
def export_as(widget, what: str) -> None:
    player_of(widget).menus._export_picked(what)
