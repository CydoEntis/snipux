"""What a pick in the drawer does: the tool in hand's style changes, or the
selected mark's; a family's other tool is armed; Move acts on its mark."""

from __future__ import annotations

from PySide6.QtCore import QPointF

from snipux import markedit
from snipux.annotaterail.drawerparts import ALL_STAMPS
from snipux.annotaterail.rows import is_preset
from snipux.config.colour import add_recent_colour
from snipux.marks import PEN_OPACITY
from snipux.overlay.part import OverlayPart

# Picks that set the `ToolStyle` field of the same name to what was picked.
_FIELDS = ("size", "step_size", "opacity", "strength", "dim", "dash", "fill",
           "snap", "font", "text_size", "step_start", "bold", "box")
# Of those, the ones a slider sets: a drag of it is one step to undo.
_SLID = ("size", "step_size", "opacity", "strength", "dim")
# How far from the original a duplicate lands, in logical pixels.
_DUPLICATE_STEP = QPointF(16, 16)


class DrawerPicks(OverlayPart):
    def __init__(self, window, options):
        super().__init__(window)
        self._options = options
        # Counted, so each drag of a slider, or through the picker's colours,
        # is one step to undo.
        self._drags = 0
        self._colour_drags = 0
        self._colour_done = True
        options.drawer.picked.connect(self.pick)
        options.drawer.sliderPressed.connect(self._on_slider_pressed)
        options.picker.colourPicked.connect(self._on_colour)
        options.picker.eyedropRequested.connect(self._on_eyedrop)

    def pick(self, key: str, value) -> None:
        if key in _FIELDS:
            self._set(key, value)
            return
        handler = {
            "tool": self.window.bar.select_tool,
            "marker": self._on_marker,
            "pen": self._on_pen,
            "both_heads": lambda heads: self._set("both_heads", heads == "both"),
            "picker": lambda _value: self._options.toggle_picker(),
            "sensitive": self.window.bar.hideSensitiveToggled.emit,
            "act": self._act,
            "erase_all": lambda _value: self._erase_all(),
        }.get(key)
        if handler is not None:
            handler(value)

    def _set(self, field: str, value) -> None:
        drawer = self._options.drawer
        merging = f"{field}:{self._drags}" if field in _SLID and drawer.is_dragging else ""
        self.window.markpick.set_style(merging=merging, **{field: value})

    def _on_slider_pressed(self) -> None:
        self._drags += 1

    def _on_pen(self, kind: str) -> None:
        """A kind of pen starts at its own opacity, and the rail shows it."""
        self.window.markpick.set_style(pen=kind, opacity=PEN_OPACITY[kind])
        self.window.bar.set_pen_kind(kind)

    def _on_marker(self, entry: str) -> None:
        menus = self.window.menus
        if entry == "step":
            self.window.bar.select_tool("step")
        elif entry == ALL_STAMPS:
            self.window.bar.select_tool("stamp")
            menus.open("stamp")
        else:
            menus.pick_stamp(entry)

    def _on_colour(self, colour: str, done: bool) -> None:
        """A drag through the picker's colours is one step to undo, and only
        where it ends is a colour to offer again."""
        if self._colour_done:
            self._colour_drags += 1
        self._colour_done = done
        if done and not is_preset(colour):
            add_recent_colour(colour)
        self.window.markpick.set_style(merging=f"colour:{self._colour_drags}", colour=colour)

    def _on_eyedrop(self) -> None:
        self.window.popups.close(animate=False)
        self.window.eyedropper.toggle()

    def _act(self, action: str) -> None:
        window = self.window
        mark = window.markpick.selected
        if mark is None:
            return
        store = window.ink.store
        if action == "duplicate":
            copy = markedit.moved(mark, _DUPLICATE_STEP)
            store.add(copy)
            window.markpick.select(copy)
        elif action in ("front", "back"):
            store.restack(mark, to_front=action == "front")
        elif action == "delete":
            store.remove(mark)
        window.update()

    def _erase_all(self) -> None:
        self.window.ink.clear()
        self.window.update()
