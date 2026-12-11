"""Tests for `snipux/markedit.py`: a mark's box and handles, and copies of it
moved, resized and restyled. Pure functions of a shape."""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux import markedit, shapes

_INK = {"colour": QColor("#ff0000"), "stroke_width": 4.0}


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # A label's box is measured in its font.
    return QApplication.instance() or QApplication([])


def _two_point(kind, start=(10, 20), end=(50, 60)):
    return kind(start=QPointF(*start), end=QPointF(*end), **_INK)


_BOXES = [shapes.Rectangle, shapes.Ellipse, shapes.Blur, shapes.Pixelate,
          shapes.Blackout, shapes.Spotlight]
_LINES = [shapes.Line, shapes.Arrow, shapes.Callout]


def _freehand(kind):
    return kind(points=[QPointF(10, 20), QPointF(50, 60)], **_INK)


_EVERY = [_two_point(kind) for kind in _BOXES + _LINES] + [
    _freehand(shapes.Pen),
    _freehand(shapes.Highlighter),
    shapes.Text(point=QPointF(10, 20), text="hi", **_INK),
    shapes.StepMarker(point=QPointF(10, 20), number=1, **_INK),
]


class TestHandles:
    @pytest.mark.parametrize("kind", _BOXES)
    def test_a_box_has_eight(self, kind):
        assert len(markedit.handles(_two_point(kind))) == 8

    @pytest.mark.parametrize("kind", _LINES)
    def test_a_line_has_its_ends(self, kind):
        assert markedit.handles(_two_point(kind)) == {
            "start": QPointF(10, 20), "end": QPointF(50, 60)
        }

    def test_one_with_no_size_has_none(self):
        assert markedit.handles(_freehand(shapes.Pen)) == {}
        assert markedit.handles(shapes.Text(point=QPointF(), text="a", **_INK)) == {}

    def test_every_handle_has_a_pointer(self):
        assert markedit.cursor("nw") == Qt.CursorShape.SizeFDiagCursor
        assert markedit.cursor("start") == Qt.CursorShape.CrossCursor


class TestResizing:
    @pytest.mark.parametrize("handle, to, box", [
        ("se", (80, 90), QRectF(10, 20, 70, 70)),
        ("n", (999, 5), QRectF(10, 5, 40, 55)),
        ("w", (0, 999), QRectF(0, 20, 50, 40)),
        # Past the far side: still the right way out.
        ("e", (0, 0), QRectF(0, 20, 10, 40)),
    ])
    def test_a_box_by_a_handle(self, handle, to, box):
        shape = _two_point(shapes.Rectangle, start=(50, 60), end=(10, 20))

        assert markedit.bounds(markedit.resized(shape, handle, QPointF(*to))) == box

    def test_a_line_by_an_end(self):
        shape = _two_point(shapes.Arrow)

        changed = markedit.resized(shape, "end", QPointF(1, 2))

        assert changed.start == QPointF(10, 20) and changed.end == QPointF(1, 2)

    def test_the_mark_itself_is_left_alone(self):
        shape = _two_point(shapes.Rectangle)

        markedit.resized(shape, "se", QPointF(80, 90))

        assert shape.end == QPointF(50, 60)


class TestMovingAndStyling:
    @pytest.mark.parametrize("shape", _EVERY, ids=lambda shape: type(shape).__name__)
    def test_every_mark_moves(self, shape):
        box = markedit.bounds(shape)

        changed = markedit.bounds(markedit.moved(shape, QPointF(7, -3)))

        assert changed.topLeft() == box.topLeft() + QPointF(7, -3)
        assert changed.size() == box.size()

    def test_a_snapped_highlighter_moves_with_its_bands(self):
        shape = replace(
            _freehand(shapes.Highlighter), bands=[QRectF(0, 0, 40, 10)]
        )

        assert markedit.bounds(markedit.moved(shape, QPointF(5, 5))) == QRectF(5, 5, 40, 10)

    @pytest.mark.parametrize("shape", _EVERY, ids=lambda shape: type(shape).__name__)
    def test_every_mark_has_a_tool_and_takes_its_style(self, shape):
        assert markedit.tool_of(shape)

        style = replace(markedit.style_of(shape), colour="#00ff00", size=9)
        changed = markedit.styled(shape, style)

        assert type(changed) is type(shape)
        assert changed.colour == QColor("#00ff00") and changed.stroke_width == 9
        assert markedit.styled(shape, markedit.style_of(shape)) == shape

    def test_what_a_mark_has_of_its_own_is_kept(self):
        shape = replace(_two_point(shapes.Rectangle), fill="filled", dash="dashed")

        style = markedit.style_of(shape)

        assert (style.fill, style.dash) == ("filled", "dashed")
