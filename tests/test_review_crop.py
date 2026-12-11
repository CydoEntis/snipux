"""Cropping a screenshot."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from review_support import (
    _move,
    _press,
    _release,
    make_image,
    qapp,  # noqa: F401 - a fixture
)

from snipux import output, shapes
from snipux.review import ReviewWindow

_CONTROL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def window(tmp_path):
    path = tmp_path / "shot.png"
    make_image(400, 300).save(str(path))
    window = ReviewWindow(make_image(400, 300), saved_path=path)
    window.show()
    yield window
    window.discard_unsaved_work()
    window.close()


def _drag(window, start, end):
    """Between two points of the picture's own pixels."""
    canvas = window._canvas
    start, end = (canvas.to_widget(QPointF(*p)) for p in (start, end))
    # Events of our own, because QTest's are at whole points and where the
    # picture is need not be: it is centred in room the fonts decide.
    canvas.mousePressEvent(_press(canvas, start.x(), start.y()))
    canvas.mouseMoveEvent(_move(canvas, end.x(), end.y()))
    canvas.mouseReleaseEvent(_release(canvas, end.x(), end.y()))


def _crop(window, start=(101, 61), end=(300, 180)):
    window._bar.cropRequested.emit()
    _drag(window, start, end)


class TestCroppingAScreenshot:
    def test_enter_keeps_what_was_dragged_to_the_pixel(self, window):
        _crop(window)
        QTest.keyClick(window, Qt.Key.Key_Return)

        assert window._canvas.crop.kept == QRect(101, 61, 199, 119)
        assert window.has_unsaved_work
        assert "199 × 119" in window.title_detail.text()

    def test_escape_keeps_all_of_it(self, window):
        _crop(window)
        QTest.keyClick(window, Qt.Key.Key_Escape)

        assert window._canvas.crop.kept is None and not window.has_unsaved_work
        assert window._bar.isVisible() and not window.crop_bar.isVisible()

    def test_it_is_what_is_copied_marks_and_all(self, window, monkeypatch):
        copied = []
        monkeypatch.setattr(output, "copy_image_to_clipboard", copied.append)
        window._store.add(shapes.Blackout(
            colour=QColor("#000"), stroke_width=1,
            start=QPointF(101, 61), end=QPointF(140, 100),
        ))
        _crop(window)
        QTest.keyClick(window, Qt.Key.Key_Return)

        QTest.keyClick(window, Qt.Key.Key_C, _CONTROL)

        (image,) = copied
        assert (image.width(), image.height()) == (199, 119)
        assert image.pixelColor(5, 5) != image.pixelColor(150, 100)

    def test_one_still_being_dragged_is_saved(self, window):
        _crop(window)

        QTest.keyClick(window, Qt.Key.Key_S, _CONTROL)

        saved = QImage(str(window.document_path))
        assert (saved.width(), saved.height()) == (199, 119)
        assert not window.has_unsaved_work

    def test_it_can_be_undone_by_cropping_again(self, window):
        _crop(window)
        QTest.keyClick(window, Qt.Key.Key_Return)

        window._bar.cropRequested.emit()
        window.crop_bar.whole_button.clicked.emit()
        window.crop_bar.done_button.clicked.emit()

        assert window._canvas.crop.kept is None
        assert "400 × 300" in window.title_detail.text()

    def test_another_picture_has_none(self, window, tmp_path):
        _crop(window)
        QTest.keyClick(window, Qt.Key.Key_Return)
        window.discard_unsaved_work()
        other = tmp_path / "other.png"
        make_image(50, 40).save(str(other))

        window.open_path(other)

        assert window._canvas.crop.kept is None
        assert "50 × 40" in window.title_detail.text()

    def test_the_tools_and_the_crop_bar_cover_none_of_the_picture(self, window):
        picture = window._canvas.picture_rect().toAlignedRect()
        assert not picture.intersects(window._bar.geometry())

        window._bar.cropRequested.emit()
        assert not window._canvas.picture_rect().toAlignedRect().intersects(
            window.crop_bar.geometry()
        )


class TestHoldingAShape:
    def test_picking_one_fits_the_largest_such_box(self, window):
        window.crop_mode.begin()
        crop = window._canvas.crop

        window.crop_bar.shape_buttons[1.0].click()

        box = crop.pending
        assert box.width() == box.height() == min(crop.size.width(), crop.size.height())

    def test_a_drag_keeps_to_it(self, window):
        window.crop_mode.begin()
        crop = window._canvas.crop
        window.crop_bar.shape_buttons[1.0].click()
        box = crop.box

        crop.grab(box.bottomRight(), 5)
        crop.drag_to(box.center())

        assert abs(crop.box.width() - crop.box.height()) < 0.01
        assert crop.box.topLeft() == box.topLeft()

    def test_reset_and_the_next_crop_are_free_again(self, window):
        window.crop_mode.begin()
        window.crop_bar.shape_buttons[1.0].click()

        window.crop_bar.whole_button.click()

        assert window._canvas.crop.aspect is None
        assert window._canvas.crop.pending == window._canvas.crop.whole
