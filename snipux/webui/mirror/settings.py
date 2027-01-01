"""The Settings window and the kit its pages are made of."""

from __future__ import annotations

from ... import setup_desktop
from .drawing import answers, draws
from .layouts import laid_out
from .qt import plain, words

_KIT = "settings.kit"
_PAGES = "settings.pages"


@draws("settings.window.SettingsWindow")
def window(widget, mirror) -> dict:
    return {
        "kind": "settings",
        "sidebar": mirror.node(widget.sidebar),
        "page": mirror.node(widget._stack.currentWidget()),
        "showing": "results" if widget.sidebar.search.text().strip() else widget.current_page,
        "status": mirror.node(widget.status),
        "version": mirror.node(widget.version_bar),
        "toasts": setup_desktop.load_toast_place(widget.writer.config_dir),
    }


@draws("settings.sidebar.Sidebar")
def sidebar(widget, mirror) -> dict:
    rows = [
        {**mirror.node(button), "page": page, "icon": button._icon_name}
        for page, button in widget.buttons.items()
    ]
    return {"kind": "sidebar", "rows": rows, "search": mirror.node(widget.search)}


@draws("settings.versionbar.VersionBar")
def version_bar(widget, mirror) -> dict:
    return {
        "kind": "versionBar", "version": mirror.node(widget.version_button),
        "update": mirror.node(widget.update_button),
    }


@draws("settings.pages.updates.changes.Changes")
def changes(widget, mirror) -> dict:
    return {"kind": "changes", "releases": widget.described()}


@draws("settings.status.SaveStatus")
def status(widget, mirror) -> dict:
    failed = bool(widget.text.text())
    return {
        "kind": "saveStatus", "failed": failed,
        "text": widget.text.text() or widget.accessibleName(),
    }


@draws("settings.page.Page")
def page(widget, mirror) -> dict:
    return {**laid_out(widget.layout(), mirror), "kind": "page"}


@draws("settings.results.SearchResults")
def results(widget, mirror) -> dict:
    return {**laid_out(widget.layout(), mirror), "kind": "page"}


@draws("settings.results._Result")
def result(widget, mirror) -> dict:
    texts = [node for node in laid_out(widget.layout(), mirror)["children"]]
    return {"kind": "result", "children": texts}


@draws(f"{_KIT}.card.Card")
def card(widget, mirror) -> dict:
    return {**laid_out(widget.layout(), mirror), "kind": "card"}


@draws(f"{_KIT}.text.SectionHeading")
def heading(widget, mirror) -> dict:
    trailing = [
        widget.layout().itemAt(index).widget() for index in range(1, widget.layout().count())
    ]
    return {
        "kind": "heading", "text": widget.label.accessibleName() or widget.label.text(),
        "children": mirror.nodes(trailing),
    }


@draws(f"{_KIT}.text.Badge")
def badge(widget, mirror) -> dict:
    return {"kind": "badge", "text": widget.text()}


@draws(f"{_KIT}.row.SettingRow")
def row(widget, mirror) -> dict:
    return {
        "kind": "setting",
        "label": widget.label.text(),
        "note": words(widget.description) if not widget.description.isHidden() else None,
        "badge": widget.badge.text() if widget.badge is not None else "",
        "control": mirror.node(widget.control),
        "extra": _under_the_words(widget, mirror),
    }


def _under_the_words(widget, mirror) -> list[dict]:
    """What a row added to its own column besides the name and the note."""
    column = widget.label.parentWidget().layout()
    known = {widget.label, widget.description, widget.badge}
    items = [column.itemAt(index).widget() for index in range(column.count())]
    return mirror.nodes(item for item in items if item is not None and item not in known)


@draws(f"{_KIT}.toggle.Toggle")
def toggle(widget, mirror) -> dict:
    return {"kind": "toggle", "on": widget.isChecked()}


@draws(f"{_KIT}.fields.Slider")
def sized(widget, mirror) -> dict:
    track = widget.track
    return {
        "kind": "slider", "name": track.accessibleName(), "value": track.value(),
        "from": track.minimum(), "to": track.maximum(), "readout": widget.readout.text(),
    }


@answers("slide", f"{_KIT}.fields.Slider")
def slide(widget, value: int) -> None:
    widget.track.setValue(value)


@draws(f"{_KIT}.segmented.Segmented")
def segmented(widget, mirror) -> dict:
    return {"kind": "segments", **_buttons(widget, lambda b: {"text": plain(b.text())})}


@draws(f"{_KIT}.swatches.Swatches")
def swatches(widget, mirror) -> dict:
    return {
        "kind": "swatches",
        **_buttons(widget, lambda b: {"text": b.accessibleName(), "colours": list(b._colours)}),
    }


@draws(f"{_KIT}.corners.CornerPicker")
def corners(widget, mirror) -> dict:
    return {
        "kind": "corners",
        **_buttons(widget, lambda b: {"text": b.accessibleName(), "place": b.value}),
    }


@draws(f"{_KIT}.options.OptionList")
def options(widget, mirror) -> dict:
    return {
        "kind": "options",
        **_buttons(
            widget,
            lambda b: {"text": b.accessibleName(), "note": b.accessibleDescription()},
        ),
    }


@draws(f"{_KIT}.pictures.PictureCards")
def picture_cards(widget, mirror) -> dict:
    def shown(button) -> dict:
        drawing = button.layout().itemAt(0).widget()
        return {
            "text": button.accessibleName(), "note": button.accessibleDescription(),
            "picture": mirror.picture_of(drawing),
        }

    return {"kind": "pictureCards", **_buttons(widget, shown)}


def _buttons(widget, describe) -> dict:
    """A choice made of buttons: which there are, and which is on. They go by
    their place in it, since a value may be anything."""
    made = list(widget.buttons.values())
    chosen = next((index for index, button in enumerate(made) if button.isChecked()), None)
    choices = [{**describe(button), "disabled": not button.isEnabled()} for button in made]
    return {"choices": choices, "value": chosen}


@answers(
    "pick", f"{_KIT}.segmented.Segmented", f"{_KIT}.swatches.Swatches",
    f"{_KIT}.corners.CornerPicker", f"{_KIT}.options.OptionList", f"{_KIT}.pictures.PictureCards",
)
def pick(widget, index: int) -> None:
    list(widget.buttons.values())[index].click()


@draws(f"{_KIT}.keycaps.KeyCombo")
def keys(widget, mirror) -> dict:
    row = widget.layout()
    caps = [row.itemAt(index).widget() for index in range(row.count())]
    named = [cap.text() for cap in caps if cap is not None and cap.property("kit") == "kbd"]
    return {"kind": "keys", "keys": named, "text": widget.accessibleName()}


@draws(f"{_KIT}.tags.Tag")
def tag(widget, mirror) -> dict:
    return {"kind": "tag", "text": widget.text, "removable": widget.remove_button is not None}


@answers("remove", f"{_KIT}.tags.Tag")
def remove(widget, _value) -> None:
    widget.remove_button.click()


@draws(f"{_PAGES}.shortcuts.capturebox.CaptureBox")
def capture_box(widget, mirror) -> dict:
    return {"kind": "listening", "prompt": widget.prompt}


@draws(f"{_PAGES}.markup.colours.ColourSwatches")
def colours(widget, mirror) -> dict:
    return {
        "kind": "colours", "swatches": mirror.node(widget.swatches),
        "custom": mirror.node(widget.custom),
    }
