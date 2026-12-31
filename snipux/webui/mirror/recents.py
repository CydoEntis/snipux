"""The recents: the window over the screen, and what floats on its cards."""

from __future__ import annotations

from .drawing import answers, draws
from .qt import plain

_OVERLAY = "history.overlay.RecentsOverlay"
_SEARCH = "history.search.box.SearchBox"
_TOP = "history.topbar.TopBar"


@draws(_OVERLAY)
def overlay(widget, mirror) -> dict:
    """While one of them is dragged out nothing of this shows, and all of it
    has to be there again if nothing took it: the page keeps what it had."""
    mirror.cover()
    if widget._is_aside:
        return {"kind": "recents", "aside": True}
    room, chrome = widget.contentsRect(), widget.chrome
    return {
        "kind": "recents", "view": widget.view,
        "room": [room.x(), room.y(), room.width(), room.height()],
        "rail": mirror.node(widget.rail), "top": mirror.node(widget.topbar),
        "hint": mirror.node(chrome.hint), "picked": mirror.node(widget.bar),
        "toast": mirror.node(widget.toast), "looking": mirror.node(widget.viewer),
        "making": mirror.node(widget.combining) or mirror.node(widget.comparing),
    }


@answers("leave", _OVERLAY)
def leave(widget, _value) -> None:
    widget.leave()


@draws(_TOP)
def top_bar(widget, mirror) -> dict:
    return {
        "kind": "recentsTop", "count": widget.count.text(), "search": search_in(widget, mirror),
        "views": [
            {"value": view, "label": button.accessibleName(), "icon": view, "tip": button.toolTip()}
            for view, button in widget.switch.buttons.items()
        ],
        "view": next(
            (view for view, button in widget.switch.buttons.items() if button.isChecked()), None
        ),
        "close": pressed(widget.close_button, mirror),
    }


@answers("view", _TOP)
def pick_view(widget, view: str) -> None:
    widget.switch.buttons[view].click()


def pressed(button, mirror) -> dict:
    """A button drawn as part of something else."""
    return {
        "id": mirror.known(button), "text": plain(button.text()), "name": button.accessibleName(),
        "tip": button.toolTip(), "disabled": not button.isEnabled(),
    }


def search_in(holder, mirror) -> dict | None:
    """The one search box, which the top bar or the stack has."""
    return mirror.node(getattr(holder.window(), "search", None))


@draws(_SEARCH)
def search(widget, mirror) -> dict:
    """The keyboard stays with the widget, whose first letter was typed
    before the page could have it. So the page draws where it is written."""
    return {
        "kind": "recentsSearch", "value": widget.text(), "placeholder": widget.placeholderText(),
        "written": widget.hasFocus(), "at": widget.cursorPosition(),
        "selected": [widget.selectionStart(), widget.selectionEnd()],
    }


@answers("write", _SEARCH)
def write(widget, at: int) -> None:
    widget.setFocus()
    widget.setCursorPosition(at)


@answers("clear", _SEARCH)
def clear(widget, _value) -> None:
    widget.clear()


@draws("history.hint.Hint")
def hint(widget, mirror) -> dict:
    return {
        "kind": "recentsHint",
        "parts": [{"keys": keys.split(), "does": does} for keys, does in widget.parts],
    }


@draws("history.toast.Toast")
def toast(widget, mirror) -> dict:
    return {
        "kind": "recentsToast", "text": widget.label.text(), **_from_bottom(widget),
        "side": _side(widget),
        "undo": None if widget.undo_button.isHidden() else pressed(widget.undo_button, mirror),
    }


@draws("history.combining.bar.PickedBar")
def picked(widget, mirror) -> dict:
    offered = [widget.compare_button, widget.join_button, widget.clear_button]
    return {
        "kind": "recentsPicked", "count": widget.count, "text": widget._said.text(),
        **_from_bottom(widget),
        "buttons": [
            {**pressed(button, mirror), "main": button is widget.join_button}
            for button in offered if not button.isHidden()
        ],
    }


def _side(toast) -> dict | None:
    """The edge it keeps to, however wide the page draws it."""
    at = toast.geometry()
    if toast.side == "left":
        return {"left": at.x()}
    if toast.side == "right":
        return {"right": toast.parentWidget().width() - at.x() - at.width()}
    return None


def _from_bottom(widget) -> dict:
    """Where it stands: its middle, and how far its foot is off the window's."""
    at = widget.geometry()
    return {"middle": at.x() + at.width() // 2, "lift": widget.parentWidget().height() - at.bottom()}
