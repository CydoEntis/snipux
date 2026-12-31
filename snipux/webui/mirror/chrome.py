"""The window every Snipux window is: its title bar, body and footer, and the
parts of `winchrome` more than one of them has."""

from __future__ import annotations

from .drawing import answers, draws
from .layouts import laid_out
from .qt import words


@draws("winchrome.window.WinWindow")
def window(widget, mirror) -> dict:
    return {
        **frame(widget, mirror),
        "kind": "window",
        "body": mirror.node(widget.body),
    }


def frame(widget, mirror) -> dict:
    """What any window has round its body, as tall as Qt has it."""
    footer = widget.footer
    return {
        "mark": not widget.title_mark.isHidden(),
        "heading": widget.title_label.text(),
        "detail": widget.title_detail.text(),
        "barHeight": widget.title_bar.height(),
        "footer": mirror.node(footer),
        "footerHeight": footer.maximumHeight() if footer is not None else 0,
        "oneSize": widget.maximise_button.isHidden(),
    }


def offered(buttons, mirror) -> list[dict]:
    """The buttons on show, and which of them Return would press."""
    return [
        {**mirror.node(button), "focused": button.hasFocus()}
        for button in buttons if not button.isHidden()
    ]


@answers("minimise", "winchrome.window.WinWindow")
def minimise(widget, _value) -> None:
    widget.minimise_button.click()


@answers("maximise", "winchrome.window.WinWindow")
def maximise(widget, _value) -> None:
    widget.maximise_button.click()


@answers("close", "winchrome.window.WinWindow")
def close(widget, _value) -> None:
    widget.close_button.click()


@draws("winchrome.buttons.AccentButton")
def accent(widget, mirror) -> dict:
    return {"kind": "button", "text": widget.text(), "role": "primary"}


@draws("winchrome.emptystate.EmptyState")
def empty(widget, mirror) -> dict:
    return {
        "kind": "empty", "heading": widget.heading.text(), "text": widget.line.text(),
        "hint": widget.hint.text(), "over": widget.drag_active,
        "open": mirror.node(widget.open_button),
    }


@draws("winchrome.zoom.ZoomBadge")
def zoom(widget, mirror) -> dict:
    return {
        "kind": "zoom", "percent": widget.zoom, "fitted": widget.fitted,
        "least": widget._minus._enabled_look is False,
        "most": widget._plus._enabled_look is False,
        "names": [
            widget._minus.accessibleName(), widget._percent.toolTip(),
            widget._plus.accessibleName(), widget._fit.text(), widget._fit.toolTip(),
        ],
    }


@answers("zoom", "winchrome.zoom.ZoomBadge")
def change_zoom(widget, part: str) -> None:
    getattr(widget, f"_{part}").clicked.emit()


@draws("winchrome.switch.Switch")
def switch(widget, mirror) -> dict:
    return {"kind": "toggle", "on": widget.isChecked()}
