"""A picture with marks on it: its coordinates and its input."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QMouseEvent, QPainter
from PyQt6.QtWidgets import QWidget

from .. import shapes
from ..design import tokens
from ..marks import MarkStore, ToolStyles, session_styles
from .drawing import Drawing
from .ink import Ink
from .labels import LabelEntry
from .selection import Selection


class InkCanvas(QWidget):
    """A picture, and the marks on it.

    A subclass says what the picture is (`document`), where it is shown
    (`document_rect`, `scale`) and what is painted around it
    (`paint_document`).
    """

    marksChanged = pyqtSignal()
    # Which mark is selected, or that none is: `selected` says.
    selectionChanged = pyqtSignal()
    # The eyedropper's: the colour of the pixel clicked, as "#rrggbb".
    colourPicked = pyqtSignal(str)

    # Screen pixels of aim the eraser and a click on a mark forgive,
    # converted to document pixels against the live zoom.
    _AIM_SLACK_PX = 7.0

    def __init__(
        self,
        store: MarkStore,
        parent: QWidget | None = None,
        *,
        styles: ToolStyles | None = None,
    ):
        super().__init__(parent)
        self._annotating = False
        self._tool: str | None = None
        # What each tool draws with: the overlay's own per-tool style, for
        # the session, unless a caller hands in another.
        self.styles = styles if styles is not None else session_styles
        self.selection = Selection(self)
        self.labels = LabelEntry(self)
        self.drawing = Drawing(self)
        self.ink = Ink(self)
        self.adopt(store)
        self.setMouseTracking(True)

    def adopt(self, store: MarkStore) -> None:
        self.store = store
        self.labels.adopt(store)
        store.changed.connect(self._on_store_changed)

    def drop_document(self) -> None:
        """Let go of everything kept about the picture now on screen: the
        composited cache, and any drag or label it had in progress."""
        self.drawing.drop_stroke()
        self.selection.select(None)
        self.labels.drop()
        self.drawing.stop_erasing()
        self.ink.drop()

    # -- what a subclass says ---------------------------------------------

    def document(self) -> QImage:
        raise NotImplementedError

    def document_rect(self) -> QRectF:
        raise NotImplementedError

    def scale(self) -> float:
        """Document pixels -> widget pixels."""
        raise NotImplementedError

    def glass_backdrop(self) -> None:
        """None: the bar, the strip and the menus over this canvas keep the
        fill they were designed with, with no blur under it and no fallback
        (`snipux.glass`).

        What is behind them here is this canvas, not a frozen frame, and it
        does not hold still: a zoom, a stroke or the next frame changes it
        under the bar. A crop blurred once would be stale by the next of
        those, and one blurred for each is the live blur the handoff rules
        out. At the fit this window opens on, the bar sits on the workspace
        gradient, which a blur would leave as it is. The fallback's denser
        fill is for glass that should have had a blur of a busy desktop
        under it; the ground here is the window's own.
        """
        return None

    def showing(self, mark: shapes.Shape) -> bool:
        """Whether `mark` is in the picture now on screen."""
        return True

    # -- coordinates -----------------------------------------------------

    def to_image(self, point: QPointF) -> QPointF:
        """Widget point -> the document's own pixels.

        The design's rule, and the reason marks survive a zoom: scale by
        `image_width / displayed_width` rather than storing what the pointer
        happened to be over on screen.
        """
        rect = self.document_rect()
        scale = self.scale() or 1.0
        return QPointF((point.x() - rect.x()) / scale, (point.y() - rect.y()) / scale)

    def to_widget(self, point: QPointF) -> QPointF:
        """Document point -> widget coordinates: `to_image`'s own inverse."""
        rect = self.document_rect()
        scale = self.scale() or 1.0
        return QPointF(rect.x() + point.x() * scale, rect.y() + point.y() * scale)

    def from_screen(self, pixels: float) -> float:
        """A length on screen, in the document's pixels at the live zoom."""
        return pixels / (self.scale() or 1.0)

    @property
    def aim_slack(self) -> float:
        """A mark's hit tolerance is fixed in document pixels, so at anything
        under 100% zoom it shrinks on screen to almost nothing; this is the
        screen-pixel allowance on top of it."""
        return self.from_screen(self._AIM_SLACK_PX)

    # -- drawing ---------------------------------------------------------

    def is_annotating(self) -> bool:
        return self._annotating

    def set_annotating(self, annotating: bool) -> None:
        if not annotating:
            self.labels.commit()
            self.selection.select(None)
        self._annotating = annotating
        self.set_tool_cursor()
        self.update()

    def set_tool(self, tool: str | None) -> None:
        self._tool = tool
        if not self.is_selecting():
            self.selection.select(None)
        self.set_tool_cursor()

    def is_selecting(self) -> bool:
        return self._tool in (None, tokens.SELECT_TOOL)

    def set_tool_cursor(self) -> None:
        self.setCursor(
            Qt.CursorShape.CrossCursor
            if self._annotating and not self.is_selecting()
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
        self.labels.commit()
        return shapes.render(
            self.document(), [mark for mark in self.store.marks if self.showing(mark)]
        )

    # -- input -----------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # A press while a drag is still open means that drag's release never
        # arrived. It ends here, as it stands, before this press starts
        # anything.
        self.end_drag()
        if not self._annotating or event.button() != Qt.MouseButton.LeftButton:
            return
        if self.is_selecting():
            self.labels.commit()
            self.selection.grab(self.to_image(event.position()))
            return
        self.drawing.press(self._tool, event.position())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        position = self.to_image(event.position())
        if not event.buttons() & Qt.MouseButton.LeftButton:
            # Nothing is held, so a drag still open lost its release. Ending
            # it here stops ordinary movement stretching the mark.
            self.end_drag()
            if self.is_selecting() and self._annotating:
                self.setCursor(self.selection.cursor_at(position))
        elif self.selection.is_held():
            self.selection.drag_to(position)
        else:
            self.drawing.move(
                position, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.end_drag()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # Qt sends this in place of the second press.
        mark = self.selection.mark_at(self.to_image(event.position()))
        if (
            self._annotating
            and self.is_selecting()
            and isinstance(mark, (shapes.Text, shapes.Callout))
        ):
            self.selection.select(mark)
            self.labels.retype(mark)
            return
        self.mousePressEvent(event)

    def event(self, event) -> bool:
        # Focus leaving the window takes any release with it.
        if event.type() == QEvent.Type.WindowDeactivate:
            self.end_drag()
        return super().event(event)

    def end_drag(self) -> None:
        """End the eraser sweep, the mark being drawn or the one being moved,
        whichever is open.

        On a release, and on everything that means a release was lost -- a
        move with no button held, a new press, focus leaving the window --
        the same guards the overlay keeps. The mark is committed as it
        stands now, with the end its last move gave it, never as it was when
        its press began.
        """
        self.drawing.stop_erasing()
        self.selection.let_go()
        self.drawing.finish()

    # -- painting --------------------------------------------------------

    def paint_document(self, painter: QPainter) -> None:
        """The document and its ink, at `document_rect`. The caller owns the
        painter, and whatever is under and over this."""
        self.ink.paint(painter)
        self.selection.paint(painter)

    # -- selecting -------------------------------------------------------

    @property
    def selected(self) -> shapes.Shape | None:
        return self.selection.mark

    def _on_store_changed(self) -> None:
        self.selection.follow_store()
        self.update()
