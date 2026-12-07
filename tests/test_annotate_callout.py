"""A callout in the image editor: point, then place its words (#105), the
same as on the overlay."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import shapes
from snipux.review import ReviewWindow


@pytest.fixture
def window():
    window = ReviewWindow(make_image(600, 400))
    window.resize(1020, 700)
    window._canvas.resize(1020, 600)
    window._set_annotating(True)
    window._canvas.set_tool("callout")
    yield window
    window._canvas.labels.drop()


def drag(window, start: tuple[int, int], end: tuple[int, int]) -> None:
    canvas = window._canvas
    canvas.mousePressEvent(_press(canvas, *start))
    canvas.mouseMoveEvent(_move(canvas, *end))
    canvas.mouseReleaseEvent(_release(canvas, *end))


def type_words(window, words: str) -> None:
    field = window._canvas.labels.editor.field
    QTest.keyClicks(field, words)
    QTest.keyClick(field, Qt.Key.Key_Return)


class TestPointThenPlace:
    def test_the_press_is_the_tip_and_the_release_opens_the_body(self, window):
        canvas = window._canvas
        drag(window, (400, 300), (500, 320))
        type_words(window, "hello")

        [mark] = window._store.marks
        assert isinstance(mark, shapes.Callout)
        assert mark.tail()[0] == canvas.to_image(QPointF(400, 300))
        body = mark.body_rect()
        release = canvas.to_image(QPointF(500, 320))
        assert body.left() == pytest.approx(release.x())
        assert body.center().y() == pytest.approx(release.y())

    def test_a_click_places_a_body_with_no_tail(self, window):
        drag(window, (400, 300), (400, 300))
        type_words(window, "here")

        [mark] = window._store.marks
        assert mark.tail() is None


class TestVisibleTheWholeTime:
    def test_it_is_drawn_while_dragging(self, window):
        canvas = window._canvas
        before = canvas.grab().toImage()
        canvas.mousePressEvent(_press(canvas, 400, 300))
        canvas.mouseMoveEvent(_move(canvas, 500, 320))

        assert canvas.grab().toImage() != before
        canvas.mouseReleaseEvent(_release(canvas, 500, 320))

    def test_it_stays_drawn_and_shows_the_words_while_they_are_typed(self, window):
        canvas = window._canvas
        drag(window, (400, 300), (500, 320))
        empty = canvas.grab().toImage()

        QTest.keyClicks(canvas.labels.editor.field, "words")
        typed = canvas.grab().toImage()
        canvas.labels.pending_callout = None

        assert typed != empty
        assert canvas.grab().toImage() != typed
        assert len(window._store) == 0


class TestNothingTypedNothingAdded:
    def test_committing_an_empty_field_adds_no_mark(self, window):
        drag(window, (400, 300), (500, 320))

        window._canvas.labels.editor.commit()

        assert len(window._store) == 0

    def test_escape_adds_no_mark(self, window):
        drag(window, (400, 300), (500, 320))
        QTest.keyClicks(window._canvas.labels.editor.field, "draft")

        window._canvas.labels.abandon()

        assert len(window._store) == 0
        assert window._canvas.labels.pending_callout is None


class TestStillOneMark:
    def test_one_undo_removes_it_all(self, window):
        drag(window, (400, 300), (500, 320))
        type_words(window, "hello")

        window._store.undo()

        assert len(window._store) == 0

    def test_the_eraser_takes_it_all(self, window):
        canvas = window._canvas
        drag(window, (400, 300), (500, 320))
        type_words(window, "hello")
        middle = canvas.to_widget(window._store.marks[0].body_rect().center())
        canvas.set_tool("eraser")

        canvas.mousePressEvent(_press(canvas, middle.x(), middle.y()))
        canvas.mouseReleaseEvent(_release(canvas, middle.x(), middle.y()))

        assert len(window._store) == 0


class TestTypedAgain:
    def _placed(self, window, text="one") -> shapes.Callout:
        mark = shapes.Callout(
            colour=QColor("#ff0000"), stroke_width=4,
            start=QPointF(100, 100), end=QPointF(200, 120), text=text,
        )
        window._store.add(mark)
        window._canvas.selection.select(mark)
        return mark

    def test_new_words_replace_the_old(self, window):
        mark = self._placed(window)
        window._canvas.labels.retype(mark)

        window._canvas.labels.editor.field.setText("two")
        window._canvas.labels.editor.commit()

        assert [each.text for each in window._store.marks] == ["two"]

    def test_it_is_painted_from_the_field_while_typed_again(self, window):
        canvas = window._canvas
        mark = self._placed(window)
        canvas.labels.retype(mark)
        before = canvas.grab().toImage()

        canvas.labels.editor.field.setText("a much longer callout than before")

        assert canvas.labels.typed_callout() is mark
        assert canvas.grab().toImage() != before

    def test_typing_it_empty_removes_it(self, window):
        mark = self._placed(window)
        window._canvas.labels.retype(mark)

        window._canvas.labels.editor.field.setText("")
        window._canvas.labels.editor.commit()

        assert len(window._store) == 0
