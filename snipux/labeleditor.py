"""The text tool's click-to-type label, a widget over the mark store.

Not in `snipux.marks`: that is the model, and this drives a `QLineEdit`.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Callable

from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QLineEdit

from snipux import design, markedit
from snipux.i18n import tr
from snipux.marks import MarkStore, ToolStyle
from snipux.shapes import Callout, Text
from snipux.shapes.text import box_colours

# A callout's words are painted by the callout itself, so the field it is
# typed into shows nothing of its own -- see `TextLabelEditor.begin`.
_UNSEEN_STYLE = (
    "QLineEdit { background: transparent; border: none; color: transparent;"
    " selection-background-color: transparent; selection-color: transparent; }"
)


# What a QLineEdit keeps clear on each side of its text, inside any padding,
# and the room its caret needs past the last letter.
_FIELD_MARGIN = 2
_CARET_ROOM = 6


def _label_style(label: Text) -> str:
    """The field, styled to match the label it becomes. Unstyled, a QLineEdit
    paints its palette's opaque base -- a black rectangle sitting over the
    screenshot, which is what it looked like: a bug, not a text field.
    """
    metric = design.tokens.Metric
    background, ring = box_colours(label.colour)
    if not label.box:
        background.setAlpha(0)
    padding = metric.TEXT_LABEL_PAD_H - metric.TEXT_LABEL_RING_W - _FIELD_MARGIN
    return (
        "QLineEdit {"
        f" background: {_rgba(background)};"
        f" border: {metric.TEXT_LABEL_RING_W}px solid {_rgba(ring)};"
        f" border-radius: {metric.TEXT_LABEL_RADIUS}px;"
        f" padding: 0px {max(0, padding)}px;"
        f" color: {label.colour.name()};"
        " selection-background-color: rgba(128, 128, 128, 0.45); }"
    )


def _rgba(colour: QColor) -> str:
    return (
        f"rgba({colour.red()}, {colour.green()}, {colour.blue()}, {colour.alphaF():.2f})"
    )


def _blank(look: Text | None, point: QPointF, colour, stroke_width: float) -> Text:
    """A label with no words yet, set as `look` is."""
    ink = dict(colour=QColor(colour), stroke_width=stroke_width, point=point, text="")
    return replace(look, **ink) if look is not None else Text(**ink)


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

    # Asked about a key before the field sees it; True takes it.
    key_filter: "Callable[[QKeyEvent], bool] | None" = None

    def keyPressEvent(self, event) -> None:
        if self.key_filter is not None and self.key_filter(event):
            event.accept()
            return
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

    # A label opened, restyled or closed, or the field's words, caret or
    # selection moved: a callout being typed into is painted from them.
    changed = Signal()

    def __init__(self, host, store: MarkStore, to_document=None):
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
        # The label being typed, without its words. None with none open, and
        # for a callout, whose words are not a label of their own.
        self._draft: Text | None = None
        self._committing = False
        self._on_commit: Callable[[str], None] | None = None
        self._on_abandon: Callable[[], None] | None = None
        # Handed to the field: see `LabelLineEdit.key_filter`.
        self.key_filter: Callable[[QKeyEvent], bool] | None = None

    @property
    def field(self) -> "LabelLineEdit | None":
        """The live field, or None before the first label. Callers check it
        to decide whether a key belongs to a focused label.
        """
        return self._field

    def is_active(self) -> bool:
        return self._field is not None and self._field.isVisible()

    @property
    def draft(self) -> Text | None:
        """The label being typed, as it would be committed now."""
        if self._draft is None:
            return None
        return replace(self._draft, text=self._field.text())

    def restyle(self, style: ToolStyle) -> None:
        """Give the label being typed `style`."""
        if self._draft is None:
            return
        self._draft = markedit.styled(self._draft, style)
        self._dress()
        self.changed.emit()

    def begin(
        self,
        point: QPointF,
        colour,
        stroke_width: float,
        *,
        on_commit: "Callable[[str], None] | None" = None,
        on_abandon: "Callable[[], None] | None" = None,
        text: str = "",
        unseen: bool = False,
        look: Text | None = None,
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

        `on_commit`, when given, is handed whatever was typed -- empty
        included -- in place of adding a `Text` mark: a callout's words
        finish the one mark its drag began, not a second one.

        `unseen` is for a callout: the field takes the keys but shows
        nothing, and the host paints the callout from it (`paint_callout`),
        so the body wraps and grows round the words as they are typed.

        `look` is a label whose typeface, size and box this one takes.
        """
        if self._field is not None:
            self.commit()
        self._point = self._to_document(point)
        self._draft = None if unseen else _blank(look, self._point, colour, stroke_width)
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
        self._show_field(field, point, unseen)

    def _show_field(self, field: "LabelLineEdit", point: QPointF, unseen: bool) -> None:
        field.key_filter = self.key_filter
        # An unseen field must not take the clicks meant for the picture.
        field.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, unseen)
        if unseen:
            field.setStyleSheet(_UNSEEN_STYLE)
            field.resize(1, 1)
        else:
            self._dress()
        field.move(point.toPoint())
        field.show()
        field.setFocus()
        self.changed.emit()

    def _dress(self) -> None:
        self._field.setStyleSheet(_label_style(self._draft))
        self._field.setFont(self._draft._font())
        # The stylesheet is applied late, and would put its own font back.
        self._field.ensurePolished()
        self._field.setFont(self._draft._font())
        self._fit()

    def _fit(self) -> None:
        """As wide as the words, or as the hint with none, and as tall as the
        label they become."""
        if self._draft is None:
            return
        metrics = QFontMetricsF(self._draft._font())
        metric = design.tokens.Metric
        words = self._field.text() or self._field.placeholderText()
        self._field.resize(
            math.ceil(metrics.horizontalAdvance(words))
            + 2 * metric.TEXT_LABEL_PAD_H + _CARET_ROOM,
            math.ceil(metrics.height()) + 2 * metric.TEXT_LABEL_PAD_V,
        )

    def _ensure_field(self) -> "LabelLineEdit":
        if self._field is None:
            self._field = LabelLineEdit(self.parent())
            # Grey hint text, not a seeded value -- `commit`'s own emptiness
            # guard is what makes a label nobody typed into cost nothing.
            self._field.setPlaceholderText(tr("Label"))
            self._field.hide()
            self._field.editingFinished.connect(self.commit)
            self._field.textChanged.connect(self._fit)
            self._field.textChanged.connect(self.changed)
            self._field.cursorPositionChanged.connect(self.changed)
            self._field.selectionChanged.connect(self.changed)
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
            label = self.draft
            self._field.clear()
            if self._on_commit is not None:
                self._on_commit(text)
            elif text:
                self._store.add(label)
            self._field.hide()
            self._point = self._draft = None
            self._on_commit = self._on_abandon = None
        finally:
            self._committing = False
        self.changed.emit()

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
        self._point = self._draft = None
        self._field.clear()
        self._field.hide()
        if on_abandon is not None:
            on_abandon()
        elif on_commit is not None:
            on_commit("")
        self.changed.emit()

    def paint_callout(self, painter: QPainter, shape: Callout) -> None:
        """`shape` with the words typed so far, the selection and the caret,
        in `shape`'s own space -- whatever `painter` is set up to draw in.
        """
        field = self._field
        live = replace(shape, text=field.text() if field is not None else "")
        live.draw(painter)
        if not self.is_active():
            return
        if field.hasSelectedText():
            for rect in live.selection_rects(field.selectionStart(), field.selectionEnd()):
                painter.fillRect(rect, QColor(255, 255, 255, 56))
        pen = QPen(live.colour)
        # Cosmetic: a caret at the screen's width at any zoom.
        pen.setCosmetic(True)
        pen.setWidthF(2.0)
        painter.setPen(pen)
        painter.drawLine(live.caret_line(field.cursorPosition()))
