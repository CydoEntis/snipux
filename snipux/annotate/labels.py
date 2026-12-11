"""Typing on a canvas: a new label, a callout's words, or a mark's again."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter

from .. import shapes
from ..labeleditor import TextLabelEditor
from ..marks import MarkStore, ToolStyle

if TYPE_CHECKING:
    from .canvas import InkCanvas


class LabelEntry:
    def __init__(self, canvas: InkCanvas):
        self._canvas = canvas
        self.editor: TextLabelEditor | None = None
        # A callout drawn and not yet committed: its text is being typed.
        self.pending_callout: shapes.Callout | None = None
        # A label or callout whose words are being typed again.
        self.retyped: shapes.Shape | None = None

    def adopt(self, store: MarkStore) -> None:
        """Type into `store` from here on."""
        if self.editor is not None:
            self.editor.setParent(None)
            self.editor.deleteLater()
        # The same label editor the overlay uses. `to_document` is the only
        # difference: the field is placed at the widget point clicked, but
        # the mark it commits is stored in the document's pixels, like every
        # other mark here.
        self.editor = TextLabelEditor(
            self._canvas, store, to_document=self._canvas.to_image
        )
        self.editor.changed.connect(self._canvas.update)

    def is_active(self) -> bool:
        return self.editor.is_active()

    def commit(self) -> None:
        """A label still open is on screen and belongs in what is written."""
        self.editor.commit()

    def abandon(self) -> None:
        """Escape's first stage while a label is focused."""
        self.editor.abandon()

    def drop(self) -> None:
        self.pending_callout = None
        self.editor.abandon()

    # -- a new one -------------------------------------------------------

    def begin(self, at: QPointF, style: ToolStyle) -> None:
        """A label at `at`, in the canvas's own coordinates: the editor
        converts them for the mark itself."""
        self.editor.begin(
            at, QColor(style.colour), style.size,
            look=self._canvas.styles.label_look(style),
        )

    def begin_callout(self, shape: shapes.Callout) -> None:
        """As on the overlay: type into the just-dragged callout's body, and
        add the mark, once, when words are committed, so that body, tail and
        text are one step of undo.
        """
        self.editor.begin(
            self._canvas.to_widget(shape.text_rect().topLeft()),
            shape.colour,
            shape.stroke_width,
            on_commit=self._commit_callout,
            unseen=True,
        )
        # After `begin`, which commits whatever label was open before it.
        self.pending_callout = shape
        self._canvas.update()

    def _commit_callout(self, text: str) -> None:
        shape, self.pending_callout = self.pending_callout, None
        self._canvas.update()
        # Nothing typed adds nothing, as with a Text label.
        if shape is None or not text:
            return
        self._canvas.store.add(replace(shape, text=text))
        self._canvas.marksChanged.emit()

    # -- one there already -------------------------------------------------

    def typed_callout(self) -> shapes.Callout | None:
        """The callout whose words are being typed, new or not: the editor
        paints it, from the field."""
        if isinstance(self.retyped, shapes.Callout):
            return self.retyped
        return self.pending_callout

    def paint_typed(self, painter: QPainter) -> None:
        """The callout being typed into, if one is, in document space."""
        callout = self.typed_callout()
        if callout is not None:
            self.editor.paint_callout(painter, callout)

    def retype(self, mark: shapes.Text | shapes.Callout) -> None:
        is_text = isinstance(mark, shapes.Text)
        corner = mark.point if is_text else mark.text_rect().topLeft()
        self.editor.begin(
            self._canvas.to_widget(corner),
            mark.colour,
            mark.stroke_width,
            on_commit=self._on_retyped,
            on_abandon=self._stop_retyping,
            text=mark.text,
            unseen=not is_text,
        )
        # After `begin`, which commits whatever label was open before it.
        self.retyped = mark
        self._canvas.update()

    def _stop_retyping(self) -> None:
        self.retyped = None
        self._canvas.update()

    def _on_retyped(self, text: str) -> None:
        mark, self.retyped = self.retyped, None
        self._canvas.update()
        if mark is None or self._canvas.store.index_of(mark) < 0 or text == mark.text:
            return
        selection = self._canvas.selection
        selection.select(mark)
        if not text:
            selection.delete()
        else:
            selection.replace(replace(mark, text=text))
