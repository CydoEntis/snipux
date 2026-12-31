"""The how-to guide's window."""

from __future__ import annotations

from weakref import WeakKeyDictionary

from ...i18n import tr
from .chrome import frame
from .drawing import answers, draws

_GUIDE = "guide.window.GuideWindow"
# A row is made anew whenever a step moves. Its picture need not be sent anew.
_pictures: WeakKeyDictionary = WeakKeyDictionary()


@draws(_GUIDE)
def guide(widget, mirror) -> dict:
    return {
        **frame(widget, mirror),
        "kind": "guide",
        "title": mirror.node(widget.title_field),
        "steps": [_step(row, place, mirror) for place, row in enumerate(widget.rows, 1)],
    }


def _step(row, place: int, mirror) -> dict:
    picture = _pictures.setdefault(row.step, row.picture.pixmap())
    return {
        "key": _key(row.step), "name": tr("Step {number}", number=place),
        "field": mirror.known(row.field), "words": row.field.text(),
        "asks": row.field.placeholderText(),
        "remove": mirror.known(row.remove_button), "removes": row.remove_button.toolTip(),
        "picture": mirror.pictures.add(picture),
    }


def _key(step) -> str:
    return str(id(step))


@answers("order", _GUIDE)
def put_in_order(widget, keys: list[str]) -> None:
    """Dragged past others it goes there in one move, for one new set of rows."""
    steps = widget.guide.steps
    wanted = [step for key in keys for step in steps if _key(step) == key]
    for step in _moved(steps, wanted):
        at = steps.index(step)
        widget.rows[at].moved.emit(step, wanted.index(step) - at)


def _moved(steps: list, wanted: list) -> list:
    """The one whose move is all of the difference, or else every one."""
    if steps == wanted or len(steps) != len(wanted):
        return []
    for step in steps:
        if [each for each in steps if each is not step] == [
            each for each in wanted if each is not step
        ]:
            return [step]
    return wanted
