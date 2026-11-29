"""Drawing on a document in a window, tool by tool."""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import output as output_module
from snipux import shapes
from snipux.design import tokens
from snipux.marks import MarkStore
from snipux.review import ReviewWindow
from snipux.review.canvas import ImageCanvas
from snipux.toolbar import FloatingBar


class TestEveryToolSurvivesAPaint:
    """The crash: Blur and Pixelate are `ObscuringShape`s, which sample
    already-rendered pixels through `apply()` and raise from `draw()`. The
    canvas called `draw()` on every mark, so reaching for the blur tool
    took the window down.
    """

    def _drawn(self, tool: str) -> ReviewWindow:
        from snipux.marks import MarkStore

        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        window._canvas.set_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        return window

    @pytest.mark.parametrize("tool", ["pen", "highlighter", "arrow", "rect", "step", "blur"])
    def test_drawing_then_painting_does_not_raise(self, tool):
        window = self._drawn(tool)

        window._canvas.grab()  # a full paintEvent over the committed mark

        assert len(window._store) == 1

    def test_an_obscuring_mark_is_baked_rather_than_drawn(self):
        # Painting it would raise; it has to go through the composite.
        window = self._drawn("blur")

        composite = window._canvas.ink.composited()

        assert composite is not window._canvas._image

    def test_the_composite_is_cached_between_paints(self):
        # Re-sampling every obscuring mark on every frame would stall.
        window = self._drawn("blur")
        first = window._canvas.ink.composited()

        assert window._canvas.ink.composited() is first

    def test_the_composite_is_recomputed_when_marks_change(self):
        window = self._drawn("blur")
        first = window._canvas.ink.composited()

        window._store.undo()

        assert window._canvas.ink.composited() is not first


class TestTextTool:
    """The text tool works here now: it drives the same `TextLabelEditor`
    the overlay does, with one difference -- the field is placed at the
    widget point clicked, but the mark it commits is stored in image
    coordinates like every other mark in this window.
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("text")
        return window

    def test_clicking_opens_a_label_and_commits_no_mark_yet(self):
        window = self._editing()

        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        assert window._canvas.labels.editor.field is not None
        assert len(window._store) == 0

    def test_typing_then_finishing_commits_a_text_mark(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        window._canvas.labels.editor.field.setText("hello")
        window._canvas.labels.editor.commit()

        assert len(window._store) == 1
        assert window._store.marks[0].text == "hello"

    def test_a_second_label_does_not_repeat_the_first(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("one")
        canvas.labels.editor.commit()

        canvas.mousePressEvent(_press(canvas, 520, 340))

        assert [mark.text for mark in window._store.marks] == ["one"]
        assert canvas.labels.editor.field.text() == ""

    def test_a_label_still_being_typed_is_in_the_picture(self):
        # The bar's Copy takes no focus, so nothing ended the edit and the
        # image was copied without the label.
        window = self._editing()
        canvas = window._canvas
        bare = canvas.rendered_image()
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("hello")

        image = canvas.rendered_image()

        assert [mark.text for mark in window._store.marks] == ["hello"]
        assert image != bare

    def test_the_mark_is_stored_in_image_coordinates(self):
        # The widget point clicked is not the image point stored -- if it
        # were, the label would export somewhere else entirely.
        window = self._editing()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("x")
        canvas.labels.editor.commit()

        expected = canvas.to_image(QPointF(500, 300))
        assert window._store.marks[0].point == expected

    def test_an_empty_label_commits_nothing(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 500, 300))

        window._canvas.labels.editor.commit()

        assert len(window._store) == 0

    def test_a_second_click_commits_the_first_label(self):
        # A click elsewhere never blurs the field, so nothing else would
        # force the commit and the first label would be lost.
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 250))
        canvas.labels.editor.field.setText("first")

        canvas.mousePressEvent(_press(canvas, 600, 350))

        assert len(window._store) == 1
        assert window._store.marks[0].text == "first"

    def test_switching_to_another_tool_commits_it_too(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 250))
        canvas.labels.editor.field.setText("kept")

        canvas.set_tool("pen")
        canvas.mousePressEvent(_press(canvas, 500, 300))

        assert any(getattr(m, "text", None) == "kept" for m in window._store.marks)

    def test_leaving_edit_mode_commits_it(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 400, 250))
        window._canvas.labels.editor.field.setText("saved on exit")

        window._set_annotating(False)

        assert len(window._store) == 1

    def test_abandon_drops_it_without_committing(self):
        window = self._editing()
        window._canvas.mousePressEvent(_press(window._canvas, 400, 250))
        window._canvas.labels.editor.field.setText("discarded")

        window._canvas.labels.abandon()

        assert len(window._store) == 0

    def test_the_text_mark_reaches_the_exported_image(self, tmp_path):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 500, 300))
        canvas.labels.editor.field.setText("exported")
        canvas.labels.editor.commit()

        target = window.save_as(tmp_path / "with-text.png")

        assert target.exists()
        assert any(getattr(m, "text", None) == "exported" for m in window._store.marks)


class TestCalloutInReviewWindow:
    """Callout's own click-then-type flow (see `shapes.Callout` and
    `ImageCanvas._start_callout_text_entry`), mirrored here from the
    overlay's identical behaviour -- the same `FloatingBar`/`MarkStore`
    this window shares with it, per the module docstring's "not a second
    editor."
    """

    def _editing(self) -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("callout")
        return window

    def test_the_drag_alone_commits_nothing_and_opens_the_editor(self):
        window = self._editing()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        assert len(window._store) == 0
        assert canvas.labels.editor.field is not None
        assert not canvas.labels.editor.field.isHidden()

    def test_typing_then_finishing_commits_one_callout_mark(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.editor.field.setText("hello")
        canvas.labels.editor.commit()

        assert len(window._store) == 1
        mark = window._store.marks[0]
        assert isinstance(mark, shapes.Callout)
        assert mark.text == "hello"

    def test_committing_with_nothing_typed_still_keeps_the_body_and_tail(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.editor.commit()

        assert len(window._store) == 1
        assert window._store.marks[0].text == ""

    def test_one_undo_removes_the_whole_mark(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        canvas.labels.editor.field.setText("hello")
        canvas.labels.editor.commit()
        assert len(window._store) == 1

        window._store.undo()

        assert len(window._store) == 0

    def test_drawing_then_painting_does_not_raise(self):
        # Same crash class TestEveryToolSurvivesAPaint guards against, for
        # both the pending (no mark yet) and the committed callout.
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.grab()  # while the field is open and nothing is committed yet

        canvas.labels.editor.field.setText("hi")
        canvas.labels.editor.commit()
        canvas.grab()  # and again once it is a real mark

        assert len(window._store) == 1

    def test_its_body_is_painted_while_its_text_is_typed(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        canvas.labels.editor.field.hide()  # it lies over the body

        pending = canvas.grab().toImage()
        canvas.labels.pending_callout = None

        assert canvas.grab().toImage() != pending

    def test_escape_with_nothing_typed_keeps_it(self):
        window = self._editing()
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))

        canvas.labels.abandon()

        assert [type(mark) for mark in window._store.marks] == [shapes.Callout]
        assert canvas.labels.pending_callout is None


class TestEraserReachesEveryMark:
    """It looked like the eraser only worked on freehand strokes. Two
    causes: a mark's hit tolerance is fixed in image units, so at anything
    under 100% zoom it shrank on screen to a couple of pixels; and a box's
    empty middle deliberately hit nothing at all.
    """

    def _store_with(self, shape):
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(shape)
        return store

    def _two_point(self, tool):
        from snipux.marks import begin_stroke, extend_stroke

        shape = begin_stroke(
            tool, QPointF(100, 100), colour=QColor("#e3ff4f"), stroke_width=6
        )
        extend_stroke(shape, QPointF(300, 250))
        return shapes.finalize_mark(shape)

    @pytest.mark.parametrize("tool", ["pen", "highlighter", "arrow", "rect",
                                      "ellipse", "line", "blur"])
    def test_clicking_a_mark_erases_it(self, tool):
        shape = self._two_point(tool)
        store = self._store_with(shape)
        centre = QPointF(200, 175)

        assert store.erase(centre) is not None, f"{tool} could not be erased"

    def test_a_box_is_erased_by_clicking_inside_it(self):
        # The empty middle used to hit nothing, which is most of why the
        # eraser read as broken.
        store = self._store_with(self._two_point("rect"))

        assert store.erase(QPointF(200, 175)) is not None

    def test_but_a_mark_inside_the_box_still_wins(self):
        # Outlines are tested first, all of them, so clicking near the mark
        # inside a box takes the mark rather than the box.
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(self._two_point("rect"))
        inner = shapes.StepMarker(
            colour=QColor("#fff"), stroke_width=6, point=QPointF(200, 175), number=1
        )
        store.add(inner)

        assert store.erase(QPointF(200, 175)) is inner

    def test_slack_forgives_a_near_miss_on_a_thin_outline(self):
        # What the review window passes, scaled against the live zoom.
        store = self._store_with(self._two_point("line"))
        near_miss = QPointF(200, 175 + 9)

        assert store.erase(near_miss, slack=0.0) is None
        store.undo() if store.can_undo else None
        store = self._store_with(self._two_point("line"))
        assert store.erase(near_miss, slack=12.0) is not None


class TestLabelsAreClickableAndNotBlackBoxes:
    """Two faults in one feature. `Text.draw` puts the chip's top-left at
    the anchor while `hit_test` centred a fixed box *on* it, so the label
    you could see was not the label you could click; and the live field had
    no stylesheet at all, so a QLineEdit painted its palette's opaque base
    -- a black rectangle over the screenshot.
    """

    def _label(self, text="asdasdas"):
        return shapes.Text(
            colour=QColor("#e3ff4f"), stroke_width=6,
            point=QPointF(100, 100), text=text,
        )

    def _store_with(self, shape):
        from snipux.marks import MarkStore

        store = MarkStore()
        store.add(shape)
        return store

    def test_the_hit_region_is_the_chip_that_is_drawn(self):
        label = self._label()

        assert label.hit_test(label.chip_rect().center())

    def test_clicking_the_far_end_of_a_label_erases_it(self):
        # The end furthest from the anchor is exactly what the old centred
        # box missed.
        label = self._label("a much longer label than before")
        store = self._store_with(label)
        far_end = QPointF(label.chip_rect().right() - 4, label.chip_rect().center().y())

        assert store.erase(far_end) is label

    def test_a_longer_label_has_a_wider_hit_region(self):
        assert (
            self._label("a much longer label").chip_rect().width()
            > self._label("x").chip_rect().width()
        )

    def test_the_live_field_is_styled_so_it_is_not_an_opaque_box(self):
        window = ReviewWindow(make_image())
        window.resize(1020, 700)
        window._set_annotating(True)

        window._canvas.labels.editor.begin(QPointF(200, 200), QColor("#e3ff4f"), 6)

        style = window._canvas.labels.editor.field.styleSheet()
        assert "background: rgba(" in style, "an unstyled QLineEdit paints an opaque box"
        assert "border-radius" in style


class TestEraserSweeps:
    """Rubbing something out is a sweep everywhere else it exists; making
    the user aim at each mark in turn was the odd one out.
    """

    def _editing(self):
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._canvas.resize(1020, 600)
        window._set_annotating(True)
        window._canvas.set_tool("eraser")
        return window

    def _pen_at(self, x, y):
        # Two points, not one: a single-point polyline has no path, so it
        # would hit-test as nothing and the test would pass for the wrong
        # reason.
        return shapes.Pen(
            colour=QColor("#fff"), stroke_width=8,
            points=[QPointF(x - 6, y), QPointF(x + 6, y)],
        )

    def test_a_drag_erases_everything_it_passes_over(self):
        window = self._editing()
        canvas = window._canvas
        for x in (100, 150, 200):
            window._store.add(self._pen_at(x, 200))
        assert len(window._store) == 3

        start = canvas.document_rect().topLeft()
        scale = canvas.scale()
        canvas.mousePressEvent(
            _press(canvas, start.x() + 100 * scale, start.y() + 200 * scale)
        )
        for x in (120, 150, 180, 200):
            canvas.mouseMoveEvent(
                _move(canvas, start.x() + x * scale, start.y() + 200 * scale)
            )
        canvas.mouseReleaseEvent(
            _release(canvas, start.x() + 200 * scale, start.y() + 200 * scale)
        )

        assert len(window._store) == 0, "a sweep should take all three"

    def test_the_sweep_stops_at_release(self):
        window = self._editing()
        canvas = window._canvas
        window._store.add(self._pen_at(100, 200))
        start = canvas.document_rect().topLeft()
        scale = canvas.scale()
        canvas.mousePressEvent(_press(canvas, start.x() + 400 * scale, start.y() + 50 * scale))
        canvas.mouseReleaseEvent(_release(canvas, start.x() + 400 * scale, start.y() + 50 * scale))

        # Moving after release must not keep erasing.
        canvas.mouseMoveEvent(_move(canvas, start.x() + 100 * scale, start.y() + 200 * scale))

        assert len(window._store) == 1


def _hover(widget, x, y):
    """A move with no button held -- what arrives after a release was lost."""
    return QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )


class TestADragEndsWithoutItsRelease:
    """The review canvas keeps the overlay's guards: a release that never
    arrives must not leave a mark stretching after the pointer.
    """

    def _dragging(self, tool: str = "rect") -> ReviewWindow:
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        window._canvas.resize(1020, 600)
        window._bar.select_tool(tool)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        return window

    def test_a_move_with_no_button_held_commits_the_mark(self):
        window = self._dragging()
        canvas = window._canvas

        canvas.mouseMoveEvent(_hover(canvas, 700, 500))

        assert canvas.drawing.stroke is None
        assert len(window._store) == 1
        # As the drag stood at its last move, not where the pointer went on to.
        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_later_movement_no_longer_stretches_it(self):
        window = self._dragging()
        canvas = window._canvas
        canvas.mouseMoveEvent(_hover(canvas, 700, 500))

        canvas.mouseMoveEvent(_move(canvas, 900, 580))

        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_a_new_press_commits_the_open_drag_first(self):
        window = self._dragging()
        canvas = window._canvas

        canvas.mousePressEvent(_press(canvas, 200, 150))

        assert len(window._store) == 1
        assert window._store.marks[0].end == canvas.to_image(QPointF(500, 380))

    def test_focus_leaving_the_window_commits_it(self):
        window = self._dragging()
        canvas = window._canvas

        QApplication.sendEvent(canvas, QEvent(QEvent.Type.WindowDeactivate))

        assert canvas.drawing.stroke is None
        assert len(window._store) == 1


class TestBlackoutExportsItsFill:
    def test_the_blacked_out_pixels_are_the_blackout_fill(self):
        window = ReviewWindow(make_image(600, 400))
        window.resize(1020, 700)
        window._set_annotating(True)
        canvas = window._canvas
        canvas.resize(1020, 600)
        window._bar.select_tool("blackout")

        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 380))
        canvas.mouseReleaseEvent(_release(canvas, 500, 380))
        inside = canvas.to_image(QPointF(450, 340)).toPoint()

        rendered = window._canvas.rendered_image()

        assert type(window._store.marks[0]) is shapes.Blackout
        assert rendered.pixelColor(inside) == QColor(tokens.BLACKOUT_FILL)


class TestTheHighlighterSnapsToTextHere:
    """The review window snaps a highlighter sweep the way the overlay does,
    against the snip itself -- its marks are already in the image's pixels."""

    @staticmethod
    def _text_image() -> QImage:
        image = QImage(600, 400, QImage.Format.Format_RGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        font = QFont()
        font.setPixelSize(18)
        painter.setFont(font)
        painter.setPen(QColor("#202020"))
        painter.drawText(QPointF(40, 200), "several words of text")
        painter.end()
        return image

    def test_a_sweep_over_text_commits_as_a_band_on_the_line(self):
        window = ReviewWindow(self._text_image())
        window.resize(1020, 700)
        window._set_annotating(True)
        canvas = window._canvas
        canvas.resize(1020, 600)
        window._bar.select_tool("highlighter")
        rect = canvas.document_rect()
        scale = rect.width() / 600

        def on_screen(x, y):
            return rect.x() + x * scale, rect.y() + y * scale

        canvas.mousePressEvent(_press(canvas, *on_screen(60, 197)))
        canvas.mouseMoveEvent(_move(canvas, *on_screen(110, 190)))
        canvas.mouseMoveEvent(_move(canvas, *on_screen(160, 196)))
        canvas.mouseReleaseEvent(_release(canvas, *on_screen(160, 196)))

        (mark,) = window._store.marks
        (band,) = mark.bands
        # Image pixels: the line of text sits at roughly y=186 to y=205.
        assert 178 <= band.top() <= 190 and 200 <= band.bottom() <= 212
        assert band.left() <= 42


class TestTwoSpotlightsPreviewAsTheySave:
    def test_each_hole_stays_clear_on_screen(self):
        image = make_image(300, 300)
        image.fill(QColor("#ffffff"))
        window = ReviewWindow(image)
        for start, end in (((20, 20), (120, 120)), ((180, 180), (280, 280))):
            window._store.add(
                shapes.Spotlight(
                    colour=QColor("#fff"),
                    stroke_width=4,
                    start=QPointF(*start),
                    end=QPointF(*end),
                )
            )

        shown = window._canvas.ink.composited()
        saved = window._canvas.rendered_image()

        for point in ((70, 70), (230, 230), (150, 150)):
            assert shown.pixelColor(*point) == saved.pixelColor(*point)
        assert shown.pixelColor(70, 70) == QColor("#ffffff")


class TestABlurPreviewsAsItSaves:
    def test_it_covers_the_ink_under_it_and_not_the_ink_over_it(self):
        image = make_image(300, 200)
        image.fill(QColor("#ffffff"))
        store = MarkStore()
        for kind, start, end in (
            (shapes.Blackout, (20, 20), (60, 60)),
            (shapes.Blur, (10, 10), (120, 120)),
            (shapes.Rectangle, (30, 80), (100, 110)),
        ):
            store.add(
                kind(colour=QColor("#ff0000"), stroke_width=4,
                     start=QPointF(*start), end=QPointF(*end))
            )
        canvas = ImageCanvas(image, store)
        canvas.resize(396, 296)                 # shown pixel for pixel

        shown = canvas.grab().toImage().scaled(396, 296)
        saved = canvas.rendered_image()

        left, top = canvas.document_rect().topLeft().toPoint().x(), canvas.document_rect().top()
        for x, y in ((40, 40), (20, 60), (65, 110), (200, 150)):
            got, want = shown.pixelColor(left + x, round(top) + y), saved.pixelColor(x, y)
            assert all(
                abs(a - b) < 12 for a, b in zip(got.getRgb(), want.getRgb())
            ), (x, y)


class TestTheEyedropper:
    def _window(self):
        image = make_image(300, 200)
        image.fill(QColor("#336699"))
        window = ReviewWindow(image)
        window.resize(900, 600)
        window._set_annotating(True)
        window._canvas.resize(900, 500)
        window._bar.select_tool("eyedropper")
        return window

    def test_a_click_copies_the_colour_under_it_and_draws_nothing(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", copied.append)
        window = self._window()
        centre = window._canvas.document_rect().center()

        window._canvas.mousePressEvent(_press(window._canvas, centre.x(), centre.y()))

        assert copied == ["#336699"]
        assert not window._store and not window.has_unsaved_work
        assert "#336699" in window._toast._text_label.text()

    def test_off_the_picture_there_is_no_colour(self, monkeypatch):
        copied = []
        monkeypatch.setattr(output_module, "copy_text_to_clipboard", copied.append)
        window = self._window()
        edge = window._canvas.document_rect().topLeft()

        window._canvas.mousePressEvent(_press(window._canvas, edge.x() - 1, edge.y() + 5))

        assert copied == []


class TestSelectingAMark:
    @pytest.fixture()
    def window(self):
        window = ReviewWindow(make_image())
        window.show()
        QTest.qWaitForWindowExposed(window)
        window._toggle_annotating()
        yield window
        window.hide()
        window.deleteLater()
        # Deleted now, while its Python half is whole.
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    @staticmethod
    def _box(window, kind=shapes.Rectangle, start=(100, 100), end=(300, 250), **more):
        mark = kind(
            colour=QColor("#ff0000"), stroke_width=4,
            start=QPointF(*start), end=QPointF(*end), **more,
        )
        window._store.add(mark)
        return mark

    @staticmethod
    def _at(window, x, y):
        return window._canvas.to_widget(QPointF(x, y))

    def _click(self, window, x, y):
        point = self._at(window, x, y)
        window._canvas.mousePressEvent(_press(window._canvas, point.x(), point.y()))
        window._canvas.mouseReleaseEvent(_release(window._canvas, point.x(), point.y()))

    def _drag(self, window, start, end):
        start, end = self._at(window, *start), self._at(window, *end)
        canvas = window._canvas
        canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
        canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
        canvas.mouseReleaseEvent(_release(canvas, end.x(), end.y()))

    def test_select_is_what_the_tools_open_with(self, window):
        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_v_comes_back_to_it(self, window):
        QTest.keyClick(window, Qt.Key.Key_R)
        QTest.keyClick(window, Qt.Key.Key_V)

        assert window._bar.active_tool == tokens.SELECT_TOOL

    def test_the_overlays_bar_has_none(self):
        bar = FloatingBar()

        assert tokens.SELECT_TOOL not in bar._tool_buttons

    def test_a_click_takes_the_one_on_top_and_empty_space_lets_go(self, window):
        self._box(window)
        over = self._box(window, start=(150, 150), end=(350, 300), fill="filled")

        self._click(window, 200, 200)
        assert window._canvas.selected is over

        self._click(window, 600, 500)
        assert window._canvas.selected is None

    def test_a_drag_moves_it_as_one_step(self, window):
        mark = self._box(window)

        self._drag(window, (100, 180), (160, 220))

        (moved,) = window._store.marks
        assert abs(moved.start.x() - 160) < 2 and abs(moved.start.y() - 140) < 2
        assert window._canvas.selected is moved
        QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert window._store.marks[0] is mark
        assert window._canvas.selected is mark

    def test_a_press_that_hardly_moves_is_no_drag(self, window):
        mark = self._box(window)

        self._drag(window, (100, 180), (101, 180))

        assert window._store.marks[0] is mark

    def test_a_handle_resizes_it(self, window):
        self._box(window)
        self._click(window, 100, 180)

        self._drag(window, (300, 250), (400, 350))

        (changed,) = window._store.marks
        assert abs(changed.end.x() - 400) < 2 and abs(changed.end.y() - 350) < 2
        assert changed.start == QPointF(100, 100)

    def test_one_is_never_resized_away(self, window):
        self._box(window)
        self._click(window, 100, 180)

        self._drag(window, (300, 250), (100, 100))

        box = window._store.marks[0]
        assert shapes.finalize_mark(box) is not None

    def test_delete_and_arrow_keys(self, window):
        self._box(window)
        self._click(window, 100, 180)

        QTest.keyClick(window, Qt.Key.Key_Right)
        QTest.keyClick(window, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
        assert window._store.marks[0].start == QPointF(101, 110)

        QTest.keyClick(window, Qt.Key.Key_Delete)
        assert not window._store and window._canvas.selected is None
        window._store.undo()
        window._store.undo()
        assert window._store.marks[0].start == QPointF(100, 100)

    def test_escape_lets_go_before_it_puts_the_tools_away(self, window):
        self._box(window)
        self._click(window, 100, 180)

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert window._canvas.selected is None and window._canvas.is_annotating()

        QTest.keyClick(window, Qt.Key.Key_Escape)
        assert not window._canvas.is_annotating()

    def test_the_popover_styles_the_mark_and_not_the_tool(self, window):
        self._box(window)
        before = window.styling.styles.of("rect")
        self._click(window, 100, 180)

        window.styling.mark_styles.update("rect", colour="#00ff00", size=11)
        window.styling.on_changed("rect")

        mark = window._store.marks[0]
        assert mark.colour == QColor("#00ff00") and mark.stroke_width == 11
        assert window.styling.styles.of("rect") == before

    def test_the_dot_shows_the_marks_style(self, window):
        self._box(window)
        assert not window._bar._style_dot.is_stylable

        self._click(window, 100, 180)

        assert window._bar._style_dot.is_stylable
        assert window._bar._style_dot.style.colour == "#ff0000"

    def test_picking_another_tool_lets_go(self, window):
        self._box(window)
        self._click(window, 100, 180)

        window._bar.select_tool("pen")

        assert window._canvas.selected is None

    def test_a_drag_previews_where_it_is_going(self, window):
        self._box(window, fill="filled")
        canvas = window._canvas
        start, end = self._at(window, 200, 200), self._at(window, 500, 400)

        canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
        canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
        shot = canvas.grab().toImage()

        scale = shot.devicePixelRatio()
        there = shot.pixelColor((end * scale).toPoint())
        left = shot.pixelColor((self._at(window, 120, 120) * scale).toPoint())
        assert there.red() > there.blue() and left.red() < left.blue()

    def test_a_label_is_retyped_by_a_double_click(self, window):
        mark = shapes.Text(
            colour=QColor("#ff0000"), stroke_width=4, text="one", point=QPointF(200, 200)
        )
        window._store.add(mark)
        middle = mark.chip_rect().center()
        point = self._at(window, middle.x(), middle.y()).toPoint()

        QTest.mouseDClick(window._canvas, Qt.MouseButton.LeftButton, pos=point)
        editor = window._canvas.labels.editor
        assert editor.field.text() == "one"
        editor.field.setText("two")
        editor.commit()

        assert [each.text for each in window._store.marks] == ["two"]

    def test_escape_keeps_the_words_there_were(self, window):
        mark = self._box(window, shapes.Callout, text="one")
        window._canvas.selection.select(mark)

        window._canvas.labels.retype(mark)
        window._canvas.labels.editor.field.setText("two")
        window._canvas.labels.editor.abandon()

        assert window._store.marks[0] is mark and window._canvas.labels.retyped is None

    def test_the_outline_is_in_no_export(self, window):
        self._box(window)
        plain = window._canvas.rendered_image()

        self._click(window, 100, 180)

        assert window._canvas.rendered_image() == plain
