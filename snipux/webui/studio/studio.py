"""The resident's side of the studio: which parts are on show, what they say,
and how long the helper that draws them is kept."""

from __future__ import annotations

import json
from itertools import count
from typing import TYPE_CHECKING
from weakref import WeakValueDictionary

from PySide6.QtCore import QCoreApplication, QObject, QPointF, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QImage, QMouseEvent
from shiboken6 import Shiboken

from ... import log
from ...i18n import language
from ...rail.screens import screen_of
from ..atlas import Atlas
from ..look import current_look
from . import mark, mouse
from .starting import HelperProcess

if TYPE_CHECKING:
    from ..painted import Painted

_SOONEST_MS = 40
# Started after the first frame of a snip and not beside it, where the two are
# after the same processor. Nobody sees the wait: the bars are shown as they
# were last time until the helper is there.
_OUT_OF_THE_WAY_MS = 80
# How long the helper stays after the last part went: a few snips in a row
# each have it at hand, and an afternoon without one does not pay for it.
KEEP_MS = 5 * 60 * 1000
# One that never gets as far as its page is not started for ever.
_MOST_FAILURES = 2

_studio: Studio | None = None


def the_studio() -> Studio:
    global _studio
    if _studio is None:
        _studio = Studio()
    return _studio


def is_ready() -> bool:
    return _studio is not None and _studio.begun


def wake() -> None:
    """Have the helper started, if it is not there: something is about to be
    drawn."""
    the_studio().wake()


def stop() -> None:
    if _studio is not None:
        _studio.rest()


class Studio(QObject):
    def __init__(self):
        super().__init__()
        # Weakly: a bar is gone once whoever put it up lets go of it.
        self._parts: WeakValueDictionary[int, Painted] = WeakValueDictionary()
        self._names = count(1)
        self._helper: HelperProcess | None = None
        self._failures = 0
        self.begun = False
        self._sent = ""
        self._screen = ""
        self._number = 0
        # The part the mouse is over, as the page knows it.
        self._pointed = 0
        self._atlas = Atlas(mark.SIZE)
        self._starting = QTimer(self, singleShot=True, interval=_OUT_OF_THE_WAY_MS)
        self._starting.timeout.connect(self._start)
        self._soon = QTimer(self, singleShot=True)
        self._soon.timeout.connect(self.refresh)
        self._idle = QTimer(self, singleShot=True, interval=KEEP_MS)
        self._idle.timeout.connect(self._rest_if_idle)
        QCoreApplication.instance().aboutToQuit.connect(self.rest)

    # -- the helper ----------------------------------------------------------

    @property
    def is_hopeless(self) -> bool:
        return self._failures >= _MOST_FAILURES

    def wake(self) -> None:
        self._idle.start()
        if self._helper is None and not self.is_hopeless and not self._starting.isActive():
            self._starting.start()

    def _start(self) -> None:
        self._helper = helper = HelperProcess(self)
        helper.ready.connect(self._begin)
        helper.asked.connect(self._act)
        helper.drawn.connect(self._hand_out)
        helper.cursor_changed.connect(self._point_with)
        helper.died.connect(self._fall_back)

    def rest(self) -> None:
        """Let the helper go, and all it took with it."""
        self.begun = False
        self._idle.stop()
        self._starting.stop()
        if self._helper is not None:
            self._helper.stop()
            self._helper = None

    def _rest_if_idle(self) -> None:
        if self._on_show():
            self._idle.start()
        else:
            self.rest()

    def _begin(self) -> None:
        self.begun = True
        self._failures = 0
        self._sent = self._screen = ""
        for part in self.parts.values():
            part.mirror.pictures.forget()
        self.refresh()

    def _fall_back(self) -> None:
        """The helper died: the widgets on show paint themselves again, and
        the next one shown has a new one."""
        log.note("entis: the helper that draws the bars ended")
        if not self.begun:
            self._failures += 1
        self.rest()
        for part in self._on_show().values():
            part.give_up()

    def _tell(self, what: str, **more) -> None:
        if self.begun:
            self._helper.say({"do": what, **more})

    # -- the parts -----------------------------------------------------------

    def add(self, part: Painted) -> int:
        """What `part` is known here by."""
        name = next(self._names)
        self._parts[name] = part
        return name

    @property
    def parts(self) -> dict[int, Painted]:
        return {name: part for name, part in self._parts.items() if Shiboken.isValid(part)}

    def _on_show(self) -> dict[int, Painted]:
        return {name: part for name, part in self.parts.items() if part.is_on_show()}

    def soon(self, within: int = _SOONEST_MS) -> None:
        """Once for all that ask: a snip opens with half a dozen parts."""
        if not self._soon.isActive() or within < self._soon.remainingTime():
            self._soon.start(within)

    def refresh(self) -> None:
        """Send every part that is on show, if any is not as it was sent."""
        shown = self._on_show()
        if shown:
            self._idle.start()
        nodes = {name: self._described(part) for name, part in shown.items()}
        if not self.begun:
            return
        self._look_sharp(list(shown.values()))
        places = self._atlas.place({name: part.size() for name, part in shown.items()})
        fresh = {}
        for part in shown.values():
            fresh.update(part.mirror.pictures.take_fresh())
        if fresh:
            self._tell("pictures", fresh=json.dumps(fresh))
        scene = json.dumps(_scene(nodes, places, self._atlas.size()), ensure_ascii=False)
        if scene != self._sent:
            self._sent = scene
            self._send(scene, places)

    def _described(self, part: Painted) -> dict | None:
        try:
            return part.describe()
        except Exception as error:  # noqa: BLE001 -- the widget under it still works
            log.note(f"entis: {type(error).__name__}: {error}")
            part.give_up()
            return None

    def _look_sharp(self, shown: list[Painted]) -> None:
        """Draw as finely as the finest screen any of them is on."""
        screens = [screen_of(part) for part in shown]
        finest = max(screens, key=lambda each: each.devicePixelRatio(), default=None)
        if finest is not None and finest.name() != self._screen:
            self._screen = finest.name()
            self._tell("screen", name=self._screen)

    def _send(self, scene: str, places: dict[int, QRect]) -> None:
        self._number = (self._number + 1) % mark.NUMBERS
        self._tell(
            "scene", number=self._number, scene=f'{{"number": {self._number}, {scene[1:]}',
            places={name: list(rect.getRect()) for name, rect in places.items()},
            size=list(self._atlas.size().toTuple()),
        )

    def give_again(self, name: int) -> None:
        self._tell("again", part=name)

    # -- what the page says --------------------------------------------------

    def _act(self, node: str, name: str, value: str) -> None:
        if name == "broken":
            log.note(f"entis: {value}")
            self._fall_back()
            return
        for part in self.parts.values():
            part.act(node, name, json.loads(value or "null"))
        self.refresh()

    def _hand_out(self, name: int, picture: QImage) -> None:
        part = self.parts.get(name)
        if part is not None:
            part.take(picture)

    # -- the mouse -----------------------------------------------------------

    def point(self, name: int, event: QMouseEvent, at: QPointF) -> None:
        """`event`, at `at` of the part called `name`."""
        place = self._atlas.places.get(name)
        if place is not None and self.begun:
            self._pointed = name
            self._helper.say(mouse.said(event, at + QPointF(place.topLeft())))

    def leave(self, name: int) -> None:
        """The mouse is over the part called `name` no more, or that is gone:
        left where it was, it would be over whatever is drawn there next."""
        if name == self._pointed:
            self._pointed = 0
            self._tell("leave")

    def _point_with(self, shape: int) -> None:
        for part in self.parts.values():
            part.point_with(QCursor(Qt.CursorShape(shape)))


def _scene(nodes: dict, places: dict, size: QSize) -> dict:
    children = [
        {**node, "box": list(places[name].getRect())} for name, node in nodes.items() if node
    ]
    return {
        "scene": "parts", "size": list(size.toTuple()), "title": "", "language": language(), "active": True,
        "maximised": False, "look": current_look(),
        "root": {"id": "parts", "kind": "parts", "children": children},
    }
