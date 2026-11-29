"""The mark model and its undo/redo history, shared by every surface that
can be annotated.

`docs/design/handoff-windows.md` is explicit that the review window's
Annotate mode uses "the same mark model" as the overlay and "must not become
a second editor". This module is what makes that literally true: the overlay
and the review window both drive one `MarkStore`, so a fix to erase ordering
or a change to what `clear` means lands in both by construction rather than
by remembering to.

Deliberately Qt-light and geometry-agnostic. The store knows nothing about
selections, images, zoom or coordinate spaces -- a `Shape`'s points are in
whatever space its owner draws in (window coordinates for the overlay, image
coordinates for the review window, per the design) and the store never looks
at them except to hit-test, which the shapes do themselves.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Callable

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QLineEdit

from . import shapes as shapes_module
from . import textsnap
from .design import tokens
from .shapes import Shape


@dataclass(frozen=True)
class MarkAction:
    """One entry in a `MarkStore`'s history.

    `kind` is `'replace'` for a mark changed where it is, with `shape` its
    (before, after, what `MarkStore.replace` was merging),
    `'add'` for a mark that was appended, `'add_all'` for several
    appended together, `'erase'` for one that was removed, or `'clear'` for
    the whole list emptied in one step. `index` is the position in draw
    order the action happened at -- for `'add_all'` the first of the batch,
    and unused for `'clear'`, which always empties and restores the entire
    list. `shape` is the single `Shape` for `'add'`/`'erase'`, or a tuple
    for `'add_all'` (the batch) and `'clear'` (every mark that was on
    screen).

    Carrying the index is what lets an undone erase go back exactly where
    it was rather than on the end: an erase can remove from the middle of
    the list, unlike an add, which always appends.
    """

    kind: str
    index: int
    shape: object


class MarkStore(QObject):
    """The ink layer: an ordered list of marks plus one undo/redo history
    that every kind of change takes its turn in.

    Draw order is paint order, and `erase` walks it back to front so an
    overlap resolves to whichever mark is actually visible at that pixel.

    `changed` fires on every mutation. Owners connect it to whatever they
    need to keep in step -- a repaint, the floating bar's undo/redo
    buttons, a dirty flag in a footer -- rather than each mutating method
    knowing about any of them.
    """

    changed = pyqtSignal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._marks: list[Shape] = []
        self._undo: list[MarkAction] = []
        self._redo: list[MarkAction] = []

    # -- reading ---------------------------------------------------------

    @property
    def marks(self) -> tuple[Shape, ...]:
        """Contents in paint order. A copy, so a caller iterating cannot be
        surprised by a mutation mid-loop.
        """
        return tuple(self._marks)

    def __len__(self) -> int:
        return len(self._marks)

    def __bool__(self) -> bool:
        return bool(self._marks)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    # -- mutating --------------------------------------------------------

    def add(self, shape: Shape) -> None:
        """Append `shape` and clear the redo stack.

        A mark committed after an undo makes whatever was undone
        unreachable by redo, the same as any ordinary history.
        """
        self._undo.append(MarkAction("add", len(self._marks), shape))
        self._marks.append(shape)
        self._redo.clear()
        self.changed.emit()

    def add_all(self, shapes) -> None:
        """Append every shape in `shapes`, in order, as one step of history.

        For marks placed together rather than drawn one by one -- the boxes
        automatic hiding puts down in a single pass. Undoing that should
        take them all away at once: needing one undo per box would make a
        wrong batch of twelve cost twelve presses to get rid of.

        An empty batch is not a step and emits nothing.
        """
        batch = tuple(shapes)
        if not batch:
            return
        self._undo.append(MarkAction("add_all", len(self._marks), batch))
        self._marks.extend(batch)
        self._redo.clear()
        self.changed.emit()

    def erase(self, point: QPointF, slack: float = 0.0, *, among=None) -> Shape | None:
        """Remove and return the topmost mark under `point`, or None.

        Back to front, so an overlap resolves to the visible one. A miss
        removes nothing and raises nothing -- not every click lands on ink.

        `slack` widens the click into a small ring of probes, in the same
        units the marks are in. A shape's hit tolerance is fixed in document
        units, so on a view that scales the document down -- the review
        window at anything under 100% -- it shrinks to a couple of screen
        pixels and a thin outline becomes almost unclickable. Callers that
        scale pass the slack that restores it.

        Two passes, and the order is the point. Outlines first, all of them,
        so clicking near a mark inside a box still takes the mark. Only when
        nothing anywhere was hit does the second pass consider enclosed
        areas, so clicking the empty middle of a box takes the box rather
        than doing nothing at all -- which is what made the eraser look like
        it only worked on freehand strokes.
        """
        shape = self.mark_at(point, slack, among=among)
        if shape is not None:
            self.remove(shape)
        return shape

    def mark_at(
        self, point: QPointF, slack: float = 0.0, *, among=None
    ) -> Shape | None:
        """The mark `erase` would take. `among`, when given, says of each
        mark whether it is one to consider -- on a recording, whether it is
        on screen."""
        probes = [point]
        if slack > 0:
            probes += [
                QPointF(point.x() + dx * slack, point.y() + dy * slack)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                               (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7))
            ]

        for test in (lambda s, pt: s.hit_test(pt), lambda s, pt: s.interior_hit_test(pt)):
            for index in range(len(self._marks) - 1, -1, -1):
                shape = self._marks[index]
                if among is not None and not among(shape):
                    continue
                if any(test(shape, probe) for probe in probes):
                    return shape
        return None

    def index_of(self, shape: Shape) -> int:
        """Where `shape` itself is, and not a mark equal to it, or -1."""
        return next(
            (index for index, mark in enumerate(self._marks) if mark is shape), -1
        )

    def remove(self, shape: Shape) -> None:
        index = self.index_of(shape)
        if index < 0:
            return
        self._marks.pop(index)
        self._undo.append(MarkAction("erase", index, shape))
        self._redo.clear()
        self.changed.emit()

    def replace(self, old: Shape, new: Shape, *, merging: str = "") -> None:
        """Put `new` where `old` is, as one step.

        `merging` names what is being changed: a step for the same thing
        that ended on `old` is carried on rather than followed by another,
        so that a slider dragged through ten sizes is undone at once.
        """
        index = self.index_of(old)
        if index < 0:
            return
        last = self._undo[-1] if self._undo else None
        if (
            merging
            and last is not None
            and last.kind == "replace"
            and last.shape[1] is old
            and last.shape[2] == merging
        ):
            self._undo.pop()
            first = last.shape[0]
        else:
            first = old
        self._undo.append(MarkAction("replace", index, (first, new, merging)))
        self._marks[index] = new
        self._redo.clear()
        self.changed.emit()

    def clear(self) -> bool:
        """Empty the list as a single undoable step. False if there was
        nothing to clear, so a caller knows whether to toast.

        Clear takes its turn in the general history rather than dropping
        everything outright: it sits in the same bar as undo and redo, and
        is the most destructive button in the tool.
        """
        if not self._marks:
            return False
        self._undo.append(MarkAction("clear", 0, tuple(self._marks)))
        self._marks = []
        self._redo.clear()
        self.changed.emit()
        return True

    def reset(self, keep=()) -> None:
        """Drop every mark and both stacks outright, with no way back.

        Esc's discard, not the bar's clear: a leave-immediately gesture,
        not a button sitting next to undo where a mis-aimed click is easy.

        `keep` is marks, compared by identity, that stay. What is kept
        becomes the one step left in the history, so a single undo still
        takes it away; every older step holds indexes into a list that no
        longer exists.
        """
        kept = [mark for mark in self._marks if any(mark is one for one in keep)]
        self._marks = kept
        self._undo = [MarkAction("add_all", 0, tuple(kept))] if kept else []
        self._redo = []
        self.changed.emit()

    def undo(self) -> None:
        """Invert the newest action and move it to the redo stack.

        An 'add' is undone by removing that mark; an 'erase' by reinserting
        it at the index it was removed from; a 'clear' by restoring every
        mark it carries in its original draw order. A no-op with nothing to
        undo.
        """
        if not self._undo:
            return
        action = self._undo.pop()
        if action.kind == "add":
            self._marks.pop(action.index)
        elif action.kind == "add_all":
            del self._marks[action.index:action.index + len(action.shape)]
        elif action.kind == "erase":
            self._marks.insert(action.index, action.shape)
        elif action.kind == "replace":
            self._marks[action.index] = action.shape[0]
        else:
            self._marks = list(action.shape)
        self._redo.append(action)
        self.changed.emit()

    def redo(self) -> None:
        """Replay the newest undone action. The exact mirror of `undo`."""
        if not self._redo:
            return
        action = self._redo.pop()
        if action.kind == "add":
            self._marks.insert(action.index, action.shape)
        elif action.kind == "add_all":
            self._marks[action.index:action.index] = list(action.shape)
        elif action.kind == "erase":
            self._marks.pop(action.index)
        elif action.kind == "replace":
            self._marks[action.index] = action.shape[1]
        else:
            self._marks = []
        self._undo.append(action)
        self.changed.emit()


@dataclass(frozen=True)
class ToolStyle:
    """What one tool's next mark is drawn with.

    Every tool carries every field whether it uses it or not, the way the
    handoff's per-tool style does; `begin_stroke` passes `fill` and `dash` on
    only to a shape that has them, and `tokens.STYLE_SECTIONS` is what says
    which fields a tool's popover offers. `colour` is a hex string, the form
    the swatches are in.
    """

    colour: str
    size: int
    dash: str = "solid"
    fill: str = "outline"
    strength: int = tokens.Metric.BLUR_DEFAULT
    # A `SNAP_CYCLE` name: whether a highlighter sweep fits itself to the
    # text under it on release (`snap_to_text`).
    snap: str = "text"


def _clamped(value: int, bounds: tuple[int, int]) -> int:
    low, high = bounds
    return max(low, min(value, high))


class ToolStyles:
    """Each tool's style, kept apart: setting a dashed red box leaves the pen
    the acid line it was.

    Seeded from `tokens.DEFAULT_STYLE`, under whatever the user saved as
    their own defaults in Settings (`configure`), and never written to disk
    -- the handoff's state model is explicit that a per-snip override must
    not silently change the user's preferences.

    A redaction's strength is its own too, rather than one strength the blur
    and pixelate tools share: the same number is a light smudge to one and
    coarse blocks to the other.
    """

    def __init__(self) -> None:
        self._styles: dict[str, ToolStyle] = {}
        self._default_ink: str | None = None
        self._overrides: dict[str, dict] = {}
        self.reset()

    def reset(self) -> None:
        """Every tool back to its first-run seed, with no saved defaults."""
        self._default_ink = None
        self._overrides = {}
        self._styles = {tool: self._seed(tool) for tool in tokens.TOOLS}

    def configure(self, default_ink: str | None, overrides: dict[str, dict]) -> None:
        """Seed every tool from the user's saved defaults: `default_ink` for
        every tool that draws in a colour, or None for each tool's own, and
        `overrides` -- tool -> the `tokens.STYLE_SECTIONS` fields set for it
        alone, which win over both (`setup_desktop.load_style_defaults`).

        Only a change re-seeds. Every overlay and review window calls this
        as it opens, and the same settings again must leave a style set
        mid-session as it was -- a colour picked on one snip is still
        picked on the next. New settings are the user saying what tools
        should start with, so they replace what the session had.
        """
        overrides = {tool: dict(fields) for tool, fields in overrides.items()}
        if (default_ink, overrides) == (self._default_ink, self._overrides):
            return
        self._default_ink = default_ink
        self._overrides = overrides
        self._styles = {tool: self._seed(tool) for tool in tokens.TOOLS}

    def _seed(self, tool: str | None) -> ToolStyle:
        seed = tokens.DEFAULT_STYLE.get(tool, tokens.DEFAULT_STYLE_OTHER)
        own = self._overrides.get(tool, {})
        colour = seed["color"]
        # Only a tool whose popover offers a colour takes the default ink:
        # the rest have none to take, and a blur seeded "red" would only
        # confuse the next thing to read it.
        if "color" in tokens.STYLE_SECTIONS.get(tool, []):
            colour = own.get("color") or self._default_ink or colour
        return ToolStyle(
            colour=colour,
            size=own.get("size", seed["size"]),
            dash=own.get("dash", seed["dash"]),
            fill=own.get("fill", seed["fill"]),
            strength=own.get("strength", tokens.Metric.BLUR_DEFAULT),
            snap=own.get("snap", seed.get("snap", "text")),
        )

    def of(self, tool: str | None) -> ToolStyle:
        """`tool`'s style. None -- nothing armed yet -- has the seed every
        tool without one of its own starts from.
        """
        return self._styles.get(tool) or self._seed(tool)

    def update(self, tool: str, **changes) -> ToolStyle:
        """Change `tool`'s style and return what it is now, with its size and
        strength held inside `tokens.STROKE_RANGE` and `STRENGTH_RANGE`.
        """
        style = replace(self.of(tool), **changes)
        style = replace(
            style,
            size=_clamped(style.size, tokens.STROKE_RANGE),
            strength=_clamped(style.strength, tokens.STRENGTH_RANGE),
        )
        self._styles[tool] = style
        return style


# One for the whole process. The handoff has per-tool style persist across
# snips within a session, and every overlay and review window is built fresh,
# so the style has to live somewhere that outlives each of them.
session_styles = ToolStyles()


# Tool name -> Shape subclass. Kept here rather than in overlay.py because
# the review window's Annotate mode builds marks from the very same tool
# names -- the design's "one tool set, one mark model, two places it can
# appear". A tool added to one surface is a tool both surfaces get.
FREEHAND_TOOLS = {"pen": shapes_module.Pen, "highlighter": shapes_module.Highlighter}
TWO_POINT_TOOLS = {
    "arrow": shapes_module.Arrow,
    "rect": shapes_module.Rectangle,
    "ellipse": shapes_module.Ellipse,
    "line": shapes_module.Line,
    "callout": shapes_module.Callout,
}
# The redaction family: one tool per sibling, so which one a drag commits is
# the tool itself rather than a mode read off a tray.
REDACTION_TOOLS = {
    "blur": shapes_module.Blur,
    "pixelate": shapes_module.Pixelate,
    "blackout": shapes_module.Blackout,
    "spotlight": shapes_module.Spotlight,
}


def begin_stroke(
    tool: str | None,
    point: QPointF,
    *,
    colour,
    stroke_width: int,
    step_number: int = 1,
    blur_strength: int | None = None,
    fill: str = "outline",
    dash: str = "solid",
) -> Shape | None:
    """The shape a press with `tool` starts, or None if that tool has no
    drag gesture (`step` commits on the click; `text` opens an editor; the
    eraser removes rather than adds).

    `point` is in whatever space the caller draws in -- window coordinates
    for the overlay, image coordinates for the review window. The shape
    neither knows nor cares, which is what lets one factory serve both.

    `fill` and `dash` are `FILL_CYCLE`/`DASH_CYCLE` names, and reach only a
    shape that has them: a rectangle or ellipse takes both, a line or arrow
    only `dash`, every other tool neither. The handoff remembers a style per
    tool with both keys in it whether that tool uses them or not, so a
    caller can pass one straight through. The defaults are the look every
    mark had before either existed.
    """
    if tool in FREEHAND_TOOLS:
        return FREEHAND_TOOLS[tool](
            colour=colour, stroke_width=stroke_width, points=[point]
        )
    if tool in TWO_POINT_TOOLS:
        shape_class = TWO_POINT_TOOLS[tool]
        taken = {each.name for each in fields(shape_class)}
        style = {
            name: value for name, value in (("fill", fill), ("dash", dash)) if name in taken
        }
        return shape_class(
            colour=colour, stroke_width=stroke_width, start=point, end=point, **style
        )
    if tool in REDACTION_TOOLS:
        extra = {} if blur_strength is None else {"strength": blur_strength}
        return REDACTION_TOOLS[tool](
            colour=colour, stroke_width=stroke_width, start=point, end=point, **extra
        )
    return None


def extend_stroke(shape: Shape, point: QPointF) -> None:
    """Grow an in-progress `shape` to `point`.

    Freehand strokes append a point; every other shape moves its `end`.
    Both classes share those field names, so this one split covers all of
    them.
    """
    if isinstance(shape, (shapes_module.Pen, shapes_module.Highlighter)):
        shape.points.append(point)
    else:
        shape.end = point


def snap_to_text(
    shape: Shape, image: QImage, scale_x: float = 1.0, scale_y: float = 1.0
) -> Shape:
    """`shape` fitted to the lines of text it swept in `image`, when it is a
    highlighter that swept any; otherwise `shape` itself.

    Shared by the overlay and the review window for the reason the tool
    tables above are: one mark model, two places it is drawn.

    Coordinates: `shape` is in its caller's space, and `scale_x`/`scale_y`
    are `image`'s pixels per unit of that space along each axis -- the
    frozen frame's pixels per logical pixel on the overlay, above 1 on a
    scaled display, and exactly 1 in the review window, whose marks are
    already image pixels. `textsnap` works wholly in `image`'s pixels, and
    the bands come back here converted into `shape`'s space.
    """
    if not isinstance(shape, shapes_module.Highlighter) or image.isNull():
        return shape
    if scale_x <= 0 or scale_y <= 0:
        return shape
    in_pixels = [QPointF(point.x() * scale_x, point.y() * scale_y) for point in shape.points]
    # The width the sweep was painted at, which is how far it reached.
    width = shape.stroke_width * tokens.Metric.HIGHLIGHT_MULT * (scale_x + scale_y) / 2
    bands = textsnap.text_bands(image, in_pixels, width)
    if not bands:
        return shape
    return replace(shape, bands=[
        QRectF(band.x() / scale_x, band.y() / scale_y, band.width() / scale_x, band.height() / scale_y)
        for band in bands
    ])


class LabelLineEdit(QLineEdit):
    """The text tool's own label editor -- a
    plain `QLineEdit` except for one thing: it accepts the Return/Enter key
    event it already consumed (SNX-76).

    Stock `QLineEdit.keyPressEvent` deliberately leaves Return/Enter
    unaccepted after emitting `returnPressed`/`editingFinished`, precisely
    so a dialog's default button can still fire from inside a text field.
    Neither host window has a default button, only the same key bound to
    "copy and dismiss" (`keyPressEvent`'s own Enter branch) -- and Qt
    propagates an unaccepted key event up the parent-widget chain, so the
    very keystroke that just committed this label as a mark (`_commit_text`,
    wired to `editingFinished`) would otherwise reach `OverlayWindow.
    keyPressEvent` a second time and fire that shortcut too, closing the
    overlay the user only meant to add one label to. `_shortcuts_suppressed`
    can't catch this second delivery: `_commit_text` already hid the field
    and dropped its focus by the time the event arrives there. Accepting the
    event here, once the base class is done with it, is what stops that
    second delivery from happening at all.
    """

    def keyPressEvent(self, event) -> None:
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            event.accept()


class TextLabelEditor(QObject):
    """The text tool's click-to-type label, for any widget that hosts marks.

    Extracted from `OverlayWindow` for the same reason the bar and the store
    were: the review window's Edit mode needs the identical gesture -- click,
    type, click elsewhere or press Enter to commit -- and a second
    implementation of a re-entrancy-guarded commit is exactly the drift the
    design forbids.

    `host` is the widget the field is placed on. `to_document` converts a
    host-widget point into whatever space marks are stored in: identity for
    the overlay, which keeps both in window coordinates, and a zoom-aware
    mapping for the review window, whose marks live in image coordinates.
    """

    def __init__(self, host, store: "MarkStore", to_document=None):
        # Parented to the host, and deliberately keeping no Python
        # reference back to it. `self._host = host` would close a reference
        # cycle through the widget's own __dict__, which defers its
        # collection to a GC pass rather than dropping it the moment the
        # last reference goes -- and a still-mapped overlay that outlives
        # the code that made it goes on receiving mouse events meant for
        # its successor. `parent()` is a C++ pointer and costs nothing.
        super().__init__(host)
        self._store = store
        self._to_document = to_document or (lambda point: point)
        self._field: LabelLineEdit | None = None
        self._point: QPointF | None = None
        self._colour = None
        self._stroke_width: float | None = None
        self._committing = False
        self._on_commit: Callable[[str], None] | None = None
        self._on_abandon: Callable[[], None] | None = None

    @property
    def field(self) -> "LabelLineEdit | None":
        """The live field, or None before the first label. Callers check it
        to decide whether a key belongs to a focused label.
        """
        return self._field

    def is_active(self) -> bool:
        return self._field is not None and self._field.isVisible()

    def begin(
        self,
        point: QPointF,
        colour,
        stroke_width: float,
        *,
        on_commit: "Callable[[str], None] | None" = None,
        on_abandon: "Callable[[], None] | None" = None,
        text: str = "",
    ) -> None:
        """Open a label at `point` (host coordinates), seeded with `text`
        and focused for immediate typing.

        `on_abandon`, when given, is told of an Escape in place of
        `on_commit`: words already on a mark are kept where words never
        committed are not.

        Any label already open commits first, against its *own* point and
        colour rather than this click's -- a click elsewhere never blurs the
        field, so nothing else would force the `editingFinished` the commit
        hangs off, and the previous label would be lost.

        `on_commit`, when given, replaces the default "add a `Text` mark"
        behaviour: `commit()` below calls it with whatever was typed --
        empty included -- instead of touching `self._store` itself.
        `Callout` reuses this (`OverlayWindow._start_callout_text_entry`,
        and `ImageCanvas`'s own twin in review.py) so that typing into a
        mark that already carries its own body and tail finishes that one
        mark, rather than committing a second, separate one the way a bare
        `Text` label would.
        """
        if self._field is not None:
            self.commit()
        self._point = self._to_document(point)
        self._colour = colour
        self._stroke_width = stroke_width
        self._on_commit = on_commit
        self._on_abandon = on_abandon
        field = self._ensure_field()
        # Inserted as if typed, never `setText`: that is not an edit, so the
        # field reports no end of editing when its window goes with it open
        # -- and Qt then hands the focus out of a field already deleted.
        field.clear()
        if text:
            field.insert(text)
            field.selectAll()
        field.move(point.toPoint())
        field.show()
        field.setFocus()

    def _ensure_field(self) -> "LabelLineEdit":
        if self._field is None:
            self._field = LabelLineEdit(self.parent())
            # Styled to match the chip it becomes. Unstyled, a QLineEdit
            # paints its palette's opaque base -- a black rectangle sitting
            # over the screenshot, which is what it looked like: a bug, not
            # a text field. The tokens here are the same ones `shapes.Text`
            # paints its committed chip with, so typing looks like what you
            # get.
            from . import design as _design

            background = _design.color("TEXT_LABEL_BG")
            ring = _design.color("TEXT_LABEL_RING")
            metric = _design.tokens.Metric
            self._field.setStyleSheet(
                "QLineEdit {"
                f" background: rgba({background.red()}, {background.green()},"
                f" {background.blue()}, {background.alphaF():.2f});"
                f" border: {metric.TEXT_LABEL_RING_W}px solid"
                f" rgba({ring.red()}, {ring.green()}, {ring.blue()},"
                f" {ring.alphaF():.2f});"
                f" border-radius: {metric.TEXT_LABEL_RADIUS}px;"
                f" padding: {metric.TEXT_LABEL_PAD_V}px {metric.TEXT_LABEL_PAD_H}px;"
                f" color: {_design.color('TEXT_PRIMARY').name()};"
                " selection-background-color: rgba(255, 255, 255, 0.22); }"
            )
            # Grey hint text, not a seeded value -- `commit`'s own emptiness
            # guard is what makes a label nobody typed into cost nothing.
            self._field.setPlaceholderText("Label")
            self._field.hide()
            self._field.editingFinished.connect(self.commit)
        return self._field

    def commit(self) -> None:
        """Turn whatever was typed into a `Text` mark, or nothing if the
        field is empty -- or, with an `on_commit` from `begin`, hand the
        text to that instead, empty or not (see `begin`'s own docstring).
        """
        # A re-entrancy guard, not a signal disconnect: hide() below drops
        # focus and re-fires editingFinished synchronously.
        if self._committing or self._field is None:
            return
        # Nothing is open. `begin` commits whatever came before it, and a
        # label finished with Enter left its text in the hidden field, so
        # the next click added the same words a second time with no
        # position -- a mark that then raised on every repaint and every
        # copy.
        if self._point is None and self._on_commit is None:
            return
        self._committing = True
        try:
            text = self._field.text()
            self._field.clear()
            if self._on_commit is not None:
                self._on_commit(text)
            elif text:
                self._store.add(
                    shapes_module.Text(
                        colour=self._colour,
                        stroke_width=self._stroke_width,
                        point=self._point,
                        text=text,
                    )
                )
            self._field.hide()
            self._point = None
            self._on_commit = self._on_abandon = None
        finally:
            self._committing = False

    def abandon(self) -> None:
        """Escape's first stage while a label is focused: empty and hide the
        field so nothing typed is committed.

        An `on_commit` still hears about it, with no text: the mark it is
        for was drawn before the field opened, and only the words are being
        thrown away. It used to be left to hiding the field, which fires
        `editingFinished` when something had been typed and not when nothing
        had -- so Esc on an empty callout deleted the callout.

        State is cleared before hiding, so that firing finds nothing open.
        """
        if self._field is None:
            return
        on_commit, self._on_commit = self._on_commit, None
        on_abandon, self._on_abandon = self._on_abandon, None
        self._point = None
        self._field.clear()
        self._field.hide()
        if on_abandon is not None:
            on_abandon()
        elif on_commit is not None:
            on_commit("")
