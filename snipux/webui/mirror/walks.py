"""The tour and the lessons: something explained a step at a time."""

from __future__ import annotations

from ...i18n import tr
from .chrome import frame
from .drawing import answers, draws

_TOUR = "tour.window.TourWindow"
_LESSON = "lessons.window.LessonWindow"


@draws(_TOUR)
def tour(widget, mirror) -> dict:
    steps = [
        {"title": page.title, "text": page.text, "icon": page.icon,
         "keys": list(page.keys), "menu": list(page.menu)}
        for page in widget.pages
    ]
    return {**_walk(widget, mirror, steps), "aside": _button(widget.skip_button, mirror)}


@draws(_LESSON)
def lesson(widget, mirror) -> dict:
    steps = [
        {"title": step.title, "text": step.text, "keys": list(step.keys)} for step in widget.steps
    ]
    mirror.hole(widget.stage)
    return {
        **_walk(widget, mirror, steps),
        "counts": [_count(place, len(steps)) for place in range(1, len(steps) + 1)],
        "aside": _button(widget.try_button, mirror),
        "stage": mirror.box_of(widget.stage),
    }


def _walk(widget, mirror, steps: list[dict]) -> dict:
    return {
        **frame(widget, mirror),
        "kind": "walk", "at": widget.index, "steps": steps,
        "counts": [],
        "back": _button(widget.back_button, mirror),
        "next": _button(widget.next_button, mirror),
    }


def _count(place: int, steps: int) -> str:
    return tr("Step {step} of {steps}", step=place, steps=steps)


def _button(button, mirror) -> dict:
    return {
        "id": mirror.known(button), "text": button.text(),
        "hidden": button.isHidden(), "focused": button.hasFocus(),
    }


@answers("turn", _TOUR, _LESSON)
def turn(widget, to: int) -> None:
    """To any step, the way Back and Next go there."""
    while widget.index < to and not widget.is_last:
        widget.next_button.click()
    while widget.index > max(0, to):
        widget.back_button.click()
