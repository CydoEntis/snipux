"""Marking up a document in a window: what the image editor and the recording
player share.

Two halves. `InkCanvas` is a widget showing one picture -- a screenshot, or
whichever frame of a recording is on screen -- with a `MarkStore` drawn on
it. `AnnotationTools` is the window around it: the overlay's own floating bar
over that canvas, and everything that opens off the bar. Neither knows what
the document is, which is what keeps a tool behaving the same on a
screenshot and on a recording.

Marks are in the document's own pixels, never the widget's, so a zoom or a
resize moves ink and picture together.
"""

from __future__ import annotations

import math
from dataclasses import replace

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from . import markedit, output, setup_desktop, shapes
from .design import tokens
from .labeleditor import TextLabelEditor
from .marks import (
    MarkStore,
    ToolStyles,
    begin_stroke,
    extend_stroke,
    session_styles,
    snap_to_text,
)
from .overlaychrome import Toast
from .popovers import FamilyMenu, StylePopover
from .toolbar import FloatingBar, ToolHintStrip


class InkCanvas(QWidget):
    """A picture, and the marks on it.

    A subclass says what the picture is (`_document`), where it is shown
    (`document_rect`, `_scale`) and what is painted around it
    (`paint_document`).
    """

    marksChanged = pyqtSignal()
    # Which mark is selected, or that none is: `selected` says.
    selectionChanged = pyqtSignal()
    # The eyedropper's: the colour of the pixel clicked, as "#rrggbb".
    colourPicked = pyqtSignal(str)

    # Screen pixels of aim the eraser forgives, converted to document
    # pixels against the live zoom.
    _ERASER_SLACK_PX = 7.0
    # The same for a handle, and how far a press has to move to be a drag.
    _HANDLE_REACH_PX = 9.0
    _DRAG_PX = 3.0
    _HANDLE_PX = 8.0

    def __init__(
        self,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
    ):
        super().__init__(parent)
        self._annotating = False
        self._composite_key: tuple | None = None
        self._composite: QImage | None = None
        # What each tool draws with: the overlay's own per-tool style, for
        # the session, unless a caller hands in another.
        self._styles = styles if styles is not None else session_styles
        self._tool: str | None = None
        self._in_progress: shapes.Shape | None = None
        # True for the duration of an eraser press, so a drag rubs out
        # everything it passes over rather than only what it started on.
        self._erasing = False
        # A callout drawn and not yet committed: its text is being typed.
        self._pending_callout: shapes.Callout | None = None
        # The selected mark, and where it was in the store: an undo puts
        # another object in its place.
        self._selected: shapes.Shape | None = None
        self._selected_at = -1
        # A drag of it: what it is dragged by ("" for the whole mark), from
        # where in the document, and the mark as it would be now.
        self._grip: tuple[str, QPointF] | None = None
        self._dragged: shapes.Shape | None = None
        # A label or callout whose words are being typed again.
        self._retyped: shapes.Shape | None = None
        self._adopt(store)
        self.setMouseTracking(True)

    def _adopt(self, store: MarkStore) -> None:
        self._store = store
        # The same label editor the overlay uses. `to_document` is the only
        # difference: the field is placed at the widget point clicked, but
        # the mark it commits is stored in the document's pixels, like every
        # other mark here.
        self._text_editor = TextLabelEditor(self, store, to_document=self.to_image)
        store.changed.connect(self._on_store_changed)

    def _drop_document(self) -> None:
        """Let go of everything kept about the picture now on screen: the
        composited cache, and any drag or label it had in progress."""
        self._in_progress = None
        self._select(None)
        # First: abandoning the label commits the callout it is for.
        self._pending_callout = None
        self._erasing = False
        self._text_editor.abandon()
        self._composite_key = self._composite = None

    # -- what a subclass says ---------------------------------------------

    def _document(self) -> QImage:
        raise NotImplementedError

    def document_rect(self) -> QRectF:
        raise NotImplementedError

    def _scale(self) -> float:
        """Document pixels -> widget pixels."""
        raise NotImplementedError

    def glass_backdrop(self) -> None:
        """None: the bar, the strip and the menus over this canvas keep the
        fill they were designed with, with no blur under it and no fallback
        (`snipux.glass`).

        What is behind them here is this canvas, not a frozen frame, and it
        does not hold still: a zoom, a stroke or the next frame changes it under the bar. A
        crop blurred once would be stale by the next of those, and one
        blurred for each is the live blur the handoff rules out. At the fit
        this window opens on, the bar sits on the workspace gradient, which
        a blur would leave as it is. The fallback's denser fill is for glass
        that should have had a blur of a busy desktop under it; the ground
        here is the window's own.
        """
        return None

    def _showing(self, mark: shapes.Shape) -> bool:
        """Whether `mark` is in the picture now on screen."""
        return True

    def _shown_marks(self) -> list[shapes.Shape]:
        """The marks to paint, bottom first, as they are at this moment of
        whatever is being done to one."""
        shown = []
        for mark in self._store.marks:
            if mark is self._selected and self._dragged is not None:
                mark = self._dragged
            if mark is self._retyped:
                # Its words are in the field over it.
                if isinstance(mark, shapes.Text):
                    continue
                mark = replace(mark, text="")
            if self._showing(mark):
                shown.append(mark)
        return shown

    # -- coordinates -----------------------------------------------------

    def to_image(self, point: QPointF) -> QPointF:
        """Widget point -> the document's own pixels.

        The design's rule, and the reason marks survive a zoom: scale by
        `image_width / displayed_width` rather than storing what the pointer
        happened to be over on screen.
        """
        rect = self.document_rect()
        scale = self._scale() or 1.0
        return QPointF((point.x() - rect.x()) / scale, (point.y() - rect.y()) / scale)

    def _to_widget(self, point: QPointF) -> QPointF:
        """Image point -> widget coordinates -- `to_image`'s own inverse,
        for the one caller (`_start_callout_text_entry`) that has to place
        a widget (the text editor's field) at a mark's own image-space
        point rather than read a click.
        """
        rect = self.document_rect()
        scale = self._scale() or 1.0
        return QPointF(rect.x() + point.x() * scale, rect.y() + point.y() * scale)

    # -- drawing ---------------------------------------------------------

    def is_annotating(self) -> bool:
        return self._annotating

    def abandon_text(self) -> None:
        """Escape's first stage while a label is focused."""
        self._text_editor.abandon()

    def commit_text(self) -> None:
        """A label still open is on screen and belongs in what is written."""
        self._text_editor.commit()

    def has_active_label(self) -> bool:
        return self._text_editor.is_active()

    def set_annotating(self, annotating: bool) -> None:
        if not annotating:
            self._text_editor.commit()
            self._select(None)
        self._annotating = annotating
        self._set_tool_cursor()
        self.update()

    def set_tool(self, tool: str | None) -> None:
        self._tool = tool
        if not self._selecting():
            self._select(None)
        self._set_tool_cursor()

    def _set_tool_cursor(self) -> None:
        self.setCursor(
            Qt.CursorShape.CrossCursor
            if self._annotating and not self._selecting()
            else Qt.CursorShape.ArrowCursor
        )

    def rendered_image(self) -> QImage:
        """The image with every mark flattened onto it.

        Marks are already in image coordinates, so unlike the overlay's own
        export there is no translation step -- which is most of why the
        design puts them in this space.
        """
        # A label still open is on screen and belongs in the picture: the
        # bar's Copy takes no focus, so nothing else would have ended it.
        self.commit_text()
        return shapes.render(
            self._document(), [mark for mark in self._store.marks if self._showing(mark)]
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # A press while a drag is still open means that drag's release never
        # arrived. It ends here, as it stands, before this press starts
        # anything.
        self.end_drag()
        if not self._annotating or event.button() != Qt.MouseButton.LeftButton:
            return
        position = self.to_image(event.position())
        if self._selecting():
            self._text_editor.commit()
            self._grab(position)
            return
        style = self._styles.of(self._tool)
        if self._tool == "eraser":
            # Armed for the whole press, so the eraser can be swept over a
            # group of marks instead of aimed at each one -- see
            # `mouseMoveEvent`. Rubbing something out is a sweep everywhere
            # else it exists.
            self._erasing = True
            self._erase_at(position)
            return
        if self._tool == "eyedropper":
            self._pick_at(position)
            return
        if self._tool == "text":
            # Placed where the click landed, in widget coordinates -- the
            # editor converts to image coordinates for the mark itself.
            self._text_editor.begin(event.position(), QColor(style.colour), style.size)
            return
        # Any other tool ends a label still being typed, rather than
        # abandoning it: a click elsewhere never blurs the field, so nothing
        # else would force the commit.
        self._text_editor.commit()
        if self._tool == "step":
            # Click only, no drag -- the same rule the overlay applies.
            self._store.add(
                shapes.StepMarker(
                    colour=QColor(style.colour),
                    stroke_width=style.size,
                    point=position,
                    number=shapes.next_step_number(list(self._store.marks)),
                )
            )
            self.marksChanged.emit()
            return
        self._in_progress = begin_stroke(
            self._tool,
            position,
            colour=QColor(style.colour),
            stroke_width=style.size,
            blur_strength=style.strength,
            fill=style.fill,
            dash=style.dash,
        )
        self.update()

    def _pick_at(self, position: QPointF) -> None:
        """The document's own pixel, as on the overlay: never the ink."""
        document = self._document()
        # Floored: a press just off the left edge is not its first column.
        pixel = QPoint(math.floor(position.x()), math.floor(position.y()))
        if document.rect().contains(pixel):
            self.colourPicked.emit(document.pixelColor(pixel).name())

    def _erase_at(self, position: QPointF) -> None:
        """Remove whatever is under `position`, with slack for aim.

        A mark's hit tolerance is fixed in image units, so at anything under
        100% zoom it shrinks on screen to almost nothing; the slack is the
        screen-pixel allowance converted back through the live scale.
        """
        scale = self._scale() or 1.0
        if self._store.erase(
            position, slack=self._ERASER_SLACK_PX / scale, among=self._showing
        ):
            self.marksChanged.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not event.buttons() & Qt.MouseButton.LeftButton:
            # Nothing is held, so a drag still open lost its release. Ending
            # it here stops ordinary movement stretching the mark.
            self.end_drag()
            if self._selecting() and self._annotating:
                self._point_at(self.to_image(event.position()))
            return
        if self._grip is not None:
            self._drag_to(self.to_image(event.position()))
            return
        if self._erasing:
            self._erase_at(self.to_image(event.position()))
            return
        if self._in_progress is None:
            return
        extend_stroke(self._in_progress, self.to_image(event.position()))
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.end_drag()

    def event(self, event) -> bool:
        # Focus leaving the window takes any release with it.
        if event.type() == QEvent.Type.WindowDeactivate:
            self.end_drag()
        return super().event(event)

    def end_drag(self) -> None:
        """End the eraser sweep or the mark being drawn, whichever is open.

        On a release, and on everything that means a release was lost -- a
        move with no button held, a new press, focus leaving the window --
        the same guards the overlay keeps. The mark is committed as it
        stands now, with the end its last move gave it, never as it was when
        its press began.
        """
        self._erasing = False
        self._let_go()
        shape, self._in_progress = self._in_progress, None
        if shape is None:
            return
        # `finalize_mark` is the overlay's own commit rule -- a stroke too
        # small to be deliberate is dropped rather than committed.
        finished = shapes.finalize_mark(shape)
        if isinstance(finished, shapes.Highlighter) and self._styles.of("highlighter").snap == "text":
            # Marks here are already in the image's pixels: nothing to scale.
            finished = snap_to_text(finished, self._document())
        if isinstance(finished, shapes.Callout):
            # Not added yet -- see `_start_callout_text_entry` and
            # `shapes.Callout`'s own docstring for why body/tail/text
            # become one mark only once its text editor commits.
            self._start_callout_text_entry(finished)
        elif finished is not None:
            self._store.add(finished)
            self.marksChanged.emit()
        self.update()

    def _start_callout_text_entry(self, shape: shapes.Callout) -> None:
        """The overlay's own `_start_callout_text_entry`, mirrored here for
        Annotate mode: open the label editor over the just-dragged
        `Callout`'s body (mapped back to widget coordinates -- marks here
        are in image space, the field is not), and add the mark, once,
        when it commits.
        """
        self._text_editor.begin(
            self._to_widget(shape.body_rect().topLeft()),
            shape.colour,
            shape.stroke_width,
            on_commit=self._commit_callout,
        )
        # After `begin`, which commits whatever label was open before it.
        self._pending_callout = shape
        self.update()

    def _commit_callout(self, text: str) -> None:
        shape, self._pending_callout = self._pending_callout, None
        if shape is None:
            return
        self._store.add(replace(shape, text=text))
        self.marksChanged.emit()

    # -- painting --------------------------------------------------------

    def _composited(self) -> QImage:
        """The document with every mark up to the last obscuring one baked
        in, in the order the saved file has them: a blur covers the ink that
        was under it when it was drawn, and not what was drawn on it since.

        Cached against those marks and the document itself: a repaint
        triggered by anything else -- an in-progress stroke, a resize, a
        zoom -- must not redo the sampling every frame.
        """
        base = self._document()
        marks = self._shown_marks()
        marks = marks[: self._baked(marks)]
        if not marks:
            return base
        key = (base.cacheKey(), marks)
        if key != self._composite_key:
            self._composite_key, self._composite = key, shapes.render(base, marks)
        return self._composite

    @staticmethod
    def _baked(marks: list[shapes.Shape]) -> int:
        """How many of `marks`, from the first, `_composited` holds."""
        return max(
            (
                index for index, shape in enumerate(marks, 1)
                if isinstance(shape, shapes.ObscuringShape)
            ),
            default=0,
        )

    def paint_document(self, painter: QPainter) -> None:
        """The document and its ink, at `document_rect`. The caller owns the
        painter, and whatever is under and over this."""
        rect = self.document_rect()
        painter.drawImage(rect, self._composited())

        # What was drawn since the last obscuring mark is painted live,
        # through the same transform: Blur and Pixelate sample pixels that
        # are already there and raise from draw(), so they are in the base.
        painter.save()
        painter.translate(rect.topLeft())
        painter.scale(self._scale(), self._scale())
        marks = self._shown_marks()
        for shape in marks[self._baked(marks):]:
            shape.draw(painter)
        if self._pending_callout is not None:
            # Its body, under the field being typed into.
            self._pending_callout.draw(painter)
        if self._in_progress is not None:
            if isinstance(self._in_progress, shapes.ObscuringShape):
                # An in-progress obscuring mark cannot be previewed by
                # sampling on every mouse-move without stalling, so its
                # region is outlined until it commits -- better than the
                # nothing-at-all that read as the tool being broken.
                self._draw_pending_region(painter, self._in_progress)
            else:
                self._in_progress.draw(painter)
        painter.restore()
        self._paint_selection(painter)

    def _paint_selection(self, painter: QPainter) -> None:
        """The outline and handles, in the widget's pixels: the same size on
        screen at any zoom, and in no export."""
        mark = self._dragged if self._dragged is not None else self._selected
        if mark is None or mark is self._retyped:
            return
        box = markedit.bounds(mark)
        outline = QRectF(
            self._to_widget(box.topLeft()), self._to_widget(box.bottomRight())
        ).adjusted(-4, -4, 4, 4)
        painter.save()
        pen = QPen(QColor(tokens.Color.ACCENT))
        # Faint over a mark that is not in this frame, which is still the
        # one the buttons are for.
        if not self._showing(mark):
            pen.setStyle(Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        points = markedit.handles(mark)
        if set(points) != {"start", "end"}:
            painter.drawRect(outline)
        painter.setPen(QPen(QColor(tokens.Color.ACCENT_FG)))
        painter.setBrush(QColor(tokens.Color.ACCENT))
        half = self._HANDLE_PX / 2
        for point in points.values():
            at = self._to_widget(point)
            painter.drawEllipse(at, half, half)
        painter.restore()

    # -- selecting -------------------------------------------------------

    @property
    def selected(self) -> shapes.Shape | None:
        return self._selected

    def select(self, mark: shapes.Shape | None) -> None:
        self._select(mark)

    def _selecting(self) -> bool:
        return self._tool in (None, tokens.SELECT_TOOL)

    def _select(self, mark: shapes.Shape | None) -> None:
        self._grip = self._dragged = None
        if mark is not None:
            self._selected_at = self._store.index_of(mark)
        if mark is self._selected:
            self.update()
            return
        self._selected = mark
        self.update()
        self.selectionChanged.emit()

    def _on_store_changed(self) -> None:
        mark = self._selected
        if mark is not None:
            at = self._store.index_of(mark)
            if at >= 0:
                self._selected_at = at
            else:
                # Undone or redone into another of its own kind, or gone.
                then = self._store.marks[self._selected_at:self._selected_at + 1]
                same = then and type(then[0]) is type(mark)
                self._select(then[0] if same else None)
        self.update()

    def replace_selected(self, new: shapes.Shape, *, merging: str = "") -> None:
        """Put `new` in the selected mark's place, and leave it selected."""
        old, self._selected = self._selected, new
        self._store.replace(old, new, merging=merging)
        self._select(new)
        self.marksChanged.emit()
        # The same mark to the user, but not what it was to whoever shows
        # its style.
        self.selectionChanged.emit()

    def delete_selected(self) -> bool:
        mark = self._selected
        if mark is None:
            return False
        self._select(None)
        self._store.remove(mark)
        self.marksChanged.emit()
        return True

    def nudge_selected(self, by: QPointF) -> bool:
        if self._selected is None:
            return False
        self.replace_selected(markedit.moved(self._selected, by), merging="nudge")
        return True

    def restyle_selected(self, style) -> None:
        """Give the selected mark `style`, as its popover has it now."""
        old = self._selected
        was = markedit.style_of(old)
        new = markedit.styled(old, style)
        if isinstance(old, shapes.Highlighter) and style.snap != was.snap:
            new = replace(new, bands=[])
            if style.snap == "text":
                new = snap_to_text(new, self._document())
        if new == old:
            return
        # A slider's every step is not a step of its own to undo.
        slid = replace(was, size=style.size, strength=style.strength) == style
        self.replace_selected(new, merging="size" if slid else "")

    def _handle_at(self, position: QPointF) -> str | None:
        if self._selected is None or not self._showing(self._selected):
            return None
        reach = self._HANDLE_REACH_PX / (self._scale() or 1.0)
        near = {
            name: (point - position).manhattanLength()
            for name, point in markedit.handles(self._selected).items()
        }
        name = min(near, key=near.get, default=None)
        return name if name is not None and near[name] <= reach else None

    def _mark_at(self, position: QPointF) -> shapes.Shape | None:
        slack = self._ERASER_SLACK_PX / (self._scale() or 1.0)
        return self._store.mark_at(position, slack, among=self._showing)

    def _point_at(self, position: QPointF) -> None:
        """What a press here would take, as the pointer."""
        handle = self._handle_at(position)
        if handle is not None:
            self.setCursor(markedit.cursor(handle))
        elif self._mark_at(position) is not None:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def _grab(self, position: QPointF) -> None:
        handle = self._handle_at(position)
        if handle is None:
            self._select(self._mark_at(position))
        if self._selected is not None:
            self._grip = (handle or "", position)

    def _drag_to(self, position: QPointF) -> None:
        handle, pressed = self._grip
        by = position - pressed
        if self._dragged is None and by.manhattanLength() * self._scale() < self._DRAG_PX:
            return
        if handle:
            changed = markedit.resized(self._selected, handle, position)
        else:
            changed = markedit.moved(self._selected, by)
        # Never down to nothing: that is a mark nobody could find again.
        if shapes.finalize_mark(changed) is not None:
            self._dragged = changed
        self.update()

    def _let_go(self) -> None:
        self._grip, changed, self._dragged = None, self._dragged, None
        if changed is not None:
            self.replace_selected(changed)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # Qt sends this in place of the second press.
        mark = self._mark_at(self.to_image(event.position()))
        if (
            self._annotating
            and self._selecting()
            and isinstance(mark, (shapes.Text, shapes.Callout))
        ):
            self._select(mark)
            self._retype(mark)
            return
        self.mousePressEvent(event)

    def _retype(self, mark: shapes.Text | shapes.Callout) -> None:
        corner = mark.point if isinstance(mark, shapes.Text) else mark.body_rect().topLeft()
        self._text_editor.begin(
            self._to_widget(corner),
            mark.colour,
            mark.stroke_width,
            on_commit=self._on_retyped,
            on_abandon=self._stop_retyping,
            text=mark.text,
        )
        # After `begin`, which commits whatever label was open before it.
        self._retyped = mark
        self.update()

    def _stop_retyping(self) -> None:
        self._retyped = None
        self.update()

    def _on_retyped(self, text: str) -> None:
        mark, self._retyped = self._retyped, None
        self.update()
        if mark is None or self._store.index_of(mark) < 0 or text == mark.text:
            return
        self._select(mark)
        if isinstance(mark, shapes.Text) and not text:
            self.delete_selected()
        else:
            self.replace_selected(replace(mark, text=text))

    @staticmethod
    def _draw_pending_region(painter: QPainter, shape) -> None:
        rect = QRectF(shape.start, shape.end).normalized()
        pen = QPen(QColor(tokens.Color.ACCENT))
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)


class AnnotationTools:
    """The floating bar over a window's `InkCanvas`, for a `WinWindow`.

    Mixed in ahead of `WinWindow`, so that its `eventFilter` sees a press on
    the canvas first. The window makes `_store` and `_canvas`, has an
    `_annotate_button` in its footer, and calls `_build_tools`.
    """

    def _build_tools(self) -> None:
        self._styles = session_styles
        # This can be the first window a session opens (a file handed to
        # `snipux`), so it seeds from Settings too.
        self._styles.configure(*setup_desktop.load_style_defaults())
        # The selected mark's, kept apart: styling one mark is not a choice
        # about the next one drawn.
        self._mark_styles = ToolStyles()

        # Bound methods throughout, not lambdas: a lambda holding this
        # window, kept by a bar this window owns, is a cycle Python cannot
        # see into, and the window -- its pictures and all -- would never be
        # freed.
        self._bar = FloatingBar(self._canvas, capture_chip=False, trailing="done")
        self._bar.hide()
        self._bar.toolSelected.connect(self._on_tool_selected)
        self._bar.toolPicked.connect(self._on_tool_picked)
        self._bar.familyMenuRequested.connect(self._toggle_family_menu)
        self._bar.styleRequested.connect(self._toggle_style)
        self._bar.copyRequested.connect(self._copy_document)
        self._bar.saveRequested.connect(self._stop_annotating)
        # Hovering a control names it, in the strip and not in Qt's tooltip
        # (`FloatingBar.eventFilter`): the strip is already on screen and
        # already says exactly this.
        self._bar.toolHovered.connect(self._preview_tool)
        self._bar.controlHovered.connect(self._preview_control)
        self._bar.toolUnhovered.connect(self._sync_tool_hint)

        # The overlay's own style popover, over the same per-tool style.
        # The style dot opens it, and its keys work while editing whether
        # it is open or not.
        self._style_popover = StylePopover(self._styles, self._canvas)
        self._style_popover.hide()
        self._style_popover.styleChanged.connect(self._on_style_changed)
        self._style_popover.openChanged.connect(self._on_style_open_changed)

        # Names the active tool, and what it does, while the style popover is
        # closed, so there is never an active tool the user cannot identify.
        self._tool_hint = ToolHintStrip(self._canvas)
        self._tool_hint.hide()

        # The same toast the overlay uses: a word changed in the footer is
        # not where anyone is looking when they press a button up here.
        self._toast = Toast(self._canvas)
        self._toast.hide()

        self._canvas.selectionChanged.connect(self._follow_selection)
        self._canvas.colourPicked.connect(self._on_colour_picked)

        # The notched slots' menus, as the overlay has them.
        self._family_menus = {
            family: FamilyMenu(family, self._canvas) for family in tokens.FAMILIES
        }
        for menu in self._family_menus.values():
            menu.hide()
            menu.siblingPicked.connect(self._on_family_sibling_picked)
        # A press on the picture closes an open menu, and draws as well when
        # a tool is armed, as on the overlay. The canvas knows nothing of
        # the bar's menus, so the window watches its presses for it.
        self._canvas.installEventFilter(self)
        self._follow_store()

    def _follow_store(self) -> None:
        """Point the bar at `_store`, now or after it has been replaced."""
        for signal, slot in (
            (self._bar.undoRequested, self._store.undo),
            (self._bar.redoRequested, self._store.redo),
            (self._bar.clearRequested, self._store.clear),
        ):
            try:
                signal.disconnect()
            except TypeError:
                pass                # nothing connected yet
            signal.connect(slot)
        self._store.changed.connect(self._sync_undo_buttons)
        self._sync_undo_buttons()

    def _on_colour_picked(self, colour: str) -> None:
        output.copy_text_to_clipboard(colour)
        self._show_toast("eyedropper", f"Copied {colour}")

    # -- for the window to say --------------------------------------------

    def _copy_document(self) -> None:
        """The bar's Copy."""
        raise NotImplementedError

    def _tools_floor(self) -> float:
        """The lowest the bar and what is under it may reach, in the
        canvas's coordinates."""
        return self._canvas.height()

    # -- the bar -----------------------------------------------------------

    def _on_tool_selected(self, tool: str) -> None:
        self._canvas.set_tool(tool)
        for menu in self._family_menus.values():
            menu.hide()
        self._follow_tool_with_style(tool)
        self._sync_tool_hint()

    def _follow_tool_with_style(self, tool: str) -> None:
        """Point the style dot and the popover at `tool` -- the overlay's
        `_follow_tool_with_style`. An open popover follows a tool changed by
        key and closes for one with nothing to style.
        """
        self._style_popover.set_styles(self._styles, tool)
        self._bar.set_style_preview(self._styles.of(tool))
        self._bar.set_style_tool(None if tool == tokens.SELECT_TOOL else tool)
        if self._style_popover.isHidden():
            return
        if tokens.STYLE_SECTIONS.get(tool):
            self._place_style_popover()
        else:
            self._style_popover.hide()

    def _follow_selection(self) -> None:
        """Point the style dot and the popover at the selected mark, or back
        at the tool."""
        mark = self._canvas.selected
        if mark is None:
            self._follow_tool_with_style(self._bar.active_tool)
            return
        tool, style = markedit.tool_of(mark), markedit.style_of(mark)
        self._mark_styles.update(tool, **vars(style))
        self._style_popover.set_styles(self._mark_styles, tool)
        self._bar.set_style_preview(self._mark_styles.of(tool))
        self._bar.set_style_tool(tool)
        if not self._style_popover.isHidden() and not tokens.STYLE_SECTIONS.get(tool):
            self._style_popover.hide()

    def _style_tool(self) -> str | None:
        """What the style dot styles: the selected mark's tool, or the one
        in hand."""
        mark = self._canvas.selected
        return self._bar.active_tool if mark is None else markedit.tool_of(mark)

    def _on_style_changed(self, tool: str) -> None:
        if self._canvas.selected is not None:
            self._canvas.restyle_selected(self._mark_styles.of(tool))
            return
        if tool == self._bar.active_tool:
            self._bar.set_style_preview(self._styles.of(tool))

    def _on_style_open_changed(self, open_: bool) -> None:
        self._bar.set_style_open(open_)
        self._sync_tool_hint()

    def _toggle_family_menu(self, family: str) -> None:
        menu = self._family_menus[family]
        # Hidden, not visible: a window not yet on screen has no visible
        # children, and its menu would reopen on every toggle.
        if not menu.isHidden():
            menu.hide()
            return
        self._close_bar_menus()
        menu.set_current(self._bar.family_choice(family))
        menu.reposition(
            self._bar.slot_rect(family, self._canvas),
            self._bar.geometry(),
            QRectF(self._canvas.rect()),
        )
        menu.show()
        menu.raise_()

    def _on_family_sibling_picked(self, tool: str) -> None:
        self._close_bar_menus()
        self._bar.select_tool(tool)

    def _on_tool_picked(self, _tool: str) -> None:
        """A tool clicked on the bar closes whatever menu is open."""
        self._close_bar_menus()

    def _close_bar_menus(self) -> bool:
        """Close the family menus and the style popover, and say whether any
        of them was open.
        """
        was_open = not self._style_popover.isHidden() or any(
            not menu.isHidden() for menu in self._family_menus.values()
        )
        for menu in self._family_menus.values():
            menu.hide()
        self._style_popover.hide()
        return was_open

    def _toggle_style(self) -> None:
        """The style dot: open the popover for the active tool, or close it."""
        if not self._style_popover.isHidden():
            self._style_popover.hide()
            return
        tool = self._style_tool()
        if not self._canvas.is_annotating() or not tokens.STYLE_SECTIONS.get(tool):
            return
        self._close_bar_menus()
        self._place_style_popover()
        self._style_popover.show()
        self._style_popover.raise_()

    def _place_style_popover(self) -> None:
        self._style_popover.reposition(
            self._bar.style_dot_rect(self._canvas),
            self._bar.geometry(),
            QRectF(self._canvas.rect()),
        )

    def eventFilter(self, watched, event) -> bool:
        # The type first: the window's own chrome installs filters before
        # this window has a canvas to compare against.
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and watched is getattr(self, "_canvas", None)
            and self._close_bar_menus()
        ):
            self._canvas.end_drag()
            # With a tool armed the press is the next mark, and closing the
            # menu is incidental to it.
            return not (self._canvas.is_annotating() and self._bar.active_tool)
        return super().eventFilter(watched, event)

    def _preview_tool(self, tool: str) -> None:
        """Name the tool under the cursor, without arming it.

        Reverts to the active tool on leave, so hovering is purely a read of
        what a button would do. Not while the style popover is open, which
        the strip would land on.
        """
        if (
            not self._canvas.is_annotating()
            or tool not in tokens.TOOL_HINTS
            or not self._style_popover.isHidden()
        ):
            return
        self._tool_hint.set_tool(tool, hovered=True)
        self._tool_hint.show()
        self._tool_hint.raise_()
        self._place_strip(self._tool_hint)

    def _preview_control(self, text: str) -> None:
        """Say what the control under the cursor does, as for a tool."""
        if not self._canvas.is_annotating() or not text or not self._style_popover.isHidden():
            return
        self._tool_hint.set_description(text)
        self._tool_hint.show()
        self._tool_hint.raise_()
        self._place_strip(self._tool_hint)

    def _place_strip(self, widget) -> None:
        size = widget.sizeHint()
        bar = self._bar.geometry()
        top = bar.top() - tokens.Metric.TRAY_OFFSET_Y - size.height()
        widget.setGeometry(
            round(bar.center().x() - size.width() / 2), round(max(0, top)),
            size.width(), size.height(),
        )

    def _sync_tool_hint(self) -> None:
        """Name the active tool by the bar while editing, unless the style
        popover is open -- the overlay's `_sync_tool_hint`.
        """
        tool = self._bar.active_tool
        # Gated on whether we are editing, not on whether the widget is
        # mapped: `isVisible()` is false for a window that has not been
        # shown yet, which would leave the strip down in every test and on
        # the first paint of a window opened programmatically.
        if not (self._canvas.is_annotating() and tool and self._style_popover.isHidden()):
            self._tool_hint.hide()
            return
        # Told the tool each time, so it never names whichever it showed last.
        strip = self._tool_hint
        strip.set_tool(tool)
        size = strip.sizeHint()
        bar = self._bar.geometry()
        strip.setGeometry(
            round(bar.center().x() - size.width() / 2),
            bar.bottom() + tokens.Metric.TRAY_OFFSET_Y,
            size.width(),
            size.height(),
        )
        # Below the bar would fall off the canvas floor here -- the bar
        # already sits 18px from it -- so it goes above instead.
        if strip.geometry().bottom() > self._tools_floor():
            strip.move(strip.x(), bar.top() - tokens.Metric.TRAY_OFFSET_Y - size.height())
        strip.show()
        strip.raise_()

    def _show_toast(self, icon_name: str, text: str) -> None:
        """Confirm an action where the user is looking -- over the image,
        not in a footer line they have no reason to re-read.

        Placed clear of the floating bar rather than at the canvas floor.
        Both want bottom centre, so left to itself the toast landed
        underneath the bar and showed as a dark sliver poking out from it --
        unreadable, and easy to take for a rendering fault rather than a
        message. While editing it sits above the bar and whatever hangs off
        it; otherwise the floor is free and it uses it.
        """
        area = QRectF(self._canvas.rect())
        if self._bar.isVisible():
            highest = min(
                widget.geometry().top()
                for widget in (self._bar, self._style_popover, self._tool_hint)
                if widget.isVisible()
            )
            area.setBottom(highest - tokens.Metric.TRAY_OFFSET_Y)
        self._toast.show_message(icon_name, text, area)
        self._toast.raise_()

    def _sync_undo_buttons(self) -> None:
        """The bar builds Undo and Redo disabled and waits to be told. This
        window never told it, so both stayed grey however much was drawn,
        and Clear could not be taken back."""
        self._bar.set_undo_enabled(self._store.can_undo)
        self._bar.set_redo_enabled(self._store.can_redo)

    def _set_annotating(self, annotating: bool) -> None:
        self._canvas.set_annotating(annotating)
        self._bar.setVisible(annotating)
        self._annotate_button.setText("Done editing" if annotating else "Edit")
        if not annotating:
            self._close_bar_menus()
        elif self._bar.active_tool is None:
            self._bar.select_tool(tokens.SELECT_TOOL)
        self._place_overlays()
        self._sync_tool_hint()

    def _toggle_annotating(self) -> None:
        self._set_annotating(not self._canvas.is_annotating())

    def _stop_annotating(self) -> None:
        self._set_annotating(False)

    def _place_bar(self) -> None:
        if not self._bar.isVisible():
            return
        size = self._bar.sizeHint()
        self._bar.setGeometry(
            round((self._canvas.width() - size.width()) / 2),
            round(self._tools_floor())
            - tokens.WinMetric.REVIEW_BAR_BOTTOM
            - size.height(),
            size.width(),
            size.height(),
        )

    def _hide_menus(self) -> None:
        """A menu is anchored to where its slot was, and the bar is moving."""
        for menu in getattr(self, "_family_menus", {}).values():
            menu.hide()
        popover = getattr(self, "_style_popover", None)
        if popover is not None:
            popover.hide()

    # -- keys --------------------------------------------------------------

    def _handle_tool_key(self, event) -> bool:
        """Undo and redo, Escape's stages, and the bar's own keys: whether
        `event` was one of them.

        Escape abandons a label being typed, then closes a menu, then leaves
        edit mode -- the same staged retreat the overlay offers, so a
        half-typed label never costs the window.
        """
        typing = self._canvas.has_active_label()
        key, modifiers = event.key(), event.modifiers()
        # A label being typed keeps its own Ctrl+Z, which undoes typing.
        if not typing:
            control = Qt.KeyboardModifier.ControlModifier
            shift = Qt.KeyboardModifier.ShiftModifier
            if key == Qt.Key.Key_Z and modifiers == control | shift:
                self._store.redo()
                return True
            if key == Qt.Key.Key_Y and modifiers == control:
                self._store.redo()
                return True
            if key == Qt.Key.Key_Z and modifiers == control:
                self._store.undo()
                return True
        if key == Qt.Key.Key_Escape:
            if typing:
                self._canvas.abandon_text()
                return True
            # An open menu is what Esc closes first.
            if self._close_bar_menus():
                return True
            if self._canvas.selected is not None:
                self._canvas.select(None)
                return True
            if self._canvas.is_annotating():
                self._set_annotating(False)
                return True
            return False
        if not typing and self._handle_selection_key(key, modifiers):
            return True
        # A label being typed into keeps its own letters, and a letter held
        # with a modifier is somebody else's shortcut.
        return (
            self._canvas.is_annotating()
            and modifiers == Qt.KeyboardModifier.NoModifier
            and (self._bar.handle_tool_key(key) or self._style_popover.handle_key(key))
        )

    def _handle_selection_key(self, key: int, modifiers) -> bool:
        if self._canvas.selected is None:
            return False
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            return self._canvas.delete_selected()
        step = {
            Qt.Key.Key_Left: QPointF(-1, 0), Qt.Key.Key_Right: QPointF(1, 0),
            Qt.Key.Key_Up: QPointF(0, -1), Qt.Key.Key_Down: QPointF(0, 1),
        }.get(key)
        if step is None or modifiers & ~(
            Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
        ):
            return False
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            step *= 10
        return self._canvas.nudge_selected(step)
