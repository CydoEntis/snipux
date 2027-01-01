"""Bars, rails and menus over the desktop: each a floor with its controls
where Qt has them, so what is pressed, dragged and pointed at agrees."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QLabel, QPushButton, QSlider, QWidget

from ...rail import icons
from .drawing import answers, describer_of, draws
from .qt import slider, words

_WARNING_RED = 1.35


def glyph(name: str | None, *, dash: str = "", fill: float = 0.0) -> dict | str | None:
    """A rail's own drawing, or the name of one the page has."""
    if not name or name not in icons.PATHS:
        return name
    found = {"path": icons.PATHS[name], "weight": icons.weight_of(name)}
    if dash:
        found["dash"] = dash
    if fill:
        found["fill"] = fill
    return found


def within(widget: QWidget, mirror) -> list[dict]:
    """Every control in `widget`, however deep, by its place in it."""
    found = []
    for child in widget.children():
        if not isinstance(child, QWidget) or child.isHidden() or child.isWindow():
            continue
        box = list(child.geometry().getRect())
        own = _of_qt(child)
        if own is not None:
            found.append({"id": mirror.known(child), **own, "box": box})
        elif describer_of(type(child)) is None:
            found += [_moved(node, child.pos()) for node in within(child, mirror)]
        elif child.width() and child.height():
            found.append(mirror.placed(child, widget))
    return found


def _of_qt(widget: QWidget) -> dict | None:
    """Qt's own widgets as they are on a floor, rather than in a window
    (`qt.py`)."""
    if isinstance(widget, QLabel):
        return said(widget)
    if isinstance(widget, QSlider):
        return {**slider(widget, None), "kind": "slide", "name": widget.toolTip()}
    if type(widget) is QPushButton:
        text = widget.text()
        return {"kind": "control", "text": text, "name": text, "accent": True}
    return None


def _size(widget: QWidget) -> list[int]:
    return [widget.width(), widget.height()]


def _moved(node: dict, by: QPoint) -> dict:
    left, top, *size = node["box"]
    return {**node, "box": [left + by.x(), top + by.y(), *size]}


def _highlight(pill) -> list[dict]:
    """What glides behind the chosen one of a row. The page moves it."""
    if pill.target is None:
        return []
    return [{"id": "lit", "kind": "lit", "box": [round(n) for n in pill.target.getRect()]}]


@draws(
    "rail.surface.Surface", "flowbars.stepsbar.StepsBar", "flowbars.replaybar.ReplayBar",
    "flowbars.scrollingbar.ScrollingBar", "flowbars.drawbar.DrawBar", "overlay.toast.OverlayToast",
)
def floor(widget, mirror) -> dict:
    return {"kind": "floor", "children": within(widget, mirror)}


@draws("rail.menu.Menu", "popovers.stampmenu.StampMenu", "watermark.WatermarkMenu")
def menu(widget, mirror) -> dict:
    return {**floor(widget, mirror), "look": "menu"}


@draws("annotaterail.rail.AnnotateRail")
def annotate_rail(widget, mirror) -> dict:
    """Its dots stay Qt's, so a press on them is the rail's to be dragged by."""
    mirror.keep(widget.grip)
    controls = [node for node in within(widget, mirror) if node["kind"] != "kept"]
    return {"kind": "floor", "grip": True, "children": _highlight(widget._pill) + controls}


@draws("overlaychrome.HintHUD")
def hints(widget, mirror) -> dict:
    said = [each.text() for each in widget.findChildren(QLabel)]
    keys = [is_key for _text, is_key in widget._segments()]
    return {"kind": "hints", "said": list(zip(said, keys))}


@draws("tooldrawer.drawer.Drawer")
def drawer(widget, mirror) -> dict:
    return {
        "kind": "floor", "look": "drawer", "side": widget.side,
        "children": within(widget, mirror),
    }


@draws("tooldrawer.picker.ColourPicker")
def picker(widget, mirror) -> dict:
    """Its shades, its hues and its field stay Qt's: two gradients that
    follow the mouse at once, and a text field with the window's keys."""
    for each in (widget.square, widget.hues, widget.hex):
        mirror.keep(each)
    return {
        "kind": "floor", "look": "picker", "side": widget.tip_side, "caret": widget.caret_x,
        "children": [node for node in within(widget, mirror) if node["kind"] != "kept"],
        "sample": {
            "box": [*widget.swatch.mapTo(widget, QPoint(0, 0)).toTuple(), *_size(widget.swatch)],
            "colour": widget.colour,
        },
    }


@draws("tooldrawer.spectrum._Draggable", "tooldrawer.picker._HexField", "rail.grip.Grip")
def kept(widget, mirror) -> dict:
    return {"kind": "kept"}


@draws("tooldrawer.groups.SegmentsGroup", "tooldrawer.groups.TogglesGroup")
def track(widget, mirror) -> dict:
    lit = _highlight(widget.pill) if hasattr(widget, "pill") else []
    return {"kind": "floor", "look": "track", "children": lit + within(widget, mirror)}


@draws("tooldrawer.groups.IconsGroup")
def icons_row(widget, mirror) -> dict:
    lit = _highlight(widget.pill)
    return {"kind": "floor", "look": "bare", "children": lit + within(widget, mirror)}


@draws("chooser.topbar.KindSwitch")
def kind_switch(widget, mirror) -> dict:
    chosen = widget.record if widget.record.is_on else widget.stills
    lit = {"id": "lit", "kind": "lit", "box": list(chosen.geometry().getRect())}
    return {"kind": "floor", "look": "track", "children": [lit, *within(widget, mirror)]}


@draws("rail.surface.Separator", "flowbars.buttons._Divider", "tooldrawer.parts.Divider")
def rule(widget, mirror) -> dict:
    return {"kind": "rule", "upright": widget.height() > widget.width()}


def said(widget: QLabel) -> dict:
    font = words(widget)
    ink = widget.palette().color(widget.foregroundRole())
    if ink.red() > _WARNING_RED * max(ink.green(), ink.blue()):
        tone = "warning"
    else:
        tone = "" if ink.lightness() > 185 else "muted"
    centred = bool(widget.alignment() & Qt.AlignmentFlag.AlignHCenter)
    return {
        "kind": "caption", "text": widget.text(), "px": font["px"], "weight": font["weight"],
        "mono": font.get("mono", False), "tone": tone, "centred": centred,
        "wraps": widget.wordWrap(), "indent": widget.contentsRect().left(),
    }


@draws("textbar.buttons.SizeValue")
def size_value(widget, mirror) -> dict:
    return {
        "kind": "caption", "text": str(widget.value), "px": 12, "weight": 400, "mono": True,
        "centred": True,
    }


@draws("tooldrawer.sliders._Preview")
def stroke(widget, mirror) -> dict:
    thick = max(2, min(14, round(widget.share * 14)))
    return {"kind": "stroke", "colour": widget.colour.name(), "thick": thick}


@draws("tooldrawer.sliders.Track")
def slide_track(widget, mirror) -> dict:
    return {
        "kind": "slide", "value": widget.value(), "from": widget.low, "to": widget.high,
    }


@answers("slide", "tooldrawer.sliders.Track")
def slide(widget, value: int) -> None:
    widget.set_value(value, quietly=False)


@answers("hold", "tooldrawer.sliders.Track")
def hold(widget, held: bool) -> None:
    if held != widget.down:
        widget.down = held
        (widget.sliderPressed if held else widget.sliderReleased).emit()


@draws("flowbars.countdown.CountdownNumeral")
def countdown(widget, mirror) -> dict:
    return {"kind": "countdown", "seconds": widget._seconds}


@draws("overlaychrome.DelayCountdown")
def delay_countdown(widget, mirror) -> dict:
    return {"kind": "countdown", "seconds": int(widget._label.text() or 0)}


@draws("flowbars.recordingbar.RecordingBar")
def recording(widget, mirror) -> dict:
    live = widget.state() == widget.LIVE
    controls = {
        name: button for name, button in (
            ("pause", widget.pause_button), ("stop", widget.stop_button),
            ("discard", widget.discard_button),
        ) if not button.isHidden()
    }
    return {
        "kind": "recording", "time": widget.clock.text, "paused": widget.is_paused(),
        "levels": widget.meter.levels, "message": "" if live else widget.summary.text(),
        "canPause": widget.pause_button.isEnabled(),
        "controls": {name: mirror.known(button) for name, button in controls.items()},
        "words": {name: button.accessibleName() for name, button in controls.items()},
        "clock": mirror.known(widget.clock), "meter": mirror.known(widget.meter),
    }


@draws("resultcard.card.ResultCard")
def result(widget, mirror) -> dict:
    thumbnail = widget.thumbnail
    content = widget._content
    picture = thumbnail.picture
    return {
        "kind": "resultCard", "title": widget.title.text, "detail": widget.detail.text,
        "failed": widget.failed, "news": not widget.title.ticked,
        "picture": mirror.pictures.add(_smaller(widget, picture)) if picture else None,
        "length": thumbnail.duration, "left": round(widget.life.share_left(), 3),
        "opens": content is not None and content.on_open is not None,
        "drags": thumbnail.draggable,
        "thumbnail": mirror.known(thumbnail), "openName": thumbnail.accessibleName(),
        "dismiss": mirror.known(widget.dismiss), "dismissName": widget.dismiss.accessibleName(),
        "actions": [
            {
                "id": mirror.known(button), "label": button.label,
                "icon": button.icon_name, "iconOnly": not button.labelled,
                "state": button.answer.value, "doneLabel": button.done_label or None,
                "disabled": not button.isEnabled(),
            }
            for button in widget.buttons
        ],
    }


def _smaller(card, picture):
    """A thumbnail's worth of it, made once: a capture of a whole desktop is
    megabytes to send."""
    made = getattr(card, "_entis_thumbnail", None)
    if made is None or made[0] != picture.cacheKey():
        wide = min(picture.width(), 480)
        small = picture.scaledToWidth(wide, Qt.TransformationMode.SmoothTransformation)
        made = card._entis_thumbnail = (picture.cacheKey(), small)
    return made[1]


@answers("drag", "resultcard.parts.Thumbnail")
def drag(widget, _value) -> None:
    widget.setDown(False)
    widget.dragged.emit()
