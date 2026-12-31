"""Reading a window's widgets into nodes, and finding them again."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPixmap, QRegion
from PySide6.QtWidgets import QWidget
from shiboken6 import Shiboken

from .drawing import act_of, describer_of
from .layouts import laid_out
from .pictures import Pictures

_UNLIMITED = 16777215
# Without the window's own ground, which would square its corners, and
# whole, though the widget may be masked away (`Mirror.unseen`).
_AS_IT_IS = QWidget.RenderFlag.DrawChildren | QWidget.RenderFlag.IgnoreMask


class Mirror:
    def __init__(self, window: QWidget):
        self.window = window
        self.pictures = Pictures()
        # Where the page draws nothing, in the window's coordinates.
        self.holes: list[QRect] = []
        # The widgets in those places.
        self.shown: list[QWidget] = []
        # What the page is told beside the scene, by the widget it is of.
        self.lively: dict[str, dict] = {}
        # Over a hole, and drawn by the page: their own painting would show
        # round the edges of it.
        self.unseen: list[QWidget] = []
        # In a painted part: seen as Qt has them, over the page's picture.
        self.kept: list[QWidget] = []
        # All of the window but its own ground is the page's.
        self.covered = False
        self._widgets: dict[str, QWidget] = {}

    def describe(self) -> dict | None:
        self._widgets = {}
        self.holes, self.shown, self.unseen, self.kept, self.lively = [], [], [], [], {}
        self.covered = False
        return self.node(self.window)

    def node(self, widget: QWidget | None) -> dict | None:
        """`widget` as the page is told of it, or None while it is hidden."""
        if widget is None or (widget is not self.window and widget.isHidden()):
            return None
        describe = describer_of(type(widget)) or _anything
        return {"id": self.known(widget), **_common(widget), **describe(widget, self)}

    def known(self, thing) -> str:
        """The name the page can ask things of `thing` by, and no more: a
        widget described as part of another, or a menu's action."""
        name = str(Shiboken.getCppPointer(thing)[0])
        self._widgets[name] = thing
        return name

    def nodes(self, widgets) -> list[dict]:
        return [node for node in map(self.node, widgets) if node is not None]

    def hole(self, widget: QWidget) -> None:
        """Let `widget` itself be seen, and have its own mouse."""
        self.holes.append(QRect(*self.box_of(widget)))
        self.shown.append(widget)

    def box_of(self, widget: QWidget) -> list[int]:
        """Where `widget` is in the window."""
        corner = widget.mapTo(self.window, QPoint(0, 0))
        return [corner.x(), corner.y(), *_size(widget)]

    def live(self, widget: QWidget, **values) -> None:
        """Tell these beside the scene. A playhead moves many times a second,
        and the rest of the window should not be sent again for it."""
        self.lively[self.known(widget)] = values

    def keep(self, widget: QWidget) -> None:
        """Let `widget` paint itself over a picture of the rest."""
        self.kept.append(widget)

    def cover(self) -> None:
        """For a see-through window: the page draws everything in it, and the
        widgets would show behind that."""
        self.covered = True
        self.unseen += [each for each in self.window.children() if isinstance(each, QWidget)]

    def canvas(self, widget: QWidget, over: list[QWidget]) -> dict:
        """`widget` paints itself and has its own mouse. What lies `over` it
        is the page's, where Qt has it."""
        self.hole(widget)
        over = [each for each in over if each is not None and not each.isHidden()]
        self.unseen += over
        return {"kind": "canvas", "children": [self.placed(each, widget) for each in over]}

    def placed(self, widget: QWidget, within: QWidget) -> dict:
        """`widget`, and its place in `within`."""
        corner = widget.mapTo(within, QPoint(0, 0))
        return {**self.node(widget), "box": [corner.x(), corner.y(), *_size(widget)]}

    def picture_of(self, widget: QWidget) -> str | None:
        """What `widget` paints of itself."""
        ratio = widget.devicePixelRatioF()
        drawn = QPixmap(widget.size() * ratio)
        drawn.setDevicePixelRatio(ratio)
        drawn.fill(Qt.GlobalColor.transparent)
        widget.render(drawn, QPoint(), QRegion(), _AS_IT_IS)
        return self.pictures.add_drawn(drawn)

    def find(self, name: str):
        return self._widgets.get(name)

    def act(self, name: str, act: str, value) -> None:
        """Something was done to a widget that may have gone since."""
        widget = self._widgets.get(name)
        if widget is None or not Shiboken.isValid(widget) or not widget.isEnabled():
            return
        do = act_of(type(widget), act)
        if do is not None:
            do(widget, value)


def _common(widget: QWidget) -> dict:
    """What any widget may have, and only what this one has."""
    found: dict = {}
    if not widget.isEnabled():
        found["disabled"] = True
    if widget.accessibleName():
        found["name"] = widget.accessibleName()
    if widget.toolTip():
        found["tip"] = widget.toolTip()
    if widget.minimumWidth() == widget.maximumWidth():
        found["width"] = widget.maximumWidth()
    elif widget.maximumWidth() < _UNLIMITED:
        found["maxWidth"] = widget.maximumWidth()
    return found


def _anything(widget: QWidget, mirror: Mirror) -> dict:
    """A widget nobody described: what is laid out in it, or its own picture."""
    layout = widget.layout()
    if layout is not None:
        return laid_out(layout, mirror)
    inside = [each for each in widget.children() if isinstance(each, QWidget)]
    if type(widget) is QWidget and not inside:
        return {"kind": "row", "children": []}
    return {"kind": "picture", "picture": mirror.picture_of(widget), "size": _size(widget)}


def _size(widget: QWidget) -> list[int]:
    return [widget.width(), widget.height()]
