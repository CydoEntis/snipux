"""The editor's window: its bar, its strip of files and the page on show."""

from __future__ import annotations

from ... import setup_desktop
from ...i18n import tr
from .chrome import frame
from .drawing import answers, draws

_STRIP = "editor.sidebar.Sidebar"
_SETTINGS = "editor.settings.EditorSettings"
# From this many files on it is worth showing only some of them.
_MANY = 12


@draws("editor.window.EditorWindow")
def window(widget, mirror) -> dict:
    return {
        **frame(widget, mirror),
        "kind": "editor",
        "file": mirror.node(widget.name_edit),
        "strip": mirror.node(widget.sidebar),
        "page": mirror.node(widget._stack.currentWidget()),
        "settings": _settings(widget.settings, mirror) if widget.settings else None,
        "toasts": setup_desktop.load_toast_place(),
    }


@draws(_STRIP)
def strip(widget, mirror) -> dict:
    opened = [_file(tile, mirror) for tile in widget.page_tiles.values() if not tile.isHidden()]
    recent = [_file(tile, mirror) for tile in widget.recent_tiles.values()]
    header = widget.header
    return {
        "kind": "strip", "view": widget.view, "width": widget.width(),
        "opened": opened, "recent": recent,
        "current": next((file["id"] for file in opened if file["on"]), None),
        "filters": _choices(header.filters), "filtered": widget.filtered,
        "views": _choices(header.views), "open": mirror.node(widget.open_button),
        "openText": tr("Open…"), "settings": mirror.node(header.settings_button),
        "many": widget.filtered != "all" or len(opened) + len(recent) >= _MANY,
        "words": {"show": tr("Show"), "opened": tr("Open files"), "recent": tr("Recent")},
    }


def _settings(widget, mirror) -> dict:
    """Hidden, or Qt would draw it over the editor: so nothing `node` finds."""
    return {
        "id": mirror.known(widget), "title": tr("Editor settings"), "problem": widget.problem,
        "page": mirror.node(widget.page), "all": mirror.node(widget.all_button),
    }


@answers("shut", _SETTINGS)
def shut(widget, _value) -> None:
    widget.close_panel()


def _choices(buttons: dict) -> list[dict]:
    return [
        {"value": name, "label": button.accessibleName() or button.text()}
        for name, button in buttons.items()
    ]


def _file(tile, mirror) -> dict:
    return {
        "id": mirror.known(tile), "name": tile.text(), "note": tile.note, "on": tile.isChecked(),
        "badge": tile.duration, "video": tile.recording, "unsaved": tile.unsaved,
        "closable": tile.close_button is not None,
        "picture": mirror.pictures.add(tile._thumbnail) if tile.has_picture else None,
    }


@answers("filter", _STRIP)
def filter_files(widget, name: str) -> None:
    widget.header.filters[name].click()


@answers("view", _STRIP)
def view_files(widget, name: str) -> None:
    widget.header.views[name].click()


@answers("close", "editor.tile.FileTile")
def close_file(widget, _value) -> None:
    widget.close_button.click()


@draws("editor.titlename.NameEdit")
def file_name(widget, mirror) -> dict:
    return {"kind": "fileName", "value": widget.text(), "fixed": widget.isReadOnly()}


@answers("rename", "editor.titlename.NameEdit")
def rename(widget, name: str) -> None:
    widget.setText(name)
    widget.editingFinished.emit()
