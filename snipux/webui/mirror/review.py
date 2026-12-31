"""A screenshot's page: its canvas, its footer, and the backdrop's pop-up."""

from __future__ import annotations

import re

from ... import output
from ...design import icon_name
from ...i18n import tr
from .chrome import frame
from .drawing import answers, draws
from .layouts import laid_out
from .qt import menu_items

_STATUS = "annotate.status.FooterStatus"

@draws("review.window.ReviewWindow")
def review(widget, mirror) -> dict:
    page = {**frame(widget, mirror), "kind": "reviewPage" if widget.embedded else "review"}
    if widget.is_empty:
        return {**page, "body": mirror.node(widget._empty)}
    canvas = widget._canvas
    over = [
        widget._bar, widget.styling.popover, widget.more,
        widget.backing.panel, widget.crop_bar, widget._toast,
    ]
    body = mirror.canvas(canvas, over)
    mirror.unseen.append(widget._zoom_badge)
    return {**page, "body": body, "zoom": mirror.node(widget._zoom_badge)}


@draws(_STATUS)
def status(widget, mirror) -> dict:
    outcome = widget.outcome
    word = outcome.word if outcome is not None else ""
    return {
        "kind": "status", **_standing(widget),
        "changed": outcome.changed if outcome is not None else "",
        **(_place(outcome) if outcome is not None else {}),
        "said": {
            "times": widget.reports, "text": widget.reported,
            "folder": widget.reported_file is not None,
        },
        "words": {
            "ready": word, "done": word, "cancel": tr("Cancel"),
            "folder": tr("Show in Folder"),
        },
    }


def _place(outcome) -> dict:
    """The folder by its name, all of the path for who points at it, and what
    can be done there."""
    folder = outcome.path.parent
    doing = [{"id": "folder", "icon": "folder", "label": tr("Open folder")}]
    if outcome.move:
        doing.append({"id": "change", "icon": "pen", "label": outcome.move})
    doing.append({"id": "copyPath", "icon": "copy", "label": tr("Copy path")})
    return {
        "place": folder.name or str(folder), "path": output.display_path(outcome.path),
        "doing": doing,
    }


@answers("change", _STATUS)
def change_folder(widget, _value) -> None:
    widget.folderChangeWanted.emit()


@answers("copyPath", _STATUS)
def copy_path(widget, _value) -> None:
    if widget.outcome is None:
        return
    path = widget.outcome.path
    # One that is not there yet has a folder at most.
    output.copy_text_to_clipboard(str(path if path.exists() else path.parent))
    widget.report(tr("Copied the path"), ok=True)


def _standing(status) -> dict:
    """Its state, and what is said of it where that is more than the state."""
    if status.progress is not None:
        # The page counts for itself.
        words = re.sub(r"\s*\d+\s?%", "", status._message)
        return {
            "state": "working", "text": words, "progress": status.progress,
            "canStop": status.can_stop, "left": status.left,
        }
    if status.outcome is not None:
        return {"state": "done" if status.outcome.written else "ready", "text": ""}
    return {"state": "plain" if status.is_good else "failed", "text": status._message}


@answers("folder", _STATUS)
def show_in_folder(widget, _value) -> None:
    widget.pathClicked.emit()


@answers("stop", _STATUS)
def stop(widget, _value) -> None:
    widget.stopClicked.emit()


@draws("annotate.splitbutton.SplitButton")
def split(widget, mirror) -> dict:
    return {
        "kind": "split", "text": widget.main.text(), "tone": widget.tone,
        "icon": icon_name(widget.main.icon()),
        "main": mirror.node(widget.main), "more": mirror.node(widget.caret),
        "menu": menu_items(widget.menu, mirror) if widget.menu is not None else None,
    }


@draws("review.splitbutton.BackdropButton")
def backdrop_button(widget, mirror) -> dict:
    chip = widget.main.icon().pixmap(widget.main.iconSize())
    return {**split(widget, mirror), "chip": mirror.pictures.add_drawn(chip)}


@draws("review.backing.panel.BackdropPanel")
def backdrop(widget, mirror) -> dict:
    return {**laid_out(widget.layout(), mirror), "kind": "panel", "caret": widget._caret_x}


@draws("review.backing.swatch.GroundSwatch")
def ground(widget, mirror) -> dict:
    return {"kind": "ground", "on": widget.is_selected, "picture": mirror.picture_of(widget)}


@draws("annotate.crop.bar.CropBar")
def crop_bar(widget, mirror) -> dict:
    return {
        "kind": "cropBar", "name": widget.layout().itemAt(0).widget().text(),
        "shapes": [
            {"id": mirror.known(button), "text": button.text(), "value": str(shape)}
            for shape, button in widget.shape_buttons.items()
        ],
        "shape": str(widget.aspect), "size": widget.size_label.text(),
        "reset": mirror.node(widget.whole_button), "cancel": mirror.node(widget.cancel_button),
        "done": mirror.node(widget.done_button),
    }


@draws("overlaychrome.Toast")
def said(widget, mirror) -> dict:
    return {"kind": "said", "text": widget._text_label.text(), "times": widget.said}
