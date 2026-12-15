"""Every lesson: what it is called, and its steps."""

from __future__ import annotations

from snipux.i18n import tr

from .capture import hide_private, mark_up, pin, scrolling_screenshot
from .editing import beautify, screen_tools
from .model import Lesson
from .recording import instant_replay, record_and_trim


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
