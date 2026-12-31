"""One of the recents looked at, and several of them made into one picture."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt

from .drawing import answers, draws
from .recents import pressed
from .recentscards import key_of, seen_as

_VIEWER = "history.viewer.Viewer"
_COMBINE = "history.combining.page.CombinePage"
_COMPARE = "history.comparing.page.ComparePage"

# As many pixels as a picture that is one of several is ever drawn with.
_PIECE_EDGE = 1600


@draws(_VIEWER)
def viewer(widget, mirror) -> dict:
    from ...history.pill import ICONS

    overlay = widget.window()
    entry, shown = widget.entry, overlay.rail.entries
    return {
        "kind": "recentsViewer", "key": key_of(entry), **_body(widget, mirror),
        "place": shown.index(entry) if entry in shown else 0,
        "title": overlay.browsing.catalog.title_of(entry), "note": widget.meta.text(),
        "before": pressed(widget.before_button, mirror),
        "after": pressed(widget.after_button, mirror),
        "close": pressed(widget.close_button, mirror), "zoom": _zoom_words(),
        "buttons": [
            {**pressed(button, mirror), "icon": ICONS[action], "main": action.name == "COPY"}
            for action, button in widget.buttons.items()
        ],
    }


def _zoom_words() -> dict:
    from ...i18n import tr

    return {"out": tr("Zoom out"), "in": tr("Zoom in"), "fit": tr("Fit")}


def _body(widget, mirror) -> dict:
    from ...history.entries import text_of

    words = text_of(widget.entry)
    if words is not None:
        return {"words": words}
    body = widget.body
    size = body._natural_size().toSize()
    return {
        "size": [size.width(), size.height()], "small": mirror.pictures.sent(seen_as(widget.entry)),
        "plays": body._plays, "duration": body._duration, **_whole(widget.entry, body, mirror),
    }


def _whole(entry, body, mirror) -> dict:
    """A saved one the page reads from its file, as large as it is. Only what
    is in memory alone has to be handed over."""
    from ...history.entries import file_of, taken_at

    path = file_of(entry)
    if path is not None and not body._plays:
        return {"file": f"{path.resolve().as_uri()}?{taken_at(entry).timestamp()}"}
    return {"picture": mirror.pictures.add_for(f"whole {seen_as(entry)}", lambda: body._image)}


@answers("play", _VIEWER)
def play(widget, _value) -> None:
    widget.body.play_clicked.emit()


@draws(_COMBINE)
def combining(widget, mirror) -> dict:
    from ...combo.layout import lay_out
    from ...combo.style import names

    pictures, combo = widget._pictures, widget.combo
    laid = lay_out([picture.size() for picture in pictures], combo)
    return {
        "kind": "recentsCombine", "size": [laid.size.width(), laid.size.height()],
        "stacked": combo.stacked, "between": combo.between.name.lower(),
        "pieces": [
            {"picture": _piece(picture, mirror), "box": _box(at), "name": name, "nameBox": _box(room)}
            for picture, at, room, name in zip(
                pictures, laid.pictures, laid.names, names(len(pictures))
            )
        ],
        "gaps": [_box(gap) for gap in laid.gaps],
        "ways": _choices(widget.ways, mirror), "betweens": _choices(widget.betweens, mirror),
        **_ends(widget, mirror),
    }


@draws(_COMPARE)
def comparing(widget, mirror) -> dict:
    made = widget.made
    return {
        "kind": "recentsCompare", "text": widget.said.text(), "working": widget.found is None,
        "size": [made.width(), made.height()],
        "picture": None if made.isNull() else _fitted(widget._preview, made, mirror),
        "ways": _choices(widget.ways, mirror), "stopped": not widget.ways.isEnabled(),
        **_ends(widget, mirror),
    }


def _ends(page, mirror) -> dict:
    return {
        "copy": pressed(page.copy_button, mirror), "edit": pressed(page.edit_button, mirror),
        "back": pressed(page.back_button, mirror),
    }


def _choices(widget, mirror) -> list[dict]:
    return [
        {"id": mirror.known(button), "value": name, "label": button.text(), "on": button.isChecked()}
        for name, button in widget.buttons.items()
    ]


def _box(rect) -> list[float]:
    return [rect.x(), rect.y(), rect.width(), rect.height()]


def _piece(picture, mirror) -> str | None:
    return _smaller(picture, QSize(_PIECE_EDGE, _PIECE_EDGE), mirror)


def _fitted(preview, picture, mirror) -> str | None:
    """No larger than it is seen: side by side two screens are 8000 across."""
    return _smaller(picture, preview.size() * preview.devicePixelRatioF(), mirror)


def _smaller(picture, room: QSize, mirror) -> str | None:
    if picture.width() <= room.width() and picture.height() <= room.height():
        return mirror.pictures.add(picture)
    return mirror.pictures.add_for(
        f"{picture.cacheKey()} {room.width()}×{room.height()}",
        lambda: picture.scaled(
            room, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ),
    )
