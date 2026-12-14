"""Every lesson: what it is called, and its pages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from snipux.i18n import tr
from snipux.tour import Page

from .capture import hide_private, scrolling_screenshot, screen_tools
from .editing import beautify, mark_up, pin
from .recording import instant_replay, record_and_trim


@dataclass(frozen=True)
class Lesson:
    identifier: str
    icon: str
    title: str
    summary: str
    pages: Callable[[], list[Page]]


def _lessons() -> tuple[Lesson, ...]:
    return (
        Lesson("mark-up", "pen", tr("Mark up a snip"),
               tr("Draw, write and number things on a picture."), mark_up),
        Lesson("hide", "eyeOff", tr("Hide private details"),
               tr("Blur by hand, or let Snipux find passwords and keys."), hide_private),
        Lesson("scrolling", "scroll", tr("Scrolling screenshot"),
               tr("One tall picture of anything longer than the screen."),
               scrolling_screenshot),
        Lesson("record", "record", tr("Record and trim"),
               tr("Record the screen, then cut it down and export it."), record_and_trim),
        Lesson("replay", "timer", tr("Instant replay"),
               tr("Keep the last few minutes, and save them after the fact."), instant_replay),
        Lesson("pin", "pin", tr("Pin a snip"),
               tr("Keep a picture on top of everything while you work."), pin),
        Lesson("beautify", "image", tr("Edit and add a backdrop"),
               tr("Crop, and put a picture on a background with a shadow."), beautify),
        Lesson("screen-tools", "spotlight", tr("Measure, draw and make guides"),
               tr("Tools for the live screen, for calls and how-tos."), screen_tools),
    )


LESSONS = _lessons()
